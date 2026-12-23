import ast
import base64
import json
import re
import time
from typing import Any
from urllib.parse import quote

import httpx
import jwt

from app.ai_provider import build_ai_request, extract_ai_response_content, is_ai_provider_configured
from app.config import get_settings

GITHUB_API_URL = "https://api.github.com"
MAX_SOURCE_BYTES = 40000
MAX_REPLACEMENT_BYTES = 50000
REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
BRANCH_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,120}$")
ALLOWED_SOURCE_PATH = re.compile(r"^backend/(?:app|worker)/[A-Za-z0-9._/-]+\.py$")
POTENTIAL_SECRET = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|pdl_(?:sdbx|live)_apikey_[A-Za-z0-9]+|-----BEGIN (?:RSA )?PRIVATE KEY-----)"
)
POTENTIAL_PII = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|\+?\d[\d .()\-]{7,}\d", re.IGNORECASE)


class GitHubRemediationError(RuntimeError):
    pass


def validate_remediation_source_path(path: str) -> str:
    normalized = path.replace("\\", "/")
    if ".." in normalized.split("/") or not ALLOWED_SOURCE_PATH.fullmatch(normalized):
        raise GitHubRemediationError("Sentry source location is outside the AI remediation allowlist.")
    return normalized


def _github_request(
    method: str,
    path: str,
    token: str,
    *,
    payload: dict[str, Any] | None = None,
) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
            response = client.request(method, f"{GITHUB_API_URL}{path}", headers=headers, json=payload)
    except httpx.RequestError as error:
        raise GitHubRemediationError("GitHub could not be reached for the remediation PR.") from error
    if response.status_code >= 400:
        raise GitHubRemediationError(f"GitHub remediation request failed (HTTP {response.status_code}).")
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError as error:
        raise GitHubRemediationError("GitHub returned an invalid response.") from error


def _installation_token(settings: Any) -> str:
    if not settings.github_app_id or not settings.github_app_installation_id or not settings.github_app_private_key:
        raise GitHubRemediationError("GitHub App credentials are not configured.")
    try:
        app_jwt = jwt.encode(
            {"iat": int(time.time()) - 60, "exp": int(time.time()) + 540, "iss": settings.github_app_id},
            settings.github_app_private_key.replace("\\n", "\n"),
            algorithm="RS256",
        )
    except Exception as error:
        raise GitHubRemediationError("GitHub App private key is invalid.") from error
    response = _github_request(
        "POST",
        f"/app/installations/{quote(settings.github_app_installation_id, safe='')}/access_tokens",
        app_jwt,
        payload={"permissions": {"contents": "write", "pull_requests": "write"}},
    )
    token = response.get("token") if isinstance(response, dict) else None
    if not isinstance(token, str) or not token:
        raise GitHubRemediationError("GitHub App did not return an installation token.")
    return token


def _create_ai_replacement(event: dict[str, Any], source_path: str, original_source: str) -> tuple[str, str] | None:
    settings = get_settings()
    if not settings.ai_remediation_enabled or not settings.support_ai_api_key or not settings.support_ai_model:
        raise GitHubRemediationError("AI remediation credentials are not configured.")
    api_format = getattr(settings, "support_ai_api_format", "chat_completions")
    if not is_ai_provider_configured(settings.support_ai_api_url, api_format):
        raise GitHubRemediationError("The AI provider endpoint or API format is not configured safely.")
    prompt = {
        "sentry_event": {
            "title": event.get("event_title"),
            "error_type": event.get("error_type"),
            "error_message": event.get("error_message"),
            "culprit": event.get("culprit"),
            "source_line": event.get("source_line"),
        },
        "repository_path": source_path,
        "source": original_source,
    }
    endpoint, payload = build_ai_request(
        api_url=settings.support_ai_api_url,
        api_format=api_format,
        model=settings.support_ai_model,
        messages=[
            {
                "role": "system",
                "content": "Review the sanitized Sentry error and the supplied backend Python file. If you can make a minimal, safe fix, return JSON with patchable=true, summary, and replacement containing the complete updated file. Otherwise return patchable=false, summary, and replacement as an empty string. Never add credentials, external network calls, shell execution, or deployments. The change will be a draft pull request and still requires human review.",
            },
            {"role": "user", "content": json.dumps(prompt, separators=(",", ":"))},
        ],
        response_format={"type": "json_object"},
        max_tokens=8000,
        temperature=0.1,
    )
    try:
        with httpx.Client(timeout=60, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                endpoint,
                headers={"Authorization": f"Bearer {settings.support_ai_api_key}"},
                json=payload,
            )
    except (httpx.TimeoutException, httpx.RequestError) as error:
        raise GitHubRemediationError("The AI provider could not prepare a patch.") from error
    if response.status_code >= 400:
        raise GitHubRemediationError("The AI provider could not prepare a patch.")
    try:
        content = extract_ai_response_content(response.json(), api_format)
        result = json.loads(content)
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise GitHubRemediationError("The AI provider returned an invalid patch response.") from error
    if not isinstance(result, dict) or result.get("patchable") is not True:
        summary = result.get("summary") if isinstance(result, dict) else None
        return (summary[:4000], "") if isinstance(summary, str) else None
    summary = result.get("summary")
    replacement = result.get("replacement")
    if not isinstance(summary, str) or not isinstance(replacement, str) or not replacement.strip():
        raise GitHubRemediationError("The AI provider returned an incomplete patch.")
    if len(replacement.encode("utf-8")) > MAX_REPLACEMENT_BYTES:
        raise GitHubRemediationError("The AI patch exceeds the file size limit.")
    if POTENTIAL_SECRET.search(replacement) or POTENTIAL_PII.search(replacement):
        raise GitHubRemediationError("The proposed patch contains potential private data and was rejected.")
    try:
        ast.parse(replacement, filename=source_path)
    except SyntaxError as error:
        raise GitHubRemediationError("The AI patch did not pass Python syntax validation.") from error
    if replacement == original_source:
        return summary[:4000], ""
    return summary[:4000], replacement


