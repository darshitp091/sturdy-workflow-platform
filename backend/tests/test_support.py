import asyncio
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException

import app.email_delivery as email_delivery
import app.support as support
from app.auth import AuthContext

USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")
WORKSPACE_ID = UUID("6f36b05c-13e1-4ad9-98a6-c56da00da233")
ORGANIZATION_ID = UUID("2a3ce957-9e90-4438-a933-a52f6597e747")
TICKET_ID = UUID("5a3b571a-c066-4205-8aca-7b6dcf8a5d71")


def member_context() -> AuthContext:
    return AuthContext(access_token="member-token", user={"id": str(USER_ID), "email": "member@example.com"})


def test_ai_redaction_masks_email_phone_credentials_and_urls() -> None:
    source = "Contact alice@example.com at +1 (415) 555-2671. api_key=sk-private-token https://service.test/path?token=secret"

    redacted = support.redact_for_ai(source)

    assert "alice@example.com" not in redacted
    assert "415" not in redacted
    assert "sk-private-token" not in redacted
    assert "https://service.test" not in redacted
    assert "[REDACTED EMAIL]" in redacted
    assert "[REDACTED CREDENTIAL]" in redacted
    assert "[REDACTED URL]" in redacted


def test_support_attachment_upload_is_tenant_scoped_and_stores_private_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    storage_calls: list[dict[str, object]] = []
    metadata_calls: list[dict[str, object]] = []

    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID):
        assert workspace_id == WORKSPACE_ID
        assert ticket_id == TICKET_ID
        return ({"organization_id": str(ORGANIZATION_ID)}, {"id": str(TICKET_ID)}, "member")

    async def fake_storage_request(**kwargs: object) -> bytes:
        storage_calls.append(kwargs)
        return b""

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[object]:
        assert path == "rest/v1/support_ticket_attachments"
        return []

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        metadata_calls.append(kwargs)
        payload = kwargs["payload"]
        assert isinstance(payload, dict)
        return [{"id": str(uuid4()), "file_name": payload["file_name"], "content_type": payload["content_type"], "file_size": payload["file_size"]}]

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "_support_storage_request", fake_storage_request)
    monkeypatch.setattr(support, "admin_supabase_request", fake_admin_request)

    result = asyncio.run(support.upload_support_attachment(
        member_context(),
        workspace_id=WORKSPACE_ID,
        ticket_id=TICKET_ID,
        file_name="../runbook.pdf",
        content_type="application/pdf",
        content=b"%PDF-test",
    ))

    stored = metadata_calls[0]["payload"]
    assert result["file_name"] == "runbook.pdf"
    assert stored["organization_id"] == str(ORGANIZATION_ID)
    assert stored["workspace_id"] == str(WORKSPACE_ID)
    assert stored["ticket_id"] == str(TICKET_ID)
    assert stored["file_size"] == len(b"%PDF-test")
    assert storage_calls[0]["object_path"].startswith(f"{ORGANIZATION_ID}/{WORKSPACE_ID}/{TICKET_ID}/")


def test_support_attachment_upload_rejects_unsupported_mime_and_viewer_role(monkeypatch: pytest.MonkeyPatch) -> None:
    async def member_context_for_ticket(context: AuthContext, workspace_id: UUID, ticket_id: UUID):
        return ({"organization_id": str(ORGANIZATION_ID)}, {"id": str(TICKET_ID)}, "member")

    async def viewer_context_for_ticket(context: AuthContext, workspace_id: UUID, ticket_id: UUID):
        return ({"organization_id": str(ORGANIZATION_ID)}, {"id": str(TICKET_ID)}, "viewer")

    monkeypatch.setattr(support, "_ticket_context", member_context_for_ticket)
    with pytest.raises(HTTPException) as unsupported:
        asyncio.run(support.upload_support_attachment(
            member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID,
            file_name="script.html", content_type="text/html", content=b"<script>",
        ))
    assert unsupported.value.status_code == 422

    monkeypatch.setattr(support, "_ticket_context", viewer_context_for_ticket)
    with pytest.raises(HTTPException) as forbidden:
        asyncio.run(support.upload_support_attachment(
            member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID,
            file_name="notes.txt", content_type="text/plain", content=b"note",
        ))
    assert forbidden.value.status_code == 403


