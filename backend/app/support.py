import json
import re
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException

from app.ai_provider import build_ai_request, extract_ai_response_content, is_ai_provider_configured
from app.auth import AuthContext
from app.config import get_settings
from app.email_delivery import EmailDeliveryError, email_delivery_configured, render_support_email, send_resend_email, support_notifications_configured
from app.service_store import admin_supabase_request
from app.supabase_client import supabase_request

EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?\d[\d .()\-]{7,}\d)(?!\w)")
BEARER_PATTERN = re.compile(r"\bBearer\s+[A-Z0-9._~+/-]+=*", re.IGNORECASE)
SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|secret|token|authorization)\s*[:=]\s*[^\s,;]+",
    re.IGNORECASE,
)
URL_PATTERN = re.compile(r"https?://[^\s]+", re.IGNORECASE)
SUPPORT_ROLES = {"owner", "admin", "member", "viewer"}
SUPPORT_STAFF_ROLES = {"owner", "admin"}
SUPPORT_ATTACHMENT_MAX_BYTES = 5 * 1024 * 1024
SUPPORT_ATTACHMENT_MAX_COUNT = 5
SUPPORT_ATTACHMENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "text/csv",
    "text/plain",
}


def redact_for_ai(value: str) -> str:
    redacted = BEARER_PATTERN.sub("[REDACTED CREDENTIAL]", value)
    redacted = SECRET_ASSIGNMENT_PATTERN.sub("[REDACTED CREDENTIAL]", redacted)
    redacted = EMAIL_PATTERN.sub("[REDACTED EMAIL]", redacted)
    redacted = PHONE_PATTERN.sub("[REDACTED PHONE]", redacted)
    return URL_PATTERN.sub("[REDACTED URL]", redacted)[:2000]


def _support_ai_ready() -> bool:
    settings = get_settings()
    return bool(
        settings.support_ai_enabled
        and settings.support_ai_api_key
        and settings.support_ai_model
        and is_ai_provider_configured(
            settings.support_ai_api_url,
            getattr(settings, "support_ai_api_format", "chat_completions"),
        )
    )


async def _workspace_access(context: AuthContext, workspace_id: UUID) -> tuple[dict[str, Any], str]:
    workspaces = await supabase_request(
        "rest/v1/workspaces",
        context.access_token,
        params={"select": "id,organization_id,name", "id": f"eq.{workspace_id}", "limit": "1"},
    )
    if not workspaces:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    workspace = workspaces[0]
    memberships = await supabase_request(
        "rest/v1/organization_members",
        context.access_token,
        params={
            "select": "role",
            "organization_id": f"eq.{workspace['organization_id']}",
            "user_id": f"eq.{context.user['id']}",
            "limit": "1",
        },
    )
    if not memberships:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    role = str(memberships[0].get("role", ""))
    if role not in SUPPORT_ROLES:
        raise HTTPException(status_code=403, detail="This workspace role cannot access support tickets.")
    return workspace, role


async def list_support_tickets(context: AuthContext, workspace_id: UUID) -> dict[str, Any]:
    workspace, role = await _workspace_access(context, workspace_id)
    tickets = await supabase_request(
        "rest/v1/support_tickets",
        context.access_token,
        params={
            "select": "id,workspace_id,created_by,subject,category,status,priority,created_at,updated_at,last_message_at",
            "organization_id": f"eq.{workspace['organization_id']}",
            "workspace_id": f"eq.{workspace_id}",
            "order": "last_message_at.desc",
            "limit": "100",
        },
    )
    priority_rank = {"high": 2, "normal": 1, "low": 0}
    tickets.sort(
        key=lambda ticket: (
            priority_rank.get(str(ticket.get("priority", "normal")), 1),
            str(ticket.get("last_message_at", "")),
        ),
        reverse=True,
    )
    return {
        "tickets": tickets,
        "role": role,
        "can_manage": role in SUPPORT_STAFF_ROLES,
        "ai_available": _support_ai_ready(),
        "email_delivery_configured": support_notifications_configured(),
    }