def create_staging_pull_request(event: dict[str, Any]) -> dict[str, str] | None:
    settings = get_settings()
    if not settings.github_repository or not REPOSITORY_PATTERN.fullmatch(settings.github_repository):
        raise GitHubRemediationError("The GitHub repository is not configured.")
    if not settings.github_staging_branch or not BRANCH_PATTERN.fullmatch(settings.github_staging_branch) or ".." in settings.github_staging_branch:
        raise GitHubRemediationError("The staging branch is not configured safely.")
    source_path = event.get("source_path")
    if not isinstance(source_path, str):
        return None
    source_path = validate_remediation_source_path(source_path)
    owner, repository = settings.github_repository.split("/", 1)
    repo_path = f"/repos/{owner}/{repository}"
    token = _installation_token(settings)
    branch_suffix = re.sub(r"[^A-Za-z0-9._-]", "-", f"{event['project_id']}-{event['event_id'][:12]}")
    branch_name = f"ai/sentry-{branch_suffix}"
    if not BRANCH_PATTERN.fullmatch(branch_name):
        raise GitHubRemediationError("The generated staging branch name is invalid.")

    open_pulls = _github_request(
        "GET",
        f"{repo_path}/pulls?state=open&head={quote(f'{owner}:{branch_name}', safe=':/')}&base={quote(settings.github_staging_branch, safe='')}",
        token,
    )
    if isinstance(open_pulls, list) and open_pulls:
        pull_request_url = open_pulls[0].get("html_url")
        return {"summary": str(event.get("triage_summary") or "Existing remediation PR.")[:4000], "pull_request_url": pull_request_url} if isinstance(pull_request_url, str) else None

    base_ref = _github_request(
        "GET",
        f"{repo_path}/git/ref/heads/{quote(settings.github_staging_branch, safe='/')}",
        token,
    )
    base_sha = base_ref.get("object", {}).get("sha") if isinstance(base_ref, dict) else None
    if not isinstance(base_sha, str):
        raise GitHubRemediationError("The configured staging branch was not found.")
    content = _github_request(
        "GET",
        f"{repo_path}/contents/{quote(source_path, safe='/')}?ref={quote(settings.github_staging_branch, safe='')}",
        token,
    )
    if (
        not isinstance(content, dict)
        or content.get("encoding") != "base64"
        or not isinstance(content.get("content"), str)
        or len(content["content"]) > MAX_SOURCE_BYTES * 2
    ):
        raise GitHubRemediationError("The Sentry source file could not be read from the staging branch.")
    try:
        original_bytes = base64.b64decode(content["content"], validate=False)
        original_source = original_bytes.decode("utf-8")
    except (ValueError, UnicodeDecodeError) as error:
        raise GitHubRemediationError("The Sentry source file is not valid UTF-8.") from error
    if len(original_bytes) > MAX_SOURCE_BYTES or POTENTIAL_SECRET.search(original_source) or POTENTIAL_PII.search(original_source):
        raise GitHubRemediationError("The source file is too large or may contain private data; no AI request was made.")
    source_sha = content.get("sha")
    if not isinstance(source_sha, str):
        raise GitHubRemediationError("The source file revision could not be verified.")

    patch_result = _create_ai_replacement(event, source_path, original_source)
    if patch_result is None:
        return None
    summary, replacement = patch_result
    if not replacement:
        return {"summary": summary, "pull_request_url": ""}

    _github_request(
        "POST",
        f"{repo_path}/git/refs",
        token,
        payload={"ref": f"refs/heads/{branch_name}", "sha": base_sha},
    )
    _github_request(
        "PUT",
        f"{repo_path}/contents/{quote(source_path, safe='/')}",
        token,
        payload={
            "message": f"Draft Sentry remediation for {event['event_id'][:12]}",
            "content": base64.b64encode(replacement.encode("utf-8")).decode("ascii"),
            "sha": source_sha,
            "branch": branch_name,
        },
    )
    pull_request = _github_request(
        "POST",
        f"{repo_path}/pulls",
        token,
        payload={
            "title": f"Draft Sentry remediation: {summary[:100]}",
            "body": f"AI-prepared draft for Sentry event `{event['event_id']}`.\n\n{summary}\n\nThis PR is not verified. Review the change and CI results before merging.",
            "head": branch_name,
            "base": settings.github_staging_branch,
            "draft": True,
        },
    )
    pull_request_url = pull_request.get("html_url") if isinstance(pull_request, dict) else None
    if not isinstance(pull_request_url, str):
        raise GitHubRemediationError("GitHub did not return a pull request URL.")
    return {"summary": summary, "pull_request_url": pull_request_url}