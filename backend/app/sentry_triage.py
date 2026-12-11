import hashlib
import hmac
import json
import re
from typing import Any

from fastapi import HTTPException

from app.config import get_settings
from app.execution_queue import enqueue_sentry_triage, get_sentry_triage_queue
from app.service_store import admin_supabase_request
from app.telemetry import scrub_sentry_event

SENTRY_EVENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,200}$")
SENTRY_PROJECT_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,80}$")
SENTRY_RESOURCE_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
ALLOWED_REMEDIATION_PATH_PATTERN = re.compile(r"^backend/(?:app|worker)/[A-Za-z0-9._/-]+\.py$")
MAX_SENTRY_WEBHOOK_BYTES = 256 * 1024
SENTRY_WEBHOOK_RESOURCE_MAX_LENGTH = 40


def verify_sentry_webhook_signature(raw_body: bytes, signature: str, secret: str) -> None:
    if not secret or not signature:
        raise HTTPException(status_code=401, detail="Sentry webhook signature is missing.")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Sentry webhook signature is invalid.")


def _nested_id(value: Any) -> str | None:
    if isinstance(value, dict):
        identifier = value.get("id")
        return str(identifier) if isinstance(identifier, (str, int)) else None
    return str(value) if isinstance(value, (str, int)) else None


def _safe_python_source_path(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    path = value.replace("\\", "/")
    if "/app/app/" in path:
        path = "backend/app/" + path.rsplit("/app/app/", 1)[1]
    elif "/app/worker/" in path:
        path = "backend/worker/" + path.rsplit("/app/worker/", 1)[1]
    elif "/backend/app/" in path:
        path = "backend/app/" + path.rsplit("/backend/app/", 1)[1]
    elif "/backend/worker/" in path:
        path = "backend/worker/" + path.rsplit("/backend/worker/", 1)[1]
    if ".." in path.split("/") or not ALLOWED_REMEDIATION_PATH_PATTERN.fullmatch(path):
        return None
    return path


def _extract_sentry_event(payload: dict[str, Any], resource: str) -> dict[str, Any]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    issue = data.get("issue") if isinstance(data.get("issue"), dict) else {}
    event = data.get("event") if isinstance(data.get("event"), dict) else {}
    project_id = (
        _nested_id(event.get("project_id"))
        or _nested_id(issue.get("project"))
        or _nested_id(data.get("project"))
        or _nested_id(payload.get("project_id"))
    )
    event_id = (
        _nested_id(event.get("event_id"))
        or _nested_id(event.get("id"))
        or _nested_id(data.get("event_id"))
        or _nested_id(payload.get("event_id"))
        or _nested_id(issue.get("last_event_id"))
    )
    issue_id = _nested_id(issue.get("id")) or _nested_id(data.get("issue_id"))
    action = payload.get("action") or data.get("action") or "unknown"
    project_id = str(project_id or "")
    event_id = str(event_id or "")
    action = str(action)
    if not SENTRY_PROJECT_ID_PATTERN.fullmatch(project_id) or not SENTRY_EVENT_ID_PATTERN.fullmatch(event_id):
        raise HTTPException(status_code=400, detail="Sentry event identifiers are invalid.")
    if len(action) > 40 or not SENTRY_RESOURCE_PATTERN.fullmatch(resource):
        raise HTTPException(status_code=400, detail="Sentry event type is invalid.")

    exceptions = event.get("exception")
    values = exceptions.get("values") if isinstance(exceptions, dict) else None
    first_exception = values[0] if isinstance(values, list) and values and isinstance(values[0], dict) else {}
    title = issue.get("title") or event.get("title") or event.get("message") or "Sentry error event"
    event_message = first_exception.get("value") or event.get("message") or title
    error_type = first_exception.get("type") or "Error"
    culprit = event.get("culprit") or issue.get("culprit") or ""
    frames = first_exception.get("stacktrace", {}).get("frames", []) if isinstance(first_exception.get("stacktrace"), dict) else []
    source_path = None
    source_line = None
    if isinstance(frames, list):
        for frame in reversed(frames):
            if not isinstance(frame, dict) or frame.get("in_app") is False:
                continue
            source_path = _safe_python_source_path(frame.get("abs_path") or frame.get("filename"))
            line = frame.get("lineno")
            source_line = line if isinstance(line, int) and line > 0 else None
            if source_path:
                break
    safe_event = scrub_sentry_event({
        "message": str(title),
        "extra": {
            "error_type": str(error_type),
            "error_message": str(event_message),
            "culprit": str(culprit),
        },
    })
    safe_extra = safe_event.get("extra") if isinstance(safe_event.get("extra"), dict) else {}
    return {
        "project_id": project_id,
        "event_id": event_id,
        "issue_id": issue_id[:200] if issue_id else None,
        "action": f"{resource}:{action}"[:80],
        "environment": str(event.get("environment"))[:80] if event.get("environment") else None,
        "event_title": safe_event.get("message"),
        "error_type": safe_extra.get("error_type"),
        "error_message": safe_extra.get("error_message"),
        "culprit": safe_extra.get("culprit"),
        "source_path": source_path,
        "source_line": source_line,
    }


async def receive_sentry_webhook(raw_body: bytes, signature: str, resource: str) -> dict[str, Any]:
    settings = get_settings()
    if not settings.sentry_webhook_enabled or not settings.sentry_webhook_secret or not settings.sentry_allowed_project_ids:
        raise HTTPException(status_code=503, detail="Sentry webhook intake is disabled until configured.")
    if not raw_body or len(raw_body) > MAX_SENTRY_WEBHOOK_BYTES:
        raise HTTPException(status_code=413, detail="Sentry webhook payload is empty or too large.")
    verify_sentry_webhook_signature(raw_body, signature, settings.sentry_webhook_secret)
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=400, detail="Sentry webhook body is invalid JSON.") from error
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Sentry webhook body is invalid.")
    safe_event = _extract_sentry_event(payload, resource)
    if safe_event["project_id"] not in settings.sentry_allowed_project_ids:
        raise HTTPException(status_code=403, detail="Sentry project is not allowlisted.")

    inserted = await admin_supabase_request(
        "rest/v1/sentry_triage_events",
        method="POST",
        params={"on_conflict": "project_id,event_id"},
        payload=safe_event,
        prefer="resolution=ignore-duplicates,return=representation",
    )
    if inserted:
        event_row = inserted[0] if isinstance(inserted, list) else inserted
    else:
        existing = await admin_supabase_request(
            "rest/v1/sentry_triage_events",
            params={
                "select": "id,status",
                "project_id": f"eq.{safe_event['project_id']}",
                "event_id": f"eq.{safe_event['event_id']}",
                "limit": "1",
            },
        )
        if not existing:
            raise HTTPException(status_code=503, detail="Sentry event could not be recorded.")
        event_row = existing[0]
        if event_row.get("status") != "pending":
            return {"received": True, "duplicate": True}

    try:
        queue = get_sentry_triage_queue()
        enqueue_sentry_triage(queue, safe_event["project_id"], safe_event["event_id"])
    except HTTPException:
        raise
    await admin_supabase_request(
        "rest/v1/sentry_triage_events",
        method="PATCH",
        params={"id": f"eq.{event_row['id']}"},
        payload={"status": "queued", "failure_code": None},
        prefer="return=minimal",
    )
    return {"received": True, "queued": True, "duplicate": False}