async def create_support_ticket(
    context: AuthContext,
    *,
    workspace_id: UUID,
    submission_id: UUID,
    subject: str,
    category: str,
    message: str,
) -> dict[str, Any]:
    workspace, role = await _workspace_access(context, workspace_id)
    if role not in {"owner", "admin", "member"}:
        raise HTTPException(status_code=403, detail="This workspace role cannot create support tickets.")
    subject = subject.strip()
    message = message.strip()
    if not subject or len(subject) > 160 or not message or len(message) > 10000:
        raise HTTPException(status_code=422, detail="Ticket subject or message is outside the allowed length.")
    if category not in {"general", "billing", "bug", "security"}:
        raise HTTPException(status_code=422, detail="Support category is invalid.")
    result = await supabase_request(
        "rest/v1/rpc/create_support_ticket",
        context.access_token,
        method="POST",
        payload={
            "p_workspace_id": str(workspace_id),
            "p_submission_id": str(submission_id),
            "p_subject": subject,
            "p_category": category,
            "p_body": message,
        },
    )
    if not isinstance(result, dict) or not isinstance(result.get("ticket"), dict):
        raise HTTPException(status_code=502, detail="The support ticket could not be saved.")

    ticket = result["ticket"]
    message_row = result.get("message") if isinstance(result.get("message"), dict) else {}
    stored_message = str(message_row.get("body", message))
    notifications = {"customer": "not_configured", "support_inbox": "not_configured"}
    settings = get_settings()
    if email_delivery_configured():
        email = context.user.get("email")
        ticket_url = f"{settings.public_app_url}/support"
        customer_email_enabled = await _support_update_email_enabled(
            str(workspace["organization_id"]),
            str(context.user["id"]),
            access_token=context.access_token,
        )
        if isinstance(email, str) and email.strip() and message_row.get("id") and customer_email_enabled:
            notifications["customer"] = await _send_support_message_email(
                recipient=email,
                heading="We received your request",
                intro=f"Your request to {workspace['name']} has been added to the Sturdy support queue.",
                subject=str(ticket.get("subject", subject)),
                message=stored_message,
                action_url=ticket_url,
                action_label="View support request",
                idempotency_key=f"support-ticket:{ticket['id']}:customer:{message_row['id']}",
                reply_to=settings.support_reply_to or None,
            )
        elif not customer_email_enabled:
            notifications["customer"] = "disabled_by_preference"
        if settings.support_inbox_email.strip() and message_row.get("id"):
            notifications["support_inbox"] = await _send_support_message_email(
                recipient=settings.support_inbox_email,
                heading="A new support request arrived",
                intro=f"A workspace member opened a request in {workspace['name']}.",
                subject=str(ticket.get("subject", subject)),
                message=stored_message,
                action_url=ticket_url,
                action_label="Open support queue",
                idempotency_key=f"support-ticket:{ticket['id']}:inbox:{message_row['id']}",
                reply_to=str(email) if isinstance(email, str) and email.strip() else None,
            )
        else:
            notifications["support_inbox"] = "not_configured"
    return {**result, "email_notifications": notifications}