def test_ticket_creation_uses_server_resolved_organization_and_idempotency_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []
    submission_id = uuid4()

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        calls.append((path, kwargs))
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Support workspace"}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        if path == "rest/v1/organization_notification_preferences":
            return []
        if path == "rest/v1/rpc/create_support_ticket":
            return {"ticket": {"id": str(TICKET_ID), "subject": "Workflow run failed"}, "message": {"body": "Please help"}, "duplicate": False}
        raise AssertionError(f"Unexpected request: {path}")

    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    result = asyncio.run(support.create_support_ticket(
        member_context(),
        workspace_id=WORKSPACE_ID,
        submission_id=submission_id,
        subject="  Workflow run failed  ",
        category="bug",
        message="  Please help  ",
    ))

    assert result["ticket"]["id"] == str(TICKET_ID)
    rpc_calls = [kwargs for path, kwargs in calls if path == "rest/v1/rpc/create_support_ticket"]
    assert len(rpc_calls) == 1
    rpc_payload = rpc_calls[0]["payload"]
    assert rpc_payload["p_workspace_id"] == str(WORKSPACE_ID)
    assert rpc_payload["p_submission_id"] == str(submission_id)
    assert rpc_payload["p_subject"] == "Workflow run failed"
    assert rpc_payload["p_body"] == "Please help"
    assert "organization_id" not in rpc_payload


def test_ticket_creation_sends_customer_confirmation_and_support_inbox_notification(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, object]] = []
    message_id = str(uuid4())

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Support workspace"}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        if path == "rest/v1/organization_notification_preferences":
            return []
        if path == "rest/v1/rpc/create_support_ticket":
            return {
                "ticket": {"id": str(TICKET_ID), "subject": "Workflow run failed"},
                "message": {"id": message_id, "body": "Please help"},
                "duplicate": False,
            }
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_send_resend_email(**kwargs: object) -> str:
        sent.append(kwargs)
        return f"email_{len(sent)}"

    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        public_app_url="https://www.usesturdy.online",
        support_reply_to="support@usesturdy.online",
        support_inbox_email="support@usesturdy.online",
    ))
    monkeypatch.setattr(support, "send_resend_email", fake_send_resend_email)

    result = asyncio.run(support.create_support_ticket(
        member_context(),
        workspace_id=WORKSPACE_ID,
        submission_id=uuid4(),
        subject="Workflow run failed",
        category="bug",
        message="Please help",
    ))

    assert result["email_notifications"] == {"customer": "sent", "support_inbox": "sent"}
    assert [email["to"] for email in sent] == ["member@example.com", "support@usesturdy.online"]
    assert sent[0]["idempotency_key"] == f"support-ticket:{TICKET_ID}:customer:{message_id}"
    assert sent[1]["idempotency_key"] == f"support-ticket:{TICKET_ID}:inbox:{message_id}"
    assert sent[0]["reply_to"] == "support@usesturdy.online"
    assert sent[1]["reply_to"] == "member@example.com"


def test_ticket_is_saved_and_reports_notification_failures_when_resend_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    message_id = str(uuid4())
    saved_ticket = {"id": str(TICKET_ID), "subject": "Workflow run failed"}

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Support workspace"}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        if path == "rest/v1/organization_notification_preferences":
            return []
        if path == "rest/v1/rpc/create_support_ticket":
            return {
                "ticket": saved_ticket,
                "message": {"id": message_id, "body": "Please help"},
                "duplicate": False,
            }
        raise AssertionError(f"Unexpected request: {path}")

    async def fail_resend_email(**kwargs: object) -> str:
        raise email_delivery.EmailDeliveryError("provider unavailable")

    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        public_app_url="https://www.usesturdy.online",
        support_reply_to="support@usesturdy.online",
        support_inbox_email="support@usesturdy.online",
    ))
    monkeypatch.setattr(support, "send_resend_email", fail_resend_email)

    result = asyncio.run(support.create_support_ticket(
        member_context(),
        workspace_id=WORKSPACE_ID,
        submission_id=uuid4(),
        subject="Workflow run failed",
        category="bug",
        message="Please help",
    ))

    assert result["ticket"] == saved_ticket
    assert result["duplicate"] is False
    assert result["email_notifications"] == {"customer": "failed", "support_inbox": "failed"}


