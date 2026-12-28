import json
import hashlib
import secrets
from asyncio import gather
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.ai_workflows import generate_workflow_drafts, get_ai_status
from app.ai_credentials import (
    delete_ai_provider_credential,
    get_ai_provider_key,
    list_ai_provider_credentials,
    list_provider_models,
    save_ai_provider_credential,
)
from app.auth import ApiKeyContext, AuthContext, require_api_key, require_auth
from app.billing import (
    cancel_paddle_subscription,
    create_paddle_checkout,
    get_billing_status,
    handle_paddle_webhook,
    preview_paddle_trial_plan,
    update_paddle_trial_plan,
)
from app.config import get_settings
from app.execution_queue import enqueue_execution, get_execution_queue
from app.integrations import (
    complete_connection,
    create_connect_session,
    disconnect_connection,
    ai_node_execution_ready,
    http_node_execution_ready,
    list_provider_catalog,
    list_workspace_connections,
    list_workspace_node_capabilities,
    restricted_egress_ready,
)
from app.product_help import (
    answer_public_product_question,
    answer_workspace_product_question,
    public_copilot_status,
)
from app.schemas import (
    AIWorkflowDraftResponse,
    AIWorkflowDraftRequest,
    AIProviderCredentialUpsert,
    APIKeyCreate,
    BillingCheckoutRequest,
    BillingTrialPlanRequest,
    BillingTrialPlanUpdateRequest,
    BillingWorkspaceRequest,
    IntegrationConnectRequest,
    IntegrationConnectionCompleteRequest,
    NotificationPreferencesUpdate,
    OrganizationInvitationCreate,
    OrganizationUpdate,
    ProductCopilotRequest,
    ProductCopilotResponse,
    SupportAIDraftRequest,
    SupportAIDraftReviewRequest,
    SupportTicketCreateRequest,
    SupportTicketMessageCreateRequest,
    SupportTicketStatusRequest,
    WorkspaceCopilotRequest,
    WorkflowCreate,
    WorkflowDefinition,
    WorkflowPatch,
    WorkspaceCreate,
)
from app.sentry_triage import MAX_SENTRY_WEBHOOK_BYTES, receive_sentry_webhook
from app.sentry_triage import SENTRY_WEBHOOK_RESOURCE_MAX_LENGTH
from app.support import (
    add_support_message,
    create_support_ticket,
    download_support_attachment,
    generate_support_ai_draft,
    get_support_ticket,
    list_support_tickets,
    review_support_ai_draft,
    set_support_ticket_status,
    SUPPORT_ATTACHMENT_MAX_BYTES,
    upload_support_attachment,
)
from app.service_store import admin_supabase_request
from app.supabase_client import supabase_request
from worker.runner import (
    AI_NODE_TYPES,
    DATA_OPERATIONS,
    HTTP_NODE_TYPES,
    MAX_INPUT_BYTES,
    PROVIDER_OPERATIONS,
    REPLAYABLE_NODE_TYPES,
    WORKFLOW_NODE_TYPES,
    validate_ai_model_config,
    validate_data_config,
    validate_http_request_config,
    validate_provider_config,
)

router = APIRouter()


async def _read_request_body_limited(request: Request, maximum_bytes: int, detail: str) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > maximum_bytes:
            raise HTTPException(status_code=413, detail=detail)
    return bytes(body)