async def _ticket_context(
    context: AuthContext,
    workspace_id: UUID,
    ticket_id: UUID,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    workspace, role = await _workspace_access(context, workspace_id)
    tickets = await supabase_request(
        "rest/v1/support_tickets",
        context.access_token,
        params={
            "select": "id,organization_id,workspace_id,created_by,subject,category,status,priority,created_at,updated_at,last_message_at",
            "id": f"eq.{ticket_id}",
            "organization_id": f"eq.{workspace['organization_id']}",
            "workspace_id": f"eq.{workspace_id}",
            "limit": "1",
        },
    )
    if not tickets:
        raise HTTPException(status_code=404, detail="Support ticket not found.")
    return workspace, tickets[0], role


async def get_support_ticket(context: AuthContext, *, workspace_id: UUID, ticket_id: UUID) -> dict[str, Any]:
    workspace, ticket, role = await _ticket_context(context, workspace_id, ticket_id)
    messages = await supabase_request(
        "rest/v1/support_ticket_messages",
        context.access_token,
        params={
            "select": "id,author_id,author_type,body,is_internal,delivery_status,created_at",
            "organization_id": f"eq.{workspace['organization_id']}",
            "ticket_id": f"eq.{ticket_id}",
            "order": "created_at.asc",
        },
    )
    attachments = await supabase_request(
        "rest/v1/support_ticket_attachments",
        context.access_token,
        params={
            "select": "id,file_name,content_type,file_size,created_at",
            "organization_id": f"eq.{workspace['organization_id']}",
            "ticket_id": f"eq.{ticket_id}",
            "order": "created_at.asc",
        },
    )
    drafts = []
    if role in SUPPORT_STAFF_ROLES:
        drafts = await supabase_request(
            "rest/v1/support_ticket_ai_drafts",
            context.access_token,
            params={
                "select": "summary,reply_draft,status,generated_at,reviewed_by,reviewed_at",
                "organization_id": f"eq.{workspace['organization_id']}",
                "ticket_id": f"eq.{ticket_id}",
                "limit": "1",
            },
        )
    return {
        "ticket": ticket,
        "messages": messages,
        "attachments": attachments,
        "ai_draft": drafts[0] if drafts else None,
        "can_manage": role in SUPPORT_STAFF_ROLES,
        "ai_available": _support_ai_ready(),
        "email_delivery_configured": support_notifications_configured(),
    }


async def _support_storage_request(
    *,
    method: str,
    object_path: str,
    access_token: str,
    content: bytes | None = None,
    content_type: str | None = None,
    admin: bool = False,
) -> bytes:
    settings = get_settings()
    api_key = settings.supabase_service_role_key if admin else settings.supabase_anon_key
    if not settings.supabase_url or not api_key:
        raise HTTPException(status_code=503, detail="Support attachments are not available right now.")
    headers = {"apikey": api_key, "Authorization": f"Bearer {access_token}"}
    if content_type:
        headers["Content-Type"] = content_type
    if method == "POST":
        headers["x-upsert"] = "false"
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            response = await client.request(
                method,
                f"{settings.supabase_url}/storage/v1/object/support-attachments/{object_path}",
                headers=headers,
                content=content,
            )
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="The attachment service timed out.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="The attachment service is unavailable.") from error
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="The attachment could not be saved or opened.")
    return response.content


async def upload_support_attachment(
    context: AuthContext,
    *,
    workspace_id: UUID,
    ticket_id: UUID,
    file_name: str,
    content_type: str,
    content: bytes,
) -> dict[str, Any]:
    workspace, ticket, role = await _ticket_context(context, workspace_id, ticket_id)
    if role not in {"owner", "admin", "member"}:
        raise HTTPException(status_code=403, detail="This workspace role cannot attach files.")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if not content or len(content) > SUPPORT_ATTACHMENT_MAX_BYTES or media_type not in SUPPORT_ATTACHMENT_TYPES:
        raise HTTPException(status_code=422, detail="Choose a PDF, PNG, JPEG, CSV, or text file up to 5 MB.")
    existing_attachments = await supabase_request(
        "rest/v1/support_ticket_attachments",
        context.access_token,
        params={
            "select": "file_size",
            "organization_id": f"eq.{workspace['organization_id']}",
            "workspace_id": f"eq.{workspace_id}",
            "ticket_id": f"eq.{ticket_id}",
            "limit": str(SUPPORT_ATTACHMENT_MAX_COUNT),
        },
    )
    if len(existing_attachments) >= SUPPORT_ATTACHMENT_MAX_COUNT:
        raise HTTPException(status_code=422, detail="A request can have up to 5 attachments.")
    if sum(int(item.get("file_size", 0)) for item in existing_attachments) + len(content) > SUPPORT_ATTACHMENT_MAX_BYTES * SUPPORT_ATTACHMENT_MAX_COUNT:
        raise HTTPException(status_code=422, detail="The total attachment size is too large.")
    normalized_name = file_name.replace("\\", "/").rsplit("/", 1)[-1]
    normalized_name = re.sub(r"[\x00-\x1f\x7f]", "", normalized_name).strip()[:180]
    if not normalized_name:
        normalized_name = "support-attachment"
    object_path = f"{workspace['organization_id']}/{workspace_id}/{ticket_id}/{uuid4().hex}"
    await _support_storage_request(
        method="POST",
        object_path=object_path,
        access_token=context.access_token,
        content=content,
        content_type=media_type,
    )
    try:
        result = await admin_supabase_request(
            "rest/v1/support_ticket_attachments",
            method="POST",
            params={"select": "id,file_name,content_type,file_size,created_at"},
            payload={
                "organization_id": workspace["organization_id"],
                "workspace_id": str(workspace_id),
                "ticket_id": str(ticket_id),
                "uploaded_by": context.user["id"],
                "object_path": object_path,
                "file_name": normalized_name,
                "content_type": media_type,
                "file_size": len(content),
            },
            prefer="return=representation",
        )
        if not isinstance(result, list) or not result:
            raise HTTPException(status_code=502, detail="The attachment could not be saved.")
        return result[0]
    except Exception:
        try:
            await _support_storage_request(
                method="DELETE",
                object_path=object_path,
                access_token=get_settings().supabase_service_role_key,
                admin=True,
            )
        except HTTPException:
            pass
        raise