def test_duplicate_ticket_submission_returns_existing_ticket_without_recreating_content(monkeypatch: pytest.MonkeyPatch) -> None:
    submission_id = uuid4()
    calls: list[dict[str, object]] = []
    sent: list[dict[str, object]] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Support workspace"}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        if path == "rest/v1/organization_notification_preferences":
            return []
        if path == "rest/v1/rpc/create_support_ticket":
            calls.append(kwargs["payload"])
            return {
                "ticket": {"id": str(TICKET_ID), "subject": "Original request"},
                "message": {"id": "original-message-id", "body": "Original message"},
                "duplicate": True,
            }
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_send_resend_email(**kwargs: object) -> str:
        sent.append(kwargs)
        return "email_original"

    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        public_app_url="https://www.usesturdy.online",
        support_reply_to="",
        support_inbox_email="",
    ))
    monkeypatch.setattr(support, "send_resend_email", fake_send_resend_email)
    result = asyncio.run(support.create_support_ticket(
        member_context(), workspace_id=WORKSPACE_ID, submission_id=submission_id,
        subject="Changed retry content", category="general", message="Changed retry message",
    ))

    assert result["duplicate"] is True
    assert result["ticket"]["subject"] == "Original request"
    assert calls[0]["p_submission_id"] == str(submission_id)
    assert len(sent) == 1
    assert sent[0]["idempotency_key"] == f"support-ticket:{TICKET_ID}:customer:original-message-id"
    assert "Original message" in sent[0]["text"]
    assert "Changed retry message" not in sent[0]["text"]


def test_ticket_creation_denies_viewers_and_cross_tenant_workspaces(monkeypatch: pytest.MonkeyPatch) -> None:
    rpc_calls: list[str] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Support workspace"}]
        if path == "rest/v1/organization_members":
            return [{"role": "viewer"}]
        if path == "rest/v1/rpc/create_support_ticket":
            rpc_calls.append(path)
        raise AssertionError(f"Unexpected request: {path}")

    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    with pytest.raises(HTTPException) as viewer_error:
        asyncio.run(support.create_support_ticket(
            member_context(), workspace_id=WORKSPACE_ID, submission_id=uuid4(), subject="Help", category="general", message="Need help"
        ))
    assert viewer_error.value.status_code == 403
    assert rpc_calls == []

    async def not_visible_workspace(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        return []

    monkeypatch.setattr(support, "supabase_request", not_visible_workspace)
    with pytest.raises(HTTPException) as tenant_error:
        asyncio.run(support.list_support_tickets(member_context(), WORKSPACE_ID))
    assert tenant_error.value.status_code == 404


def test_ticket_lookup_is_filtered_by_workspace_and_organization(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, str] | None]] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        params = kwargs.get("params")
        calls.append((path, params if isinstance(params, dict) else None))
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Workspace"}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        return []

    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    with pytest.raises(HTTPException) as error:
        asyncio.run(support.get_support_ticket(member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID))

    assert error.value.status_code == 404
    ticket_query = next(params for path, params in calls if path == "rest/v1/support_tickets")
    assert ticket_query["organization_id"] == f"eq.{ORGANIZATION_ID}"
    assert ticket_query["workspace_id"] == f"eq.{WORKSPACE_ID}"


def test_staff_reply_remains_pending_when_resend_is_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID) -> tuple[dict[str, object], dict[str, object], str]:
        return {"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}, {"id": str(TICKET_ID)}, "admin"

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, object]:
        calls.append((path, kwargs))
        if path == "rest/v1/rpc/add_support_ticket_message":
            return {"id": str(uuid4()), "body": "We are investigating", "author_type": "staff", "delivery_status": "pending"}
        raise AssertionError(f"Unexpected request: {path}")

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "email_delivery_configured", lambda: False)
    result = asyncio.run(support.add_support_message(
        member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID, body="We are investigating"
    ))

    assert result["message"]["delivery_status"] == "pending"
    assert result["email_notification_sent"] is False
    assert calls[-1][1]["payload"]["p_is_internal"] is False


def test_staff_reply_uses_resend_and_marks_message_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    message_id = str(uuid4())
    calls: list[tuple[str, dict[str, object]]] = []
    sent: list[dict[str, object]] = []

    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID) -> tuple[dict[str, object], dict[str, object], str]:
        return (
            {"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Support workspace"},
            {"id": str(TICKET_ID), "created_by": str(USER_ID), "subject": "Workflow run failed"},
            "admin",
        )

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, object]:
        calls.append((path, kwargs))
        if path == "rest/v1/rpc/add_support_ticket_message":
            return {"id": message_id, "body": "We are investigating", "author_type": "staff", "delivery_status": "pending"}
        if path == "rest/v1/rpc/mark_support_ticket_message_delivery":
            return {"id": message_id, "delivery_status": kwargs["payload"]["p_delivery_status"]}
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_admin_supabase_request(path: str, **kwargs: object) -> object:
        if path == f"auth/v1/admin/users/{USER_ID}":
            return {"email": "member@example.com"}
        if path == "rest/v1/organization_notification_preferences":
            return [{"support_update_emails": True}]
        raise AssertionError(f"Unexpected admin request: {path}")

    async def fake_send_resend_email(**kwargs: object) -> str:
        sent.append(kwargs)
        return "email_test_123"

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "admin_supabase_request", fake_admin_supabase_request)
    monkeypatch.setattr(support, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        public_app_url="https://www.usesturdy.online",
        support_reply_to="support@usesturdy.online",
        support_inbox_email="support@usesturdy.online",
    ))
    monkeypatch.setattr(support, "send_resend_email", fake_send_resend_email)

    result = asyncio.run(support.add_support_message(
        member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID, body="We are investigating"
    ))

    assert result["email_notification_sent"] is True
    assert result["message"]["delivery_status"] == "sent"
    assert sent[0]["to"] == "member@example.com"
    assert sent[0]["idempotency_key"] == f"support-message:{message_id}"
    assert sent[0]["reply_to"] == "support@usesturdy.online"
    assert calls[-1][0] == "rest/v1/rpc/mark_support_ticket_message_delivery"
    assert calls[-1][1]["payload"]["p_delivery_status"] == "sent"


