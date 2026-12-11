import asyncio
import hashlib
import hmac
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import app.sentry_triage as triage
import app.remediation_worker as remediation_worker
from app.telemetry import scrub_sentry_event

WEBHOOK_SECRET = "sentry-test-secret-which-is-not-used-for-live-events"
PROJECT_ID = "42"
EVENT_ID = "a" * 32


def sentry_payload() -> dict[str, object]:
    return {
        "action": "created",
        "installation": {"uuid": "install-test"},
        "data": {
            "issue": {"id": "issue-123", "project": {"id": PROJECT_ID}, "title": "Failure for alice@example.com"},
            "event": {
                "event_id": EVENT_ID,
                "project_id": PROJECT_ID,
                "environment": "production",
                "message": "api_key=sk-secret-value request failed https://example.test/route?token=private",
                "culprit": "backend/app/router.py:55",
                "exception": {"values": [{
                    "type": "ValueError",
                    "value": "Bearer hidden-token for alice@example.com",
                    "stacktrace": {"frames": [{"filename": "backend/app/router.py", "lineno": 55, "in_app": True}]},
                }]},
            },
        },
    }


def sentry_signature(raw_body: bytes) -> str:
    return hmac.new(WEBHOOK_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()


def test_sentry_event_extracts_only_scrubbed_error_metadata() -> None:
    event = triage._extract_sentry_event(sentry_payload(), "issue")

    assert event["project_id"] == PROJECT_ID
    assert event["event_id"] == EVENT_ID
    assert event["issue_id"] == "issue-123"
    assert event["source_path"] == "backend/app/router.py"
    assert event["source_line"] == 55
    assert "alice@example.com" not in str(event)
    assert "sk-secret-value" not in str(event)
    assert "hidden-token" not in str(event)
    assert "?token=" not in str(event)


def test_sentry_webhook_verifies_and_queues_sanitized_allowlisted_event(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(triage, "get_settings", lambda: SimpleNamespace(
        sentry_webhook_enabled=True,
        sentry_webhook_secret=WEBHOOK_SECRET,
        sentry_allowed_project_ids=[PROJECT_ID],
    ))
    database_calls: list[tuple[str, dict[str, object]]] = []
    queue_calls: list[tuple[str, str]] = []

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        database_calls.append((path, kwargs))
        if kwargs.get("method") == "POST":
            return [{"id": "triage-row-1", "status": "pending"}]
        return None

    def fake_get_queue() -> object:
        return object()

    def fake_enqueue(queue: object, project_id: str, event_id: str) -> None:
        queue_calls.append((project_id, event_id))

    monkeypatch.setattr(triage, "admin_supabase_request", fake_admin_request)
    monkeypatch.setattr(triage, "get_sentry_triage_queue", fake_get_queue)
    monkeypatch.setattr(triage, "enqueue_sentry_triage", fake_enqueue)
    raw_body = json.dumps(sentry_payload(), separators=(",", ":")).encode()

    result = asyncio.run(triage.receive_sentry_webhook(raw_body, sentry_signature(raw_body), "issue"))

    assert result == {"received": True, "queued": True, "duplicate": False}
    assert queue_calls == [(PROJECT_ID, EVENT_ID)]
    insert_payload = database_calls[0][1]["payload"]
    assert insert_payload["event_title"] == "Failure for [REDACTED EMAIL]"
    assert "sk-secret-value" not in str(insert_payload)
    assert "alice@example.com" not in str(insert_payload)
    assert "token=private" not in str(insert_payload)
    assert database_calls[-1][1]["payload"]["status"] == "queued"


def test_sentry_webhook_rejects_invalid_signatures_and_non_allowlisted_projects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(triage, "get_settings", lambda: SimpleNamespace(
        sentry_webhook_enabled=True,
        sentry_webhook_secret=WEBHOOK_SECRET,
        sentry_allowed_project_ids=["another-project"],
    ))
    database_calls: list[str] = []

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        database_calls.append(path)
        return []

    monkeypatch.setattr(triage, "admin_supabase_request", fake_admin_request)
    raw_body = json.dumps(sentry_payload()).encode()

    with pytest.raises(HTTPException) as bad_signature:
        asyncio.run(triage.receive_sentry_webhook(raw_body, "not-a-signature", "issue"))
    assert bad_signature.value.status_code == 401

    with pytest.raises(HTTPException) as disallowed_project:
        asyncio.run(triage.receive_sentry_webhook(raw_body, sentry_signature(raw_body), "issue"))
    assert disallowed_project.value.status_code == 403
    assert database_calls == []


def test_sentry_webhook_duplicate_delivery_does_not_enqueue_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(triage, "get_settings", lambda: SimpleNamespace(
        sentry_webhook_enabled=True,
        sentry_webhook_secret=WEBHOOK_SECRET,
        sentry_allowed_project_ids=[PROJECT_ID],
    ))
    enqueued: list[str] = []

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        if kwargs.get("method") == "POST":
            return []
        return [{"id": "triage-row-1", "status": "queued"}]

    monkeypatch.setattr(triage, "admin_supabase_request", fake_admin_request)
    monkeypatch.setattr(triage, "get_sentry_triage_queue", lambda: object())
    monkeypatch.setattr(triage, "enqueue_sentry_triage", lambda *args: enqueued.append("queued"))
    raw_body = json.dumps(sentry_payload()).encode()

    result = asyncio.run(triage.receive_sentry_webhook(raw_body, sentry_signature(raw_body), "issue"))

    assert result == {"received": True, "duplicate": True}
    assert enqueued == []


def test_sentry_worker_marks_triage_disabled_without_calling_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[tuple[str, dict[str, object]]] = []

    class FakeStore:
        def request(self, method: str, path: str, **kwargs: object) -> list[dict[str, object]] | None:
            requests.append((path, kwargs))
            if method == "GET":
                return [{
                    "project_id": PROJECT_ID,
                    "event_id": EVENT_ID,
                    "status": "queued",
                    "event_title": "Redacted issue",
                    "error_message": "Redacted failure",
                }]
            return None

    monkeypatch.setattr(remediation_worker, "WorkerStore", FakeStore)
    monkeypatch.setattr(remediation_worker, "get_settings", lambda: SimpleNamespace(ai_remediation_enabled=False))

    remediation_worker.process_sentry_event(PROJECT_ID, EVENT_ID)

    update = requests[-1][1]["payload"]
    assert update["status"] == "triaged"
    assert "disabled" in update["triage_summary"]
    assert update["processed_at"]


def test_sentry_event_scrubber_removes_sensitive_headers_bodies_and_pii() -> None:
    event = {
        "message": "Failure for bob@example.com",
        "user": {"email": "bob@example.com", "username": "bob"},
        "request": {
            "url": "https://example.test/issue?token=secret#fragment",
            "data": {"password": "hidden"},
            "cookies": {"session": "cookie-secret"},
            "query_string": "token=secret",
            "headers": {"X-API-Key": "key-secret", "Authorization": "Bearer access-secret"},
        },
        "extra": {"email": "bob@example.com", "api_token": "secret-token"},
    }

    safe_event = scrub_sentry_event(event)

    assert safe_event["user"] == {}
    assert "data" not in safe_event["request"]
    assert "cookies" not in safe_event["request"]
    assert "query_string" not in safe_event["request"]
    assert safe_event["request"]["url"] == "https://example.test/issue"
    assert safe_event["request"]["headers"]["X-API-Key"] == "[REDACTED]"
    assert safe_event["request"]["headers"]["Authorization"] == "[REDACTED]"
    assert "bob@example.com" not in str(safe_event)
    assert "secret-token" not in str(safe_event)