async def download_support_attachment(
    context: AuthContext,
    *,
    workspace_id: UUID,
    ticket_id: UUID,
    attachment_id: UUID,
) -> tuple[bytes, str, str]:
    workspace, _, _ = await _ticket_context(context, workspace_id, ticket_id)
    attachments = await supabase_request(
        "rest/v1/support_ticket_attachments",
        context.access_token,
        params={
            "select": "object_path,file_name,content_type",
            "id": f"eq.{attachment_id}",
            "organization_id": f"eq.{workspace['organization_id']}",
            "workspace_id": f"eq.{workspace_id}",
            "ticket_id": f"eq.{ticket_id}",
            "limit": "1",
        },
    )
    if not attachments:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    attachment = attachments[0]
    content = await _support_storage_request(
        method="GET",
        object_path=attachment["object_path"],
        access_token=context.access_token,
    )
    return content, str(attachment["file_name"]), str(attachment["content_type"])


async def add_support_message(
    context: AuthContext,
    *,
    workspace_id: UUID,
    ticket_id: UUID,
    body: str,
    internal: bool = False,
) -> dict[str, Any]:
    workspace, ticket, role = await _ticket_context(context, workspace_id, ticket_id)
    if role == "viewer" or (internal and role not in SUPPORT_STAFF_ROLES):
        raise HTTPException(status_code=403, detail="This workspace role cannot send that message.")
    body = body.strip()
    if not body or len(body) > 10000:
        raise HTTPException(status_code=422, detail="Message must contain between 1 and 10,000 characters.")
    result = await supabase_request(
        "rest/v1/rpc/add_support_ticket_message",
        context.access_token,
        method="POST",
        payload={
            "p_workspace_id": str(workspace_id),
            "p_ticket_id": str(ticket_id),
            "p_body": body,
            "p_is_internal": internal,
        },
    )
    if not isinstance(result, dict) or not result.get("id"):
        raise HTTPException(status_code=502, detail="The message could not be saved.")

    message_row = result
    notification_sent = False
    if not internal and email_delivery_configured():
        settings = get_settings()
        if role in SUPPORT_STAFF_ROLES:
            delivery_status = "failed"
            try:
                author = await admin_supabase_request(f"auth/v1/admin/users/{ticket['created_by']}")
                user_record = author.get("user", author) if isinstance(author, dict) else {}
                recipient = user_record.get("email") if isinstance(user_record, dict) else None
                customer_email_enabled = await _support_update_email_enabled(
                    str(workspace["organization_id"]),
                    str(ticket["created_by"]),
                )
                if isinstance(recipient, str) and recipient.strip() and customer_email_enabled:
                    delivery_status = await _send_support_message_email(
                        recipient=recipient,
                        heading="A reply from Sturdy Support",
                        intro=f"The support team replied to your request in {workspace['name']}.",
                        subject=str(ticket.get("subject", "Your Sturdy support request")),
                        message=str(result.get("body", body)),
                        action_url=f"{settings.public_app_url}/support",
                        action_label="View reply",
                        idempotency_key=f"support-message:{result['id']}",
                        reply_to=settings.support_reply_to or None,
                    )
                elif not customer_email_enabled:
                    delivery_status = "not_applicable"
                    await admin_supabase_request(
                        "rest/v1/support_ticket_messages",
                        method="PATCH",
                        params={"id": f"eq.{result['id']}", "organization_id": f"eq.{workspace['organization_id']}"},
                        payload={"delivery_status": delivery_status},
                    )
                    message_row = {**result, "delivery_status": delivery_status}
            except HTTPException:
                delivery_status = "failed"

            if delivery_status != "not_applicable":
                try:
                    persisted_message = await supabase_request(
                        "rest/v1/rpc/mark_support_ticket_message_delivery",
                        context.access_token,
                        method="POST",
                        payload={
                            "p_workspace_id": str(workspace_id),
                            "p_ticket_id": str(ticket_id),
                            "p_message_id": str(result["id"]),
                            "p_delivery_status": delivery_status,
                        },
                    )
                    if isinstance(persisted_message, dict):
                        message_row = persisted_message
                except HTTPException:
                    message_row = {**result, "delivery_status": delivery_status}
            notification_sent = delivery_status == "sent"
        elif settings.support_inbox_email.strip():
            notification_sent = await _send_support_message_email(
                recipient=settings.support_inbox_email,
                heading="A customer added a support message",
                intro=f"A workspace member replied to a request in {workspace['name']}.",
                subject=str(ticket.get("subject", "Sturdy support request")),
                message=str(result.get("body", body)),
                action_url=f"{settings.public_app_url}/support",
                action_label="Open support queue",
                idempotency_key=f"support-member-message:{result['id']}",
                reply_to=str(context.user.get("email", "")) or None,
            ) == "sent"

    return {"message": message_row, "email_notification_sent": notification_sent}