def test_failed_staff_reply_email_keeps_message_and_marks_delivery_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    message_id = str(uuid4())
    delivery_updates: list[str] = []

    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID) -> tuple[dict[str, object], dict[str, object], str]:
        return (
            {"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Support workspace"},
            {"id": str(TICKET_ID), "created_by": str(USER_ID), "subject": "Workflow run failed"},
            "admin",
        )

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, object]:
        if path == "rest/v1/rpc/add_support_ticket_message":
            return {"id": message_id, "body": "We are investigating", "author_type": "staff", "delivery_status": "pending"}
        if path == "rest/v1/rpc/mark_support_ticket_message_delivery":
            delivery_updates.append(kwargs["payload"]["p_delivery_status"])
            return {"id": message_id, "delivery_status": kwargs["payload"]["p_delivery_status"]}
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_admin_supabase_request(path: str, **kwargs: object) -> object:
        if path == f"auth/v1/admin/users/{USER_ID}":
            return {"email": "member@example.com"}
        if path == "rest/v1/organization_notification_preferences":
            return [{"support_update_emails": True}]
        raise AssertionError(f"Unexpected admin request: {path}")

    async def fake_send_resend_email(**kwargs: object) -> str:
        raise email_delivery.EmailDeliveryError("provider failure")

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "admin_supabase_request", fake_admin_supabase_request)
    monkeypatch.setattr(support, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        public_app_url="https://www.usesturdy.online",
        support_reply_to="support@usesturdy.online",
        support_inbox_email="support@usesturdy.online",
    ))
    monkeypatch.setattr(support, "send_resend_email", fake_send_resend_email)

    result = asyncio.run(support.add_support_message(
        member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID, body="We are investigating"
    ))

    assert result["email_notification_sent"] is False
    assert result["message"]["delivery_status"] == "failed"
    assert delivery_updates == ["failed"]


def test_staff_reply_respects_customer_support_email_preference(monkeypatch: pytest.MonkeyPatch) -> None:
    message_id = str(uuid4())
    admin_calls: list[tuple[str, dict[str, object]]] = []
    sent: list[dict[str, object]] = []

    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID):
        return ({"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}, {"id": str(TICKET_ID), "created_by": str(USER_ID)}, "admin")

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, object]:
        if path == "rest/v1/rpc/add_support_ticket_message":
            return {"id": message_id, "body": "We are investigating", "author_type": "staff", "delivery_status": "pending"}
        raise AssertionError(f"Unexpected user request: {path}")

    async def fake_admin_supabase_request(path: str, **kwargs: object) -> object:
        admin_calls.append((path, kwargs))
        if path == f"auth/v1/admin/users/{USER_ID}":
            return {"email": "member@example.com"}
        if path == "rest/v1/organization_notification_preferences":
            return [{"support_update_emails": False}]
        if path == "rest/v1/support_ticket_messages":
            return None
        raise AssertionError(f"Unexpected admin request: {path}")

    async def fake_send_resend_email(**kwargs: object) -> str:
        sent.append(kwargs)
        return "unexpected-email"

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(support, "admin_supabase_request", fake_admin_supabase_request)
    monkeypatch.setattr(support, "email_delivery_configured", lambda: True)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        public_app_url="https://www.usesturdy.online",
        support_reply_to="support@usesturdy.online",
        support_inbox_email="support@usesturdy.online",
    ))
    monkeypatch.setattr(support, "send_resend_email", fake_send_resend_email)

    result = asyncio.run(support.add_support_message(
        member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID, body="We are investigating"
    ))

    assert not sent
    assert result["email_notification_sent"] is False
    assert result["message"]["delivery_status"] == "not_applicable"
    update = next(kwargs for path, kwargs in admin_calls if path == "rest/v1/support_ticket_messages")
    assert update["payload"] == {"delivery_status": "not_applicable"}


