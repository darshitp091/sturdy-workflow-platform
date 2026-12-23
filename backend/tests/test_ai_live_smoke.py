import asyncio
import json
import os
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.ai_provider import extract_ai_response_content
import app.ai_workflows as ai_workflows
from app.auth import AuthContext

@pytest.mark.skipif(os.getenv("RUN_LIVE_AI_SMOKE") != "1", reason="requires an explicit live AI provider smoke-test opt-in")
def test_live_configured_provider_workflow_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORT_AI_ENABLED", "true")
    settings = ai_workflows.get_settings()
    if not settings.support_ai_api_key or not settings.support_ai_model:
        pytest.fail("SUPPORT_AI_API_KEY is not configured in the backend environment.")
    monkeypatch.setattr(ai_workflows, "get_settings", lambda: settings)

    async def allow_workspace_member(context: AuthContext, workspace_id: object) -> str:
        return str(uuid4())

    async def empty_workspace_apps(context: AuthContext, organization_id: str) -> tuple[list[dict[str, object]], bool]:
        return [], True

    monkeypatch.setattr(ai_workflows, "_require_workspace_member", allow_workspace_member)
    monkeypatch.setattr(ai_workflows, "_workspace_app_context", empty_workspace_apps)
    response_metadata: dict[str, object] = {}
    original_async_client = ai_workflows.httpx.AsyncClient

    class MetadataClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            self.client = original_async_client(*args, **kwargs)

        async def __aenter__(self) -> "MetadataClient":
            await self.client.__aenter__()
            return self

        async def __aexit__(self, *args: object) -> object:
            return await self.client.__aexit__(*args)

        async def post(self, *args: object, **kwargs: object) -> object:
            response = await self.client.post(*args, **kwargs)
            response_metadata["status"] = response.status_code
            if response.status_code < 400:
                body = response.json()
                try:
                    content = extract_ai_response_content(body, settings.support_ai_api_format)
                except (ValueError, KeyError, IndexError, TypeError):
                    content = ""
                response_metadata.update({
                    "model": body.get("model"),
                    "usage": body.get("usage"),
                    "content_is_json": isinstance(content, str) and _is_json(content),
                })
            else:
                error = response.json().get("error")
                if isinstance(error, dict):
                    response_metadata.update({
                        "error_type": error.get("type"),
                        "error_code": error.get("code"),
                        "error_param": error.get("param"),
                    })
            return response

    monkeypatch.setattr(ai_workflows.httpx, "AsyncClient", MetadataClient)
    context = AuthContext(access_token="local-smoke-test", user={"id": str(uuid4())})
    try:
        result = asyncio.run(ai_workflows.generate_workflow_drafts(
            context,
            workspace_id=uuid4(),
            prompt='Create one workflow with an Edit Fields step that sets the value "hello".',
            max_drafts=1,
            ai_disclosure_accepted=True,
        ))
    except HTTPException as error:
        pytest.fail(f"{error.detail} (upstream metadata: {response_metadata})", pytrace=False)

    if response_metadata.get("content_is_json") is not True:
        pytest.fail("Live smoke response was not a JSON workflow payload.", pytrace=False)
    assert result["state"] == "ready"
    assert result["auto_saved"] is False
    assert result["auto_executed"] is False
    assert [node["type"] for node in result["definition"]["nodes"]] == ["trigger.manual", "action.set"]
    assert result["definition"]["connections"]


def _is_json(content: str) -> bool:
    try:
        json.loads(content)
        return True
    except (TypeError, ValueError):
        return False