async def _support_update_email_enabled(
    organization_id: str,
    user_id: str,
    *,
    access_token: str | None = None,
) -> bool:
    params = {
        "select": "support_update_emails",
        "organization_id": f"eq.{organization_id}",
        "user_id": f"eq.{user_id}",
        "limit": "1",
    }
    try:
        preferences = (
            await supabase_request("rest/v1/organization_notification_preferences", access_token, params=params)
            if access_token
            else await admin_supabase_request("rest/v1/organization_notification_preferences", params=params)
        )
    except HTTPException as error:
        return error.status_code in {404, 406}
    return not preferences or bool(preferences[0].get("support_update_emails", True))


async def _send_support_message_email(
    *,
    recipient: str,
    heading: str,
    intro: str,
    subject: str,
    message: str,
    action_url: str,
    action_label: str,
    idempotency_key: str,
    reply_to: str | None = None,
) -> str:
    html, text = render_support_email(
        heading=heading,
        intro=intro,
        subject=subject,
        message=message,
        action_url=action_url,
        action_label=action_label,
    )
    try:
        await send_resend_email(
            to=recipient,
            subject=f"{heading}: {subject}",
            html=html,
            text=text,
            idempotency_key=idempotency_key,
            reply_to=reply_to,
        )
    except (EmailDeliveryError, ValueError):
        return "failed"
    return "sent"


async def set_support_ticket_status(
    context: AuthContext,
    *,
    workspace_id: UUID,
    ticket_id: UUID,
    status: str,
) -> dict[str, Any]:
    _, _, role = await _ticket_context(context, workspace_id, ticket_id)
    if role not in SUPPORT_STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Only organization owners and admins can update ticket status.")
    if status not in {"open", "pending", "closed"}:
        raise HTTPException(status_code=422, detail="Ticket status is invalid.")
    result = await supabase_request(
        "rest/v1/rpc/set_support_ticket_status",
        context.access_token,
        method="POST",
        payload={"p_workspace_id": str(workspace_id), "p_ticket_id": str(ticket_id), "p_status": status},
    )
    if not isinstance(result, dict) or not result.get("id"):
        raise HTTPException(status_code=502, detail="Ticket status could not be updated.")
    return result