@router.get("/billing/status")
async def get_workspace_billing_status(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await get_billing_status(context, workspace_id)


@router.post("/billing/checkout")
async def create_billing_checkout(
    request: BillingCheckoutRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, str]:
    return await create_paddle_checkout(
        context,
        workspace_id=request.workspace_id,
        plan=request.plan,
        billing_interval=request.billing_interval,
    )


@router.post("/billing/trial-plan-preview")
async def preview_billing_trial_plan(
    request: BillingTrialPlanRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, str]:
    return await preview_paddle_trial_plan(
        context,
        workspace_id=request.workspace_id,
        plan=request.plan,
        billing_interval=request.billing_interval,
    )


@router.post("/billing/trial-plan")
async def update_billing_trial_plan(
    request: BillingTrialPlanUpdateRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, str]:
    return await update_paddle_trial_plan(
        context,
        workspace_id=request.workspace_id,
        plan=request.plan,
        expected_amount=request.expected_amount,
        expected_currency_code=request.expected_currency_code,
        billing_interval=request.billing_interval,
    )


@router.post("/billing/cancel")
async def cancel_billing_subscription(
    request: BillingWorkspaceRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await cancel_paddle_subscription(context, workspace_id=request.workspace_id)


@router.post("/billing/webhook")
async def paddle_webhook(
    request: Request,
    signature: str | None = Header(default=None, alias="Paddle-Signature"),
) -> dict[str, Any]:
    raw_body = await _read_request_body_limited(request, 1024 * 1024, "Billing notification payload is too large.")
    return await handle_paddle_webhook(raw_body, signature or "")


@router.post("/sentry/webhook")
async def sentry_webhook(
    request: Request,
    signature: str | None = Header(default=None, alias="Sentry-Hook-Signature"),
    resource: str = Header(default="issue", alias="Sentry-Hook-Resource", max_length=SENTRY_WEBHOOK_RESOURCE_MAX_LENGTH),
) -> dict[str, Any]:
    raw_body = await _read_request_body_limited(request, MAX_SENTRY_WEBHOOK_BYTES, "Sentry webhook payload is too large.")
    return await receive_sentry_webhook(raw_body, signature or "", resource)


@router.get("/support/tickets")
async def get_support_tickets(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await list_support_tickets(context, workspace_id)


@router.post("/support/tickets")
async def post_support_ticket(
    request: SupportTicketCreateRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await create_support_ticket(
        context,
        workspace_id=request.workspace_id,
        submission_id=request.submission_id,
        subject=request.subject,
        category=request.category,
        message=request.message,
    )


@router.get("/support/tickets/{ticket_id}")
async def get_support_ticket_detail(
    ticket_id: UUID,
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await get_support_ticket(context, workspace_id=workspace_id, ticket_id=ticket_id)


@router.post("/support/tickets/{ticket_id}/attachments", status_code=status.HTTP_201_CREATED)
async def post_support_ticket_attachment(
    ticket_id: UUID,
    request: Request,
    workspace_id: UUID,
    filename: str,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    content = await _read_request_body_limited(request, SUPPORT_ATTACHMENT_MAX_BYTES, "The attachment must be 5 MB or smaller.")
    return await upload_support_attachment(
        context,
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        file_name=filename,
        content_type=request.headers.get("content-type", "application/octet-stream"),
        content=content,
    )


@router.get("/support/tickets/{ticket_id}/attachments/{attachment_id}")
async def get_support_ticket_attachment(
    ticket_id: UUID,
    attachment_id: UUID,
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> Response:
    content, file_name, content_type = await download_support_attachment(
        context,
        workspace_id=workspace_id,
        ticket_id=ticket_id,
        attachment_id=attachment_id,
    )
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/support/tickets/{ticket_id}/messages")
async def post_support_ticket_message(
    ticket_id: UUID,
    request: SupportTicketMessageCreateRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await add_support_message(
        context,
        workspace_id=request.workspace_id,
        ticket_id=ticket_id,
        body=request.body,
        internal=request.internal,
    )


@router.patch("/support/tickets/{ticket_id}/status")
async def patch_support_ticket_status(
    ticket_id: UUID,
    request: SupportTicketStatusRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await set_support_ticket_status(
        context,
        workspace_id=request.workspace_id,
        ticket_id=ticket_id,
        status=request.status,
    )


@router.post("/support/tickets/{ticket_id}/ai-draft")
async def post_support_ai_draft(
    ticket_id: UUID,
    request: SupportAIDraftRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await generate_support_ai_draft(context, workspace_id=request.workspace_id, ticket_id=ticket_id)


@router.get("/ai/status")
async def get_sturdy_ai_status(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await get_ai_status(context, workspace_id)


@router.post("/ai/workflow-drafts", response_model=AIWorkflowDraftResponse)
async def post_ai_workflow_drafts(
    request: AIWorkflowDraftRequest,
    context: AuthContext = Depends(require_auth),
) -> AIWorkflowDraftResponse:
    return await generate_workflow_drafts(
        context,
        workspace_id=request.workspace_id,
        prompt=request.prompt,
        max_drafts=request.max_drafts,
        ai_disclosure_accepted=request.ai_disclosure_accepted,
    )


@router.get("/ai/public-status")
async def get_public_ai_status() -> dict[str, Any]:
    return public_copilot_status()


@router.post("/ai/public-help", response_model=ProductCopilotResponse)
async def post_public_product_help(
    request: ProductCopilotRequest,
    http_request: Request,
) -> ProductCopilotResponse:
    return await answer_public_product_question(request, http_request)


@router.post("/ai/workspace-help", response_model=ProductCopilotResponse)
async def post_workspace_product_help(
    request: WorkspaceCopilotRequest,
    context: AuthContext = Depends(require_auth),
) -> ProductCopilotResponse:
    return await answer_workspace_product_question(context, request)


@router.post("/support/tickets/{ticket_id}/ai-draft/review")
async def review_support_ticket_ai_draft(
    ticket_id: UUID,
    request: SupportAIDraftReviewRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await review_support_ai_draft(
        context,
        workspace_id=request.workspace_id,
        ticket_id=ticket_id,
        status=request.status,
    )


@router.get("/integrations/catalog")
async def get_integrations_catalog(
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    return await list_provider_catalog()


@router.get("/integrations/connections")
async def get_integration_connections(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await list_workspace_connections(context, workspace_id)


@router.get("/workflow/capabilities")
async def get_workflow_capabilities(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await list_workspace_node_capabilities(context, workspace_id)


@router.post("/integrations/connect-session")
async def create_integration_connect_session(
    request: IntegrationConnectRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await create_connect_session(
        context,
        workspace_id=request.workspace_id,
        provider=request.provider,
        integration_id=request.integration_id,
    )


@router.post("/integrations/connections")
async def save_integration_connection(
    request: IntegrationConnectionCompleteRequest,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    return await complete_connection(
        context,
        workspace_id=request.workspace_id,
        provider=request.provider,
        integration_id=request.integration_id,
        connection_id=request.connection_id,
    )


@router.delete("/integrations/connections/{connection_record_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_integration_connection(
    connection_record_id: UUID,
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> Response:
    await disconnect_connection(context, workspace_id=workspace_id, connection_record_id=connection_record_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me")
async def get_current_user(context: AuthContext = Depends(require_auth)) -> dict[str, Any]:
    return context.user


@router.get("/organizations")
async def list_organizations(context: AuthContext = Depends(require_auth)) -> list[dict[str, Any]]:
    memberships = await supabase_request(
        "rest/v1/organization_members",
        context.access_token,
        params={"select": "organization_id", "user_id": f"eq.{context.user['id']}", "order": "created_at.asc"},
    )
    ids = [row["organization_id"] for row in memberships if row.get("organization_id")]
    if not ids:
        return []
    return await supabase_request(
        "rest/v1/organizations",
        context.access_token,
        params={
            "select": "id,name,plan,trial_ends_at,created_at",
            "id": f"in.({','.join(ids)})",
            "order": "created_at.asc",
        },
    )


async def _organization_role(context: AuthContext, organization_id: UUID) -> str:
    members = await supabase_request(
        "rest/v1/organization_members",
        context.access_token,
        params={
            "select": "role",
            "organization_id": f"eq.{organization_id}",
            "user_id": f"eq.{context.user['id']}",
            "limit": "1",
        },
    )
    if not members:
        raise HTTPException(status_code=404, detail="Organization not found.")
    return str(members[0].get("role", ""))


async def _require_ai_provider_admin(context: AuthContext, organization_id: UUID) -> None:
    role = await _organization_role(context, organization_id)
    if role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only an organization owner or admin can manage AI provider credentials.")


@router.get("/organizations/{organization_id}/ai-provider-credentials")
async def get_organization_ai_provider_credentials(
    organization_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    await _require_ai_provider_admin(context, organization_id)
    return await list_ai_provider_credentials(organization_id)


@router.put("/organizations/{organization_id}/ai-provider-credentials/{provider}")
async def put_organization_ai_provider_credential(
    organization_id: UUID,
    provider: str,
    request: AIProviderCredentialUpsert,
    context: AuthContext = Depends(require_auth),
) -> dict[str, str]:
    await _require_ai_provider_admin(context, organization_id)
    return await save_ai_provider_credential(
        organization_id,
        provider,
        request.api_key,
        UUID(context.user["id"]),
    )


@router.delete("/organizations/{organization_id}/ai-provider-credentials/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_organization_ai_provider_credential(
    organization_id: UUID,
    provider: str,
    context: AuthContext = Depends(require_auth),
) -> Response:
    await _require_ai_provider_admin(context, organization_id)
    await delete_ai_provider_credential(organization_id, provider)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/organizations/{organization_id}/ai-provider-credentials/{provider}/models")
async def get_organization_ai_provider_models(
    organization_id: UUID,
    provider: str,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    await _require_ai_provider_admin(context, organization_id)
    api_key = await get_ai_provider_key(organization_id, provider)
    return {"provider": provider, "models": await list_provider_models(provider, api_key)}


@router.get("/ai/models")
async def get_workspace_ai_provider_models(
    workspace_id: UUID,
    provider: str,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    workspaces = await supabase_request(
        "rest/v1/workspaces",
        context.access_token,
        params={"select": "organization_id", "id": f"eq.{workspace_id}", "limit": "1"},
    )
    if not workspaces:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    organization_id = UUID(workspaces[0]["organization_id"])
    role = await _organization_role(context, organization_id)
    if role not in {"owner", "admin", "member"}:
        raise HTTPException(status_code=403, detail="A workspace member is required to list AI models.")
    api_key = await get_ai_provider_key(organization_id, provider)
    return {"provider": provider, "models": await list_provider_models(provider, api_key)}


@router.get("/ai/provider-status")
async def get_workspace_ai_provider_status(
    workspace_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    workspaces = await supabase_request(
        "rest/v1/workspaces",
        context.access_token,
        params={"select": "organization_id", "id": f"eq.{workspace_id}", "limit": "1"},
    )
    if not workspaces:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    organization_id = UUID(workspaces[0]["organization_id"])
    role = await _organization_role(context, organization_id)
    if role not in {"owner", "admin", "member"}:
        raise HTTPException(status_code=403, detail="A workspace member is required to view provider status.")
    return await list_ai_provider_credentials(organization_id)


@router.patch("/organizations/{organization_id}")
async def update_organization(
    organization_id: UUID,
    request: OrganizationUpdate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    role = await _organization_role(context, organization_id)
    if role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only an owner or admin can update the organization.")
    updated = await supabase_request(
        "rest/v1/organizations",
        context.access_token,
        method="PATCH",
        params={"select": "id,name,plan,trial_ends_at", "id": f"eq.{organization_id}"},
        payload={"name": request.name},
        prefer="return=representation",
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Organization not found.")
    return updated[0]


@router.get("/organizations/{organization_id}/members")
async def list_organization_members(
    organization_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    current_role = await _organization_role(context, organization_id)
    if current_role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only an owner or admin can manage team members.")
    members = await supabase_request(
        "rest/v1/organization_members",
        context.access_token,
        params={"select": "user_id,role,created_at", "organization_id": f"eq.{organization_id}", "order": "created_at.asc"},
    )
    invitations = await admin_supabase_request(
        "rest/v1/organization_invitations",
        params={
            "select": "id,email,role,created_at,expires_at,invited_user_id",
            "organization_id": f"eq.{organization_id}",
            "accepted_at": "is.null",
            "expires_at": f"gt.{datetime.now(timezone.utc).isoformat()}",
            "order": "created_at.desc",
        },
    )
    pending_user_ids = {invitation["invited_user_id"] for invitation in invitations if invitation.get("invited_user_id")}
    members = [member for member in members if member["user_id"] not in pending_user_ids]
    profiles = await gather(*(
        admin_supabase_request(f"auth/v1/admin/users/{member['user_id']}")
        for member in members
    ))
    member_rows = []
    for member, profile in zip(members, profiles, strict=True):
        profile_user = profile.get("user", profile) if isinstance(profile, dict) else {}
        member_rows.append({
            "user_id": member["user_id"],
            "email": profile_user.get("email") if isinstance(profile_user, dict) else None,
            "role": member["role"],
            "created_at": member["created_at"],
        })
    return {"members": member_rows, "invitations": invitations, "role": current_role}


@router.post("/organizations/{organization_id}/invitations", status_code=status.HTTP_201_CREATED)
async def invite_organization_member(
    organization_id: UUID,
    request: OrganizationInvitationCreate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    role = await _organization_role(context, organization_id)
    if role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only an owner or admin can invite team members.")
    stale_invitations = await admin_supabase_request(
        "rest/v1/organization_invitations",
        params={
            "select": "id,invited_user_id,role",
            "organization_id": f"eq.{organization_id}",
            "email": f"eq.{request.email}",
            "accepted_at": "is.null",
            "expires_at": f"lte.{datetime.now(timezone.utc).isoformat()}",
        },
    )
    for stale_invitation in stale_invitations:
        if stale_invitation.get("invited_user_id"):
            await admin_supabase_request(
                "rest/v1/organization_members",
                method="DELETE",
                params={
                    "organization_id": f"eq.{organization_id}",
                    "user_id": f"eq.{stale_invitation['invited_user_id']}",
                    "role": f"eq.{stale_invitation['role']}",
                },
            )
        await admin_supabase_request(
            "rest/v1/organization_invitations",
            method="DELETE",
            params={"id": f"eq.{stale_invitation['id']}"},
        )
    existing = await admin_supabase_request(
        "rest/v1/organization_invitations",
        params={
            "select": "id",
            "organization_id": f"eq.{organization_id}",
            "email": f"eq.{request.email}",
            "accepted_at": "is.null",
            "limit": "1",
        },
    )
    if existing:
        raise HTTPException(status_code=409, detail="An invitation for this email is already active.")
    invitation_result = await admin_supabase_request(
        "rest/v1/rpc/create_organization_invitation_with_plan_limit",
        method="POST",
        payload={
            "p_organization_id": str(organization_id),
            "p_email": request.email,
            "p_role": request.role,
            "p_invited_by": context.user["id"],
        },
    )
    if not isinstance(invitation_result, dict):
        raise HTTPException(status_code=502, detail="The invitation could not be reserved.")
    invitation_status = invitation_result.get("status")
    if invitation_status == "seat_limit":
        raise HTTPException(status_code=409, detail="Standard includes three total seats, including the owner. Upgrade the plan to invite more members.")
    if invitation_status == "already_member":
        raise HTTPException(status_code=409, detail="This person is already a member of the organization.")
    if invitation_status == "access_denied":
        raise HTTPException(status_code=403, detail="Only an owner or admin can invite team members.")
    if invitation_status != "created" or not isinstance(invitation_result.get("invitation"), dict):
        raise HTTPException(status_code=422, detail="The invitation details are not valid.")
    invitation = invitation_result["invitation"]
    try:
        await admin_supabase_request(
            "auth/v1/invite",
            method="POST",
            payload={"email": request.email},
        )
    except HTTPException as error:
        await admin_supabase_request(
            "rest/v1/organization_invitations",
            method="DELETE",
            params={"id": f"eq.{invitation['id']}"},
        )
        raise HTTPException(status_code=502, detail="The invitation email could not be sent. Check the address and try again.") from error
    return {"id": invitation["id"], "email": invitation["email"], "role": invitation["role"], "status": "sent"}


@router.delete("/organizations/{organization_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_organization_invitation(
    organization_id: UUID,
    invitation_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> Response:
    role = await _organization_role(context, organization_id)
    if role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only an owner or admin can revoke invitations.")
    invitations = await admin_supabase_request(
        "rest/v1/organization_invitations",
        params={
            "select": "id,invited_user_id,accepted_at,role",
            "id": f"eq.{invitation_id}",
            "organization_id": f"eq.{organization_id}",
            "accepted_at": "is.null",
            "limit": "1",
        },
    )
    if not invitations:
        raise HTTPException(status_code=404, detail="Invitation not found.")
    invitation = invitations[0]
    if invitation.get("invited_user_id"):
        await admin_supabase_request(
            "rest/v1/organization_members",
            method="DELETE",
            params={
                "organization_id": f"eq.{organization_id}",
                "user_id": f"eq.{invitation['invited_user_id']}",
                "role": f"eq.{invitation['role']}",
            },
        )
    await admin_supabase_request(
        "rest/v1/organization_invitations",
        method="DELETE",
        params={"id": f"eq.{invitation_id}", "organization_id": f"eq.{organization_id}", "accepted_at": "is.null"},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/organizations/invitations/accept")
async def accept_organization_invitations(context: AuthContext = Depends(require_auth)) -> dict[str, int]:
    accepted = await supabase_request(
        "rest/v1/organization_invitations",
        context.access_token,
        method="PATCH",
        params={"select": "id", "invited_user_id": f"eq.{context.user['id']}", "accepted_at": "is.null"},
        payload={"accepted_at": datetime.now(timezone.utc).isoformat()},
        prefer="return=representation",
    )
    return {"accepted": len(accepted)}


@router.get("/organizations/{organization_id}/notification-preferences")
async def get_notification_preferences(
    organization_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    preferences = await supabase_request(
        "rest/v1/organization_notification_preferences",
        context.access_token,
        params={"select": "workflow_failure_emails,support_update_emails,updated_at", "organization_id": f"eq.{organization_id}", "user_id": f"eq.{context.user['id']}", "limit": "1"},
    )
    if preferences:
        return preferences[0]
    return {"workflow_failure_emails": True, "support_update_emails": True, "updated_at": None}


@router.put("/organizations/{organization_id}/notification-preferences")
async def save_notification_preferences(
    organization_id: UUID,
    request: NotificationPreferencesUpdate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    role = await _organization_role(context, organization_id)
    payload = {
        "organization_id": str(organization_id),
        "user_id": context.user["id"],
        **request.model_dump(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    result = await supabase_request(
        "rest/v1/organization_notification_preferences?on_conflict=organization_id,user_id",
        context.access_token,
        method="POST",
        params={"select": "workflow_failure_emails,support_update_emails,updated_at"},
        payload=payload,
        prefer="resolution=merge-duplicates,return=representation",
    )
    if not result:
        raise HTTPException(status_code=403 if not role else 502, detail="Notification preferences could not be saved.")
    return result[0]


@router.get("/organizations/{organization_id}/api-keys")
async def list_organization_api_keys(
    organization_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    role = await _organization_role(context, organization_id)
    if role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only an owner or admin can view API keys.")
    return await admin_supabase_request(
        "rest/v1/api_keys",
        params={
            "select": "id,name,key_prefix,key_suffix,created_at,last_used_at",
            "organization_id": f"eq.{organization_id}",
            "order": "created_at.desc",
        },
    )


@router.post("/organizations/{organization_id}/api-keys", status_code=status.HTTP_201_CREATED)
async def create_organization_api_key(
    organization_id: UUID,
    request: APIKeyCreate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    role = await _organization_role(context, organization_id)
    if role != "owner":
        raise HTTPException(status_code=403, detail="Only the organization owner can create API keys.")
    existing = await admin_supabase_request(
        "rest/v1/api_keys",
        params={"select": "id", "organization_id": f"eq.{organization_id}", "limit": "10"},
    )
    if len(existing) >= 10:
        raise HTTPException(status_code=409, detail="This organization has reached its API key limit.")
    secret = f"sturdy_live_{secrets.token_urlsafe(32)}"
    prefix = "sturdy_live_"
    rows = await admin_supabase_request(
        "rest/v1/api_keys",
        method="POST",
        params={"select": "id,name,key_prefix,key_suffix,created_at,last_used_at"},
        payload={
            "organization_id": str(organization_id),
            "name": request.name,
            "key_hash": hashlib.sha256(secret.encode("utf-8")).hexdigest(),
            "key_prefix": prefix,
            "key_suffix": secret[-4:],
            "created_by": context.user["id"],
        },
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=502, detail="The API key could not be created.")
    key_record = rows[0]
    try:
        await admin_supabase_request(
            "rest/v1/audit_logs",
            method="POST",
            payload={"organization_id": str(organization_id), "actor_id": context.user["id"], "action": "api_key.created", "target": str(key_record["id"])},
            prefer="return=minimal",
        )
    except HTTPException as error:
        try:
            await admin_supabase_request(
                "rest/v1/api_keys",
                method="DELETE",
                params={"id": f"eq.{key_record['id']}", "organization_id": f"eq.{organization_id}"},
            )
        except HTTPException:
            pass
        raise HTTPException(status_code=503, detail="The API key could not be saved securely. Try again.") from error
    return {**key_record, "key": secret}


@router.delete("/organizations/{organization_id}/api-keys/{api_key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_organization_api_key(
    organization_id: UUID,
    api_key_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> Response:
    role = await _organization_role(context, organization_id)
    if role != "owner":
        raise HTTPException(status_code=403, detail="Only the organization owner can revoke API keys.")
    existing = await admin_supabase_request(
        "rest/v1/api_keys",
        params={"select": "id", "id": f"eq.{api_key_id}", "organization_id": f"eq.{organization_id}", "limit": "1"},
    )
    if not existing:
        raise HTTPException(status_code=404, detail="API key not found.")
    await admin_supabase_request(
        "rest/v1/api_keys",
        method="DELETE",
        params={"id": f"eq.{api_key_id}", "organization_id": f"eq.{organization_id}"},
    )
    await admin_supabase_request(
        "rest/v1/audit_logs",
        method="POST",
        payload={"organization_id": str(organization_id), "actor_id": context.user["id"], "action": "api_key.revoked", "target": str(api_key_id)},
        prefer="return=minimal",
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/v1/workflows")
async def list_api_key_workflows(
    context: ApiKeyContext = Depends(require_api_key),
) -> list[dict[str, Any]]:
    return await admin_supabase_request(
        "rest/v1/workflows",
        params={
            "select": "id,workspace_id,name,status,created_at,updated_at",
            "organization_id": f"eq.{context.organization_id}",
            "order": "updated_at.desc",
            "limit": "100",
        },
    )


@router.get("/v1/executions")
async def list_api_key_executions(
    limit: int = Query(default=50, ge=1, le=100),
    context: ApiKeyContext = Depends(require_api_key),
) -> list[dict[str, Any]]:
    return await admin_supabase_request(
        "rest/v1/executions",
        params={
            "select": "id,workflow_id,status,started_at,finished_at",
            "organization_id": f"eq.{context.organization_id}",
            "order": "started_at.desc",
            "limit": str(limit),
        },
    )


@router.get("/workspaces")
async def list_workspaces(context: AuthContext = Depends(require_auth)) -> list[dict[str, Any]]:
    return await supabase_request(
        "rest/v1/workspaces",
        context.access_token,
        params={"select": "id,organization_id,name,created_at", "order": "created_at.asc"},
    )


@router.post("/workspaces", status_code=status.HTTP_201_CREATED)
async def create_workspace(
    request: WorkspaceCreate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    result = await supabase_request(
        "rest/v1/rpc/create_workspace_with_plan_limit",
        context.access_token,
        method="POST",
        payload={"p_organization_id": str(request.organization_id), "p_name": request.name},
    )
    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="The workspace could not be created.")
    if result.get("status") == "workspace_limit":
        raise HTTPException(status_code=409, detail="Standard includes one workspace. Upgrade to Pro to create more workspaces.")
    if result.get("status") == "access_denied":
        raise HTTPException(status_code=403, detail="Only an owner or admin can create a workspace.")
    if result.get("status") == "invalid_name":
        raise HTTPException(status_code=422, detail="Enter a valid workspace name.")
    if result.get("status") != "created" or not isinstance(result.get("workspace"), dict):
        raise HTTPException(status_code=502, detail="The workspace could not be created.")
    return result["workspace"]


@router.get("/workflows")
async def list_workflows(
    workspace_id: UUID | None = None,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    params = {"select": "id,workspace_id,organization_id,name,status,current_version_id,created_at,updated_at", "order": "updated_at.desc"}
    if workspace_id:
        params["workspace_id"] = f"eq.{workspace_id}"
    return await supabase_request("rest/v1/workflows", context.access_token, params=params)


@router.post("/workflows", status_code=status.HTTP_201_CREATED)
async def create_workflow(
    request: WorkflowCreate,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    result = await supabase_request(
        "rest/v1/rpc/create_workflow",
        context.access_token,
        method="POST",
        payload={
            "p_workspace_id": str(request.workspace_id),
            "p_name": request.name,
            "p_definition": request.definition.model_dump(mode="json"),
        },
    )
    if isinstance(result, list):
        return result[0]
    return result


@router.get("/workflows/{workflow_id}")
async def get_workflow(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    rows = await supabase_request(
        "rest/v1/workflows",
        context.access_token,
        params={"select": "id,workspace_id,organization_id,name,status,current_version_id,created_at,updated_at", "id": f"eq.{workflow_id}", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    workflow = rows[0]
    if workflow.get("current_version_id"):
        versions = await supabase_request(
            "rest/v1/workflow_versions",
            context.access_token,
            params={"select": "id,version_number,definition,created_at", "id": f"eq.{workflow['current_version_id']}", "limit": "1"},
        )
        workflow["current_version"] = versions[0] if versions else None
    return workflow


@router.patch("/workflows/{workflow_id}")
async def update_workflow(
    workflow_id: UUID,
    request: WorkflowPatch,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    changes = request.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Provide a workflow name or status to update.")
    rows = await supabase_request(
        "rest/v1/workflows",
        context.access_token,
        method="PATCH",
        params={"id": f"eq.{workflow_id}", "select": "id,workspace_id,organization_id,name,status,current_version_id,created_at,updated_at"},
        payload=changes,
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    return rows[0]


@router.delete("/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> Response:
    await supabase_request(
        "rest/v1/rpc/delete_workflow",
        context.access_token,
        method="POST",
        payload={"p_workflow_id": str(workflow_id)},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/workflows/{workflow_id}/versions")
async def list_workflow_versions(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    return await supabase_request(
        "rest/v1/workflow_versions",
        context.access_token,
        params={"select": "id,workflow_id,version_number,definition,created_by,created_at", "workflow_id": f"eq.{workflow_id}", "order": "version_number.desc"},
    )


@router.post("/workflows/{workflow_id}/versions", status_code=status.HTTP_201_CREATED)
async def create_workflow_version(
    workflow_id: UUID,
    definition: WorkflowDefinition,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    result = await supabase_request(
        "rest/v1/rpc/create_workflow_version",
        context.access_token,
        method="POST",
        payload={"p_workflow_id": str(workflow_id), "p_definition": definition.model_dump(mode="json")},
    )
    if isinstance(result, list):
        return result[0]
    return result


@router.get("/executions")
async def list_executions(
    limit: int = 50,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    bounded_limit = min(max(limit, 1), 100)
    return await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={"select": "id,workflow_id,workflow_version_id,organization_id,status,started_at,finished_at,triggered_by", "order": "started_at.desc", "limit": str(bounded_limit)},
    )


@router.get("/dashboard/execution-metrics")
async def get_dashboard_execution_metrics(
    organization_id: UUID,
    current_start: datetime,
    previous_start: datetime,
    context: AuthContext = Depends(require_auth),
) -> dict[str, int]:
    if current_start.utcoffset() is None or previous_start.utcoffset() is None:
        raise HTTPException(status_code=422, detail="Both period dates must include a timezone.")
    if previous_start >= current_start:
        raise HTTPException(status_code=422, detail="The previous period must start before the current period.")
    result = await supabase_request(
        "rest/v1/rpc/get_dashboard_execution_metrics",
        context.access_token,
        method="POST",
        payload={
            "p_organization_id": str(organization_id),
            "p_current_start": current_start.astimezone(timezone.utc).isoformat(),
            "p_previous_start": previous_start.astimezone(timezone.utc).isoformat(),
        },
    )
    if isinstance(result, list) and result:
        return result[0]
    if isinstance(result, dict):
        return result
    return {"current_runs": 0, "previous_runs": 0, "current_succeeded": 0, "current_failed": 0, "previous_succeeded": 0, "previous_failed": 0}


@router.get("/executions/{execution_id}")
async def get_execution(
    execution_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    rows = await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={"select": "id,workflow_id,workflow_version_id,organization_id,status,started_at,finished_at,triggered_by,created_at", "id": f"eq.{execution_id}", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Execution not found.")
    return rows[0]


@router.get("/executions/{execution_id}/steps")
async def list_execution_steps(
    execution_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> list[dict[str, Any]]:
    executions = await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={"select": "id,workflow_version_id", "id": f"eq.{execution_id}", "limit": "1"},
    )
    if not executions:
        raise HTTPException(status_code=404, detail="Execution not found.")
    version_id = executions[0]["workflow_version_id"]
    steps = await supabase_request(
        "rest/v1/execution_steps",
        context.access_token,
        params={"select": "id,execution_id,node_id,status,input,output,error,started_at,finished_at,created_at", "execution_id": f"eq.{execution_id}", "order": "created_at.asc"},
    )
    nodes = await supabase_request(
        "rest/v1/nodes",
        context.access_token,
        params={"select": "id,node_key,type,config", "workflow_version_id": f"eq.{version_id}"},
    )
    node_by_id = {node["id"]: node for node in nodes}
    enriched_steps = []
    for step in steps:
        node = node_by_id.get(step.get("node_id"))
        node_type = str(node.get("type", "")) if node else ""
        node_config = node.get("config") if node and isinstance(node.get("config"), dict) else {}
        replayable = step.get("status") == "failed" and bool(node) and node_type in REPLAYABLE_NODE_TYPES
        if node_type in PROVIDER_OPERATIONS and not restricted_egress_ready():
            replayable = False
        if node_type in AI_NODE_TYPES and not ai_node_execution_ready():
            replayable = False
        if node_type in HTTP_NODE_TYPES and not http_node_execution_ready():
            replayable = False
        enriched_steps.append({
            **step,
            "node_key": node.get("node_key") if node else None,
            "node_type": node_type or None,
            "node_label": node_config.get("label") or (node_type.replace(".", " / ") if node_type else "Execution"),
            "replayable": replayable,
        })
    return enriched_steps


@router.post("/workflows/{workflow_id}/execute", status_code=status.HTTP_202_ACCEPTED)
async def execute_workflow(
    workflow_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    if not get_settings().redis_url:
        raise HTTPException(status_code=503, detail="The execution queue is not configured.")
    queue = await run_in_threadpool(get_execution_queue)
    workflows = await supabase_request(
        "rest/v1/workflows",
        context.access_token,
        params={"select": "id,current_version_id", "id": f"eq.{workflow_id}", "limit": "1"},
    )
    if not workflows:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    workflow = workflows[0]
    version_id = workflow.get("current_version_id")
    if not version_id:
        raise HTTPException(status_code=409, detail="Save a workflow version before running it.")

    versions = await supabase_request(
        "rest/v1/workflow_versions",
        context.access_token,
        params={"select": "definition", "id": f"eq.{version_id}", "limit": "1"},
    )
    if not versions:
        raise HTTPException(status_code=409, detail="The current workflow version is unavailable.")
    try:
        definition = WorkflowDefinition.model_validate(versions[0]["definition"])
    except ValidationError as error:
        raise HTTPException(
            status_code=422,
            detail="This saved workflow has invalid connections or settings. Open it in the editor, correct them, and save a new version before running.",
        ) from error
    if not any(node.type == "trigger.manual" for node in definition.nodes):
        raise HTTPException(status_code=422, detail="Add a manual trigger before running this workflow.")
    provider_nodes = [node for node in definition.nodes if node.type in PROVIDER_OPERATIONS]
    ai_nodes = [node for node in definition.nodes if node.type in AI_NODE_TYPES]
    http_nodes = [node for node in definition.nodes if node.type in HTTP_NODE_TYPES]
    if provider_nodes and not restricted_egress_ready():
        raise HTTPException(status_code=503, detail="Restricted provider egress is not configured for this deployment.")
    if ai_nodes and not ai_node_execution_ready():
        raise HTTPException(status_code=503, detail="BYO AI provider execution is not configured for this deployment.")
    if http_nodes and not http_node_execution_ready():
        raise HTTPException(status_code=503, detail="Generic HTTP execution is not configured with an approved host allowlist.")
    if provider_nodes or ai_nodes or http_nodes:
        for node in [*provider_nodes, *ai_nodes, *http_nodes]:
            try:
                if node.type in AI_NODE_TYPES:
                    validate_ai_model_config(node.config)
                elif node.type in HTTP_NODE_TYPES:
                    validate_http_request_config(node.config, get_settings().http_request_allowed_hosts)
                else:
                    validate_provider_config(node.type, node.config)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error
    unsupported_types = sorted({
        node.type for node in definition.nodes
        if node.type not in WORKFLOW_NODE_TYPES
    })
    if unsupported_types:
        raise HTTPException(
            status_code=422,
            detail="This execution build does not support one or more workflow operations.",
        )
    for node in definition.nodes:
        if node.type in DATA_OPERATIONS:
            try:
                validate_data_config(node.type, node.config)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from error

    created = await supabase_request(
        "rest/v1/rpc/create_workflow_execution",
        context.access_token,
        method="POST",
        payload={"p_workflow_id": str(workflow_id)},
    )
    execution = created[0] if isinstance(created, list) else created
    execution_id = UUID(execution["id"])
    try:
        await run_in_threadpool(enqueue_execution, queue, execution_id)
    except Exception as error:
        try:
            await supabase_request(
                "rest/v1/rpc/mark_execution_enqueue_failed",
                context.access_token,
                method="POST",
                payload={"p_execution_id": str(execution_id)},
            )
        except HTTPException:
            pass
        raise HTTPException(status_code=503, detail="The execution could not be added to the queue.") from error
    return {"id": str(execution_id), "workflow_id": str(workflow_id), "status": "queued"}


@router.post("/executions/{execution_id}/replay", status_code=status.HTTP_202_ACCEPTED)
async def replay_execution(
    execution_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    if not get_settings().redis_url:
        raise HTTPException(status_code=503, detail="The execution queue is not configured.")
    queue = await run_in_threadpool(get_execution_queue)
    source_rows = await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={"select": "id,status", "id": f"eq.{execution_id}", "limit": "1"},
    )
    if not source_rows:
        raise HTTPException(status_code=404, detail="Execution not found.")
    if source_rows[0]["status"] != "failed":
        raise HTTPException(status_code=409, detail="Only failed executions can be replayed.")

    created = await supabase_request(
        "rest/v1/rpc/create_workflow_replay",
        context.access_token,
        method="POST",
        payload={"p_execution_id": str(execution_id)},
    )
    replay = created[0] if isinstance(created, list) else created
    replay_id = UUID(replay["id"])
    try:
        await run_in_threadpool(enqueue_execution, queue, replay_id)
    except Exception as error:
        try:
            await supabase_request(
                "rest/v1/rpc/mark_execution_enqueue_failed",
                context.access_token,
                method="POST",
                payload={"p_execution_id": str(replay_id)},
            )
        except HTTPException:
            pass
        raise HTTPException(status_code=503, detail="The replay could not be added to the queue.") from error
    return {"id": str(replay_id), "status": "queued", "replayed_execution_id": str(execution_id)}


@router.post("/executions/{execution_id}/steps/{step_id}/replay", status_code=status.HTTP_202_ACCEPTED)
async def replay_execution_step(
    execution_id: UUID,
    step_id: UUID,
    context: AuthContext = Depends(require_auth),
) -> dict[str, str]:
    if not get_settings().redis_url:
        raise HTTPException(status_code=503, detail="The execution queue is not configured.")
    queue = await run_in_threadpool(get_execution_queue)
    source_rows = await supabase_request(
        "rest/v1/executions",
        context.access_token,
        params={
            "select": "id,status,workflow_id,workflow_version_id",
            "id": f"eq.{execution_id}",
            "limit": "1",
        },
    )
    if not source_rows:
        raise HTTPException(status_code=404, detail="Execution not found.")
    source = source_rows[0]
    if source["status"] != "failed":
        raise HTTPException(status_code=409, detail="Only a failed step can be replayed.")

    step_rows = await supabase_request(
        "rest/v1/execution_steps",
        context.access_token,
        params={
            "select": "id,node_id,status,input",
            "id": f"eq.{step_id}",
            "execution_id": f"eq.{execution_id}",
            "limit": "1",
        },
    )
    if not step_rows:
        raise HTTPException(status_code=404, detail="Execution step not found.")
    step = step_rows[0]
    if step["status"] != "failed" or not step.get("node_id"):
        raise HTTPException(status_code=409, detail="This failed step cannot be replayed on its own.")

    node_rows = await supabase_request(
        "rest/v1/nodes",
        context.access_token,
        params={
            "select": "id,node_key,type,config",
            "id": f"eq.{step['node_id']}",
            "workflow_version_id": f"eq.{source['workflow_version_id']}",
            "limit": "1",
        },
    )
    if not node_rows:
        raise HTTPException(status_code=409, detail="The failed step is not available in its saved workflow version.")
    node = node_rows[0]
    if node.get("type") not in REPLAYABLE_NODE_TYPES:
        raise HTTPException(status_code=409, detail="This type of step cannot be replayed on its own.")
    if node.get("type") in PROVIDER_OPERATIONS and not restricted_egress_ready():
        raise HTTPException(status_code=503, detail="This step is not available for replay right now.")
    if node.get("type") in AI_NODE_TYPES and not ai_node_execution_ready():
        raise HTTPException(status_code=503, detail="This AI step is not available for replay right now.")
    if node.get("type") in HTTP_NODE_TYPES and not http_node_execution_ready():
        raise HTTPException(status_code=503, detail="This HTTP step is not available for replay right now.")
    if node.get("type") in PROVIDER_OPERATIONS or node.get("type") in AI_NODE_TYPES or node.get("type") in HTTP_NODE_TYPES:
        try:
            if node["type"] in AI_NODE_TYPES:
                validate_ai_model_config(node.get("config", {}))
            elif node["type"] in HTTP_NODE_TYPES:
                validate_http_request_config(node.get("config", {}), get_settings().http_request_allowed_hosts)
            else:
                validate_provider_config(node["type"], node.get("config", {}))
        except ValueError as error:
            raise HTTPException(status_code=409, detail="This step is not available for replay right now.") from error
    try:
        replay_input = step.get("input")
        if len(json.dumps(replay_input, separators=(",", ":")).encode("utf-8")) > MAX_INPUT_BYTES:
            raise HTTPException(status_code=413, detail="The failed step input is too large to replay.")
        replay_node_id = UUID(node["node_key"])
    except (TypeError, ValueError, KeyError) as error:
        raise HTTPException(status_code=409, detail="The failed step data is not available to replay.") from error

    created = await supabase_request(
        "rest/v1/rpc/create_workflow_replay",
        context.access_token,
        method="POST",
        payload={"p_execution_id": str(execution_id)},
    )
    replay = created[0] if isinstance(created, list) else created
    replay_id = UUID(replay["id"])
    try:
        await run_in_threadpool(enqueue_execution, queue, replay_id, replay_node_id, replay_input)
    except Exception as error:
        try:
            await supabase_request(
                "rest/v1/rpc/mark_execution_enqueue_failed",
                context.access_token,
                method="POST",
                payload={"p_execution_id": str(replay_id)},
            )
        except HTTPException:
            pass
        raise HTTPException(status_code=503, detail="The step replay could not be added to the queue.") from error
    return {
        "id": str(replay_id),
        "status": "queued",
        "replayed_execution_id": str(execution_id),
        "replayed_step_id": str(step_id),
    }