import asyncio
import os
from uuid import uuid4

import pytest

import app.ai_workflows as ai_workflows
from app.auth import AuthContext


@pytest.mark.skipif(os.getenv("RUN_LIVE_AI_SMOKE") != "1", reason="requires an explicit live AnyRouter smoke-test opt-in")
def test_live_anyrouter_workflow_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORT_AI_ENABLED", "true")
    settings = ai_workflows.get_settings()
    if settings.support_ai_model != "anyrouter/free":
        pytest.fail("Live smoke test is restricted to the configured AnyRouter free route.")
    if not settings.support_ai_api_key:
        pytest.fail("SUPPORT_AI_API_KEY is not configured in the backend environment.")

    async def allow_workspace_member(context: AuthContext, workspace_id: object) -> str:
        return str(uuid4())

    async def empty_workspace_apps(context: AuthContext, organization_id: str) -> tuple[list[dict[str, object]], bool]:
        return [], True

    monkeypatch.setattr(ai_workflows, "_require_workspace_member", allow_workspace_member)
    monkeypatch.setattr(ai_workflows, "_workspace_app_context", empty_workspace_apps)
    context = AuthContext(access_token="local-smoke-test", user={"id": str(uuid4())})
    result = asyncio.run(ai_workflows.generate_workflow_drafts(
        context,
        workspace_id=uuid4(),
        prompt='Create one workflow with an Edit Fields step that sets the value "hello".',
        max_drafts=1,
        ai_disclosure_accepted=True,
    ))

    assert result["drafts"]
    assert result["auto_saved"] is False
    assert result["auto_executed"] is False
    assert [node["type"] for node in result["drafts"][0]["definition"]["nodes"]] == ["trigger.manual", "action.set"]