async def _generate_ai_content(messages: list[dict[str, Any]]) -> tuple[str, str]:
    settings = get_settings()
    if not _support_ai_ready():
        raise HTTPException(status_code=503, detail="AI support drafts are disabled until an approved provider is configured.")
    api_format = getattr(settings, "support_ai_api_format", "chat_completions")
    if not is_ai_provider_configured(settings.support_ai_api_url, api_format):
        raise HTTPException(status_code=503, detail="The AI support endpoint is not allowed.")

    sanitized_messages = [
        {"role": "assistant" if message.get("author_type") == "staff" else "user", "content": redact_for_ai(str(message.get("body", "")))}
        for message in messages[-20:]
    ]
    if not sanitized_messages:
        raise HTTPException(status_code=422, detail="Add a ticket message before generating an AI draft.")
    provider_messages = [
        {
            "role": "system",
            "content": "Summarize this support conversation and draft a concise, factual reply for staff review. Never promise refunds, access, timelines, or completed work. Return only JSON with string keys summary and reply_draft.",
        },
        *sanitized_messages,
    ]
    endpoint, payload = build_ai_request(
        api_url=settings.support_ai_api_url,
        api_format=api_format,
        model=settings.support_ai_model,
        messages=provider_messages,
        response_format={"type": "json_object"},
        max_tokens=500,
        temperature=0.2,
    )
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=False, trust_env=False) as client:
            response = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {settings.support_ai_api_key}"},
                json=payload,
            )
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="The AI support provider timed out.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="The AI support provider is unavailable.") from error
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="The AI support provider could not generate a draft.")
    try:
        content = extract_ai_response_content(response.json(), api_format)
        draft = json.loads(content)
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise HTTPException(status_code=502, detail="The AI support provider returned an invalid draft.") from error
    summary = draft.get("summary") if isinstance(draft, dict) else None
    reply_draft = draft.get("reply_draft") if isinstance(draft, dict) else None
    if not isinstance(summary, str) or not isinstance(reply_draft, str):
        raise HTTPException(status_code=502, detail="The AI support provider returned an invalid draft.")
    return summary[:2000], reply_draft[:10000]


async def generate_support_ai_draft(
    context: AuthContext,
    *,
    workspace_id: UUID,
    ticket_id: UUID,
) -> dict[str, Any]:
    workspace, _, role = await _ticket_context(context, workspace_id, ticket_id)
    if role not in SUPPORT_STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Only organization owners and admins can request AI drafts.")
    thread = await get_support_ticket(context, workspace_id=workspace_id, ticket_id=ticket_id)
    summary, reply_draft = await _generate_ai_content(thread["messages"])
    draft = await supabase_request(
        "rest/v1/rpc/upsert_support_ticket_ai_draft",
        context.access_token,
        method="POST",
        payload={
            "p_workspace_id": str(workspace_id),
            "p_ticket_id": str(ticket_id),
            "p_summary": summary,
            "p_reply_draft": reply_draft,
        },
    )
    if not isinstance(draft, dict):
        raise HTTPException(status_code=502, detail="The AI draft could not be saved for review.")
    return {"draft": draft, "sent": False}


async def review_support_ai_draft(
    context: AuthContext,
    *,
    workspace_id: UUID,
    ticket_id: UUID,
    status: str,
) -> dict[str, Any]:
    _, _, role = await _ticket_context(context, workspace_id, ticket_id)
    if role not in SUPPORT_STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Only organization owners and admins can review AI drafts.")
    if status not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="Draft review status is invalid.")
    result = await supabase_request(
        "rest/v1/rpc/review_support_ticket_ai_draft",
        context.access_token,
        method="POST",
        payload={"p_workspace_id": str(workspace_id), "p_ticket_id": str(ticket_id), "p_status": status},
    )
    if not isinstance(result, dict):
        raise HTTPException(status_code=404, detail="AI draft not found.")
    return result