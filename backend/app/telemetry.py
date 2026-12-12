import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.rq import RqIntegration

from app.config import get_settings

_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_BEARER = re.compile(r"\bBearer\s+[A-Z0-9._~+/-]+=*", re.IGNORECASE)
_URL_QUERY = re.compile(r"(https?://[^\s?#]+)[?#][^\s]+", re.IGNORECASE)
_SECRET = re.compile(
    r"\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|secret|token|authorization)\s*[:=]\s*[^\s,;]+",
    re.IGNORECASE,
)
_SENSITIVE_KEYS = {
    "authorization", "cookie", "setcookie", "password", "secret", "token", "apikey",
    "clientsecret", "email", "phone", "phonenumber", "ssn", "creditcard", "cardnumber",
}
_MAX_DEPTH = 8
_initialized = False


def _redact_text(value: str) -> str:
    redacted = _BEARER.sub("[REDACTED CREDENTIAL]", value)
    redacted = _SECRET.sub("[REDACTED CREDENTIAL]", redacted)
    redacted = _EMAIL.sub("[REDACTED EMAIL]", redacted)
    redacted = _URL_QUERY.sub(r"\1", redacted)
    return redacted[:10000]


def _scrub_value(value: Any, depth: int = 0) -> Any:
    if depth > _MAX_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, Mapping):
        safe: dict[str, Any] = {}
        for key, item in value.items():
            key_string = str(key)
            normalized_key = re.sub(r"[^a-z]", "", key_string.lower())
            if normalized_key in _SENSITIVE_KEYS or any(
                marker in normalized_key for marker in ("authorization", "apikey", "secret", "token", "password", "cookie")
            ):
                safe[key_string] = "[REDACTED]"
            else:
                safe[key_string] = _scrub_value(item, depth + 1)
        return safe
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_scrub_value(item, depth + 1) for item in value[-50:]]
    return value


def _strip_query(value: str) -> str:
    try:
        parsed = urlsplit(value)
        if parsed.scheme and parsed.netloc:
            return _redact_text(urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", "")))
    except ValueError:
        pass
    return _redact_text(value.split("?", 1)[0].split("#", 1)[0])


def scrub_sentry_event(event: dict[str, Any], hint: Any = None) -> dict[str, Any] | None:
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("data", None)
        request.pop("cookies", None)
        request.pop("query_string", None)
        if isinstance(request.get("url"), str):
            request["url"] = _strip_query(request["url"])
        event["request"] = _scrub_value(request)

    if "user" in event:
        event["user"] = {}

    for key in ("extra", "contexts", "tags", "fingerprint", "breadcrumbs"):
        if key in event:
            event[key] = _scrub_value(event[key])
    if isinstance(event.get("message"), str):
        event["message"] = _redact_text(event["message"])
    if isinstance(event.get("logentry"), Mapping):
        event["logentry"] = _scrub_value(event["logentry"])

    exception = event.get("exception")
    if isinstance(exception, Mapping):
        values = exception.get("values")
        if isinstance(values, list):
            for value in values:
                if not isinstance(value, dict):
                    continue
                if isinstance(value.get("value"), str):
                    value["value"] = _redact_text(value["value"])
                stacktrace = value.get("stacktrace")
                frames = stacktrace.get("frames") if isinstance(stacktrace, dict) else None
                if isinstance(frames, list):
                    for frame in frames:
                        if isinstance(frame, dict):
                            frame.pop("vars", None)
                            if isinstance(frame.get("abs_path"), str):
                                frame["abs_path"] = _redact_text(frame["abs_path"])
    return event


def scrub_sentry_breadcrumb(breadcrumb: dict[str, Any], hint: Any = None) -> dict[str, Any] | None:
    return _scrub_value(breadcrumb)


def init_sentry(service: str) -> bool:
    global _initialized
    settings = get_settings()
    if not settings.sentry_dsn:
        return False
    if _initialized:
        return True
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        release=settings.sentry_release or None,
        max_request_body_size="never",
        data_collection={
            "user_info": False,
            "http_bodies": [],
            "graphql": {"document": False, "variables": False},
            "gen_ai": {"inputs": False, "outputs": False},
            "mcp": {"inputs": False, "outputs": False},
            "database_query_data": False,
            "queues": False,
            "stack_frame_variables": False,
            "http_headers": {"request": {"mode": "off"}},
            "cookies": {"mode": "off"},
            "url_query_params": {"mode": "off"},
        },
        traces_sample_rate=0.1,
        before_send=scrub_sentry_event,
        before_breadcrumb=scrub_sentry_breadcrumb,
        integrations=[FastApiIntegration(), RqIntegration()],
    )
    sentry_sdk.set_tag("service", service)
    _initialized = True
    return True


def capture_worker_exception(error: BaseException, *, execution_id: str | None = None, workflow_id: str | None = None) -> None:
    if not _initialized:
        return
    with sentry_sdk.push_scope() as scope:
        scope.set_tag("service", "worker")
        if execution_id:
            scope.set_tag("execution_id", execution_id)
        if workflow_id:
            scope.set_tag("workflow_id", workflow_id)
        sentry_sdk.capture_exception(error)