def test_ai_draft_disabled_without_configuration_and_never_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID) -> tuple[dict[str, object], dict[str, object], str]:
        return {"id": str(WORKSPACE_ID)}, {"id": str(TICKET_ID)}, "admin"

    async def fake_ticket_detail(context: AuthContext, *, workspace_id: UUID, ticket_id: UUID) -> dict[str, object]:
        return {"messages": [{"author_type": "member", "body": "Cannot find a workflow."}]}

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "get_support_ticket", fake_ticket_detail)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        support_ai_enabled=False,
        support_ai_api_key="",
        support_ai_api_url="https://api.openai.com/v1",
        support_ai_model="",
    ))

    with pytest.raises(HTTPException) as error:
        asyncio.run(support.generate_support_ai_draft(member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID))

    assert error.value.status_code == 503
    assert "disabled" in error.value.detail


def test_ai_draft_sends_redacted_context_and_stores_pending_review_only(monkeypatch: pytest.MonkeyPatch) -> None:
    content = json.dumps({"summary": "A workspace member needs help.", "reply_draft": "We are reviewing the issue."})
    observed: dict[str, object] = {}
    saved_draft = {"summary": "A workspace member needs help.", "reply_draft": "We are reviewing the issue.", "status": "pending_review"}

    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID) -> tuple[dict[str, object], dict[str, object], str]:
        return {"id": str(WORKSPACE_ID)}, {"id": str(TICKET_ID)}, "owner"

    async def fake_ticket_detail(context: AuthContext, *, workspace_id: UUID, ticket_id: UUID) -> dict[str, object]:
        return {"messages": [{
            "author_type": "member",
            "body": "Email alice@example.com. api_key=sk-test-secret call +1 415 555 2671 at https://private.test/path",
        }]}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"choices": [{"message": {"content": content}}]}

    class FakeClient:
        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, *, headers: dict[str, str], json: dict[str, object]) -> FakeResponse:
            observed.update({"url": url, "headers": headers, "payload": json})
            return FakeResponse()

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, object]:
        observed["database_path"] = path
        observed["database_payload"] = kwargs.get("payload")
        return saved_draft

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "get_support_ticket", fake_ticket_detail)
    monkeypatch.setattr(support, "get_settings", lambda: SimpleNamespace(
        support_ai_enabled=True,
        support_ai_api_key="server-only-ai-key",
        support_ai_api_url="https://ai.provider.test/v1",
        support_ai_model="test-model",
    ))
    monkeypatch.setattr(support.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)

    result = asyncio.run(support.generate_support_ai_draft(member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID))
    prompt = str(observed["payload"])

    assert result == {"draft": saved_draft, "sent": False}
    assert "alice@example.com" not in prompt
    assert "sk-test-secret" not in prompt
    assert "private.test" not in prompt
    assert "[REDACTED EMAIL]" in prompt
    assert "[REDACTED CREDENTIAL]" in prompt
    assert observed["database_path"] == "rest/v1/rpc/upsert_support_ticket_ai_draft"
    assert observed["database_payload"]["p_summary"] == saved_draft["summary"]
    assert observed["url"] == "https://ai.provider.test/v1/chat/completions"


def test_ai_draft_review_records_human_approval_without_sending(monkeypatch: pytest.MonkeyPatch) -> None:
    approved_draft = {"ticket_id": str(TICKET_ID), "status": "approved", "reply_draft": "Reviewed reply"}

    async def fake_ticket_context(context: AuthContext, workspace_id: UUID, ticket_id: UUID) -> tuple[dict[str, object], dict[str, object], str]:
        return {"id": str(WORKSPACE_ID)}, {"id": str(TICKET_ID)}, "admin"

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, object]:
        assert path == "rest/v1/rpc/review_support_ticket_ai_draft"
        assert kwargs["payload"]["p_status"] == "approved"
        return approved_draft

    monkeypatch.setattr(support, "_ticket_context", fake_ticket_context)
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)
    result = asyncio.run(support.review_support_ai_draft(
        member_context(), workspace_id=WORKSPACE_ID, ticket_id=TICKET_ID, status="approved"
    ))

    assert result == approved_draft
    assert "sent" not in result


def test_support_ticket_catalog_route_requires_authentication() -> None:
    async def request_support() -> httpx.Response:
        from app.main import app

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/support/tickets", params={"workspace_id": str(WORKSPACE_ID)})

    response = asyncio.run(request_support())

    assert response.status_code == 401