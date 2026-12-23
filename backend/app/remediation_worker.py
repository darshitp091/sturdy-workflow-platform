import json
from datetime import datetime, timezone
from typing import Any

import httpx

from app.ai_provider import build_ai_request, extract_ai_response_content, is_ai_provider_configured
from app.config import get_settings
from app.execution_worker import WorkerStore
from app.github_remediation import GitHubRemediationError, create_staging_pull_request


def _summarize_event(event: dict[str, Any]) -> str:
    settings = get_settings()
    if not settings.ai_remediation_enabled:
        return "AI triage is disabled. Review this sanitized event in Sentry; no code change was prepared."
    api_format = getattr(settings, "support_ai_api_format", "chat_completions")
    if (
        not getattr(settings, "support_ai_api_key", "")
        or not getattr(settings, "support_ai_model", "")
        or not is_ai_provider_configured(settings.support_ai_api_url, api_format)
    ):
        return "The AI provider is not configured. Review this sanitized event in Sentry; no code change was prepared."

    prompt = {
        "project_id": event.get("project_id"),
        "issue_id": event.get("issue_id"),
        "event_title": event.get("event_title"),
        "error_type": event.get("error_type"),
        "error_message": event.get("error_message"),
        "culprit": event.get("culprit"),
        "environment": event.get("environment"),
    }
    endpoint, payload = build_ai_request(
        api_url=settings.support_ai_api_url,
        api_format=api_format,
        model=settings.support_ai_model,
        messages=[
            {
                "role": "system",
                "content": "Summarize this sanitized application error for an engineer. Identify likely area and safe next diagnostic steps. Do not claim a fix is verified and do not output code. Return JSON with one string field named summary.",
            },
            {"role": "user", "content": json.dumps(prompt, separators=(",", ":"))},
        ],
        response_format={"type": "json_object"},
        max_tokens=350,
        temperature=0.1,
    )
    try:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                endpoint,
                headers={"Authorization": f"Bearer {settings.support_ai_api_key}"},
                json=payload,
            )
    except (httpx.TimeoutException, httpx.RequestError):
        return "AI triage is temporarily unavailable. Review this sanitized event in Sentry; no code change was prepared."
    if response.status_code >= 400:
        return "AI triage is temporarily unavailable. Review this sanitized event in Sentry; no code change was prepared."
    try:
        content = extract_ai_response_content(response.json(), api_format)
        result = json.loads(content)
    except (ValueError, KeyError, IndexError, TypeError):
        return "AI triage returned an invalid response. Review this sanitized event in Sentry; no code change was prepared."
    summary = result.get("summary") if isinstance(result, dict) else None
    if not isinstance(summary, str) or not summary.strip():
        return "AI triage returned an empty summary. Review this sanitized event in Sentry; no code change was prepared."
    return summary.strip()[:4000]


def process_sentry_event(project_id: str, event_id: str) -> None:
    store = WorkerStore()
    rows = store.request(
        "GET",
        "rest/v1/sentry_triage_events",
        params={
            "select": "project_id,event_id,event_title,error_type,error_message,culprit,source_path,source_line,environment,status",
            "project_id": f"eq.{project_id}",
            "event_id": f"eq.{event_id}",
            "limit": "1",
        },
    )
    if not rows or rows[0].get("status") not in {"pending", "queued"}:
        return
    event = rows[0]
    settings = get_settings()
    status = "triaged"
    failure_code: str | None = None
    pull_request_url = None

    if not settings.ai_remediation_enabled:
        summary = _summarize_event(event)
        failure_code = "ai_remediation_disabled"
    elif (
        not settings.support_ai_api_key
        or not settings.support_ai_model
        or not is_ai_provider_configured(
            settings.support_ai_api_url,
            getattr(settings, "support_ai_api_format", "chat_completions"),
        )
    ):
        summary = "AI remediation is enabled but the AI provider is not configured. No code change was prepared."
        failure_code = "ai_provider_not_configured"
    elif not event.get("source_path"):
        summary = _summarize_event(event)
        failure_code = "source_path_not_allowlisted"
    elif not settings.github_app_id or not settings.github_app_installation_id or not settings.github_app_private_key or not settings.github_repository:
        summary = _summarize_event(event)
        failure_code = "github_app_not_configured"
    else:
        try:
            remediation = create_staging_pull_request(event)
            if remediation:
                summary = remediation["summary"]
                pull_request_url = remediation["pull_request_url"] or None
                if pull_request_url:
                    status = "pr_created"
                else:
                    failure_code = "no_safe_patch_prepared"
            else:
                summary = "No safe, allowlisted source file was available for an AI draft. Review this event in Sentry."
                failure_code = "source_path_not_allowlisted"
        except GitHubRemediationError as error:
            store.request(
                "PATCH",
                "rest/v1/sentry_triage_events",
                params={"project_id": f"eq.{project_id}", "event_id": f"eq.{event_id}"},
                payload={
                    "status": "failed",
                    "failure_code": "github_remediation_failed",
                    "triage_summary": "The guarded remediation attempt failed. Review the event and worker logs.",
                    "processed_at": datetime.now(timezone.utc).isoformat(),
                },
                prefer="return=minimal",
            )
            raise RuntimeError("The guarded GitHub remediation attempt failed.") from error

    store.request(
        "PATCH",
        "rest/v1/sentry_triage_events",
        params={"project_id": f"eq.{project_id}", "event_id": f"eq.{event_id}"},
        payload={
            "status": status,
            "triage_summary": summary[:4000],
            "github_pr_url": pull_request_url,
            "processed_at": datetime.now(timezone.utc).isoformat(),
            "failure_code": failure_code,
        },
        prefer="return=minimal",
    )