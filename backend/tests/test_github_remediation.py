import base64
from types import SimpleNamespace

import pytest

import app.github_remediation as remediation


def remediation_settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "github_app_id": "12345",
        "github_app_private_key": "unused-in-test",
        "github_app_installation_id": "67890",
        "github_repository": "sturdy/sturdy-workflow-platform",
        "github_staging_branch": "staging",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_remediation_source_path_is_restricted_to_backend_python_files() -> None:
    assert remediation.validate_remediation_source_path("backend/app/router.py") == "backend/app/router.py"
    assert remediation.validate_remediation_source_path("backend/worker/runner.py") == "backend/worker/runner.py"
    for path in ("../.env", "frontend/app/page.tsx", "backend/app/../../.env", ".github/workflows/ci.yml"):
        with pytest.raises(remediation.GitHubRemediationError):
            remediation.validate_remediation_source_path(path)


def test_ai_remediation_opens_a_draft_pr_only_against_staging(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(remediation, "get_settings", lambda: remediation_settings())
    monkeypatch.setattr(remediation, "_installation_token", lambda settings: "github-installation-token")
    monkeypatch.setattr(
        remediation,
        "_create_ai_replacement",
        lambda event, path, source: ("Guard against missing input", "def handler():\n    return 'fixed'\n"),
    )
    calls: list[tuple[str, str, dict[str, object] | None]] = []
    source = base64.b64encode(b"def handler():\n    return 'broken'\n").decode()

    def fake_github_request(method: str, path: str, token: str, *, payload: dict[str, object] | None = None) -> object:
        calls.append((method, path, payload))
        if path.endswith("/pulls?state=open&head=sturdy:ai/sentry-42-aaaaaaaaaaaa&base=staging"):
            return []
        if path.endswith("/git/ref/heads/staging"):
            return {"object": {"sha": "staging-base-sha"}}
        if path.endswith("/contents/backend/app/router.py?ref=staging"):
            return {"encoding": "base64", "content": source, "sha": "source-sha"}
        if method == "POST" and path.endswith("/git/refs"):
            return {"ref": "refs/heads/ai/sentry-42-aaaaaaaaaaaa"}
        if method == "PUT" and path.endswith("/contents/backend/app/router.py"):
            return {"commit": {"sha": "change-sha"}}
        if method == "POST" and path.endswith("/pulls"):
            return {"html_url": "https://github.com/sturdy/sturdy-workflow-platform/pull/42"}
        raise AssertionError(f"Unexpected GitHub request: {method} {path}")

    monkeypatch.setattr(remediation, "_github_request", fake_github_request)
    result = remediation.create_staging_pull_request({
        "project_id": "42",
        "event_id": "a" * 32,
        "source_path": "backend/app/router.py",
        "event_title": "A sanitized error",
        "triage_summary": "Existing summary",
    })

    assert result == {"summary": "Guard against missing input", "pull_request_url": "https://github.com/sturdy/sturdy-workflow-platform/pull/42"}
    create_branch = next(payload for method, path, payload in calls if method == "POST" and path.endswith("/git/refs"))
    assert create_branch == {"ref": "refs/heads/ai/sentry-42-aaaaaaaaaaaa", "sha": "staging-base-sha"}
    update_file = next(payload for method, path, payload in calls if method == "PUT")
    assert update_file["branch"] == "ai/sentry-42-aaaaaaaaaaaa"
    create_pr = next(payload for method, path, payload in calls if method == "POST" and path.endswith("/pulls"))
    assert create_pr["base"] == "staging"
    assert create_pr["draft"] is True
    assert create_pr["head"].startswith("ai/sentry-")
    assert "main" not in str(calls)


def test_remediation_refuses_source_with_potential_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(remediation, "get_settings", lambda: remediation_settings())
    monkeypatch.setattr(remediation, "_installation_token", lambda settings: "github-installation-token")
    source = base64.b64encode(b"API_KEY = 'sk-123456789012345678901234567890'\n").decode()

    def fake_github_request(method: str, path: str, token: str, *, payload: dict[str, object] | None = None) -> object:
        if path.endswith("/pulls?state=open&head=sturdy:ai/sentry-42-aaaaaaaaaaaa&base=staging"):
            return []
        if path.endswith("/git/ref/heads/staging"):
            return {"object": {"sha": "staging-base-sha"}}
        if path.endswith("/contents/backend/app/router.py?ref=staging"):
            return {"encoding": "base64", "content": source, "sha": "source-sha"}
        raise AssertionError("Credential-bearing source must be rejected before the AI or GitHub write step.")

    monkeypatch.setattr(remediation, "_github_request", fake_github_request)
    with pytest.raises(remediation.GitHubRemediationError, match="private data"):
        remediation.create_staging_pull_request({
            "project_id": "42", "event_id": "a" * 32, "source_path": "backend/app/router.py"
        })