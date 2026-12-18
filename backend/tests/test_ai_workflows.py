import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import app.ai_workflows as ai_workflows
import app.router as api_router
from app.auth import AuthContext
from app.schemas import AIWorkflowDraftRequest

USER_ID = str(uuid4())
WORKSPACE_ID = uuid4()
ORGANIZATION_ID = str(uuid4())
ACCESS_TOKEN = "test-access-token"


def member_context(role: str = "member") -> AuthContext:
    return AuthContext(access_token=ACCESS_TOKEN, user={"id": USER_ID, "role": role})


def configured_settings() -> SimpleNamespace:
    return SimpleNamespace(
        support_ai_enabled=True,
        support_ai_api_key="server-only-test-key",
        support_ai_api_url="https://anyrouter.dev/api/v1",
        support_ai_model="anyrouter/free",
        execution_egress_enabled=False,
        egress_proxy_signing_key="",
        nango_api_key="",
        execution_docker_network="sturdy-jobs",
    )


async def workspace_request(path: str, access_token: str, **kwargs: object) -> object:
    assert access_token == ACCESS_TOKEN
    if path == "rest/v1/workspaces":
        return [{"id": str(WORKSPACE_ID), "organization_id": ORGANIZATION_ID}]
    if path == "rest/v1/organization_members":
        return [{"role": "member"}]
    if path == "rest/v1/connections":
        return []
    raise AssertionError(f"Unexpected request: {path}")


class FakeResponse:
    status_code = 200

    def __init__(self, content: str) -> None:
        self.content = content

    def json(self) -> dict[str, object]:
        return {"choices": [{"message": {"content": self.content}}]}


class FakeClient:
    def __init__(self, response: FakeResponse, observed: dict[str, object]) -> None:
        self.response = response
        self.observed = observed

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def post(self, url: str, *, headers: dict[str, str], json: dict[str, object]) -> FakeResponse:
        self.observed.update({"url": url, "headers": headers, "payload": json})
        return self.response


def install_workspace_and_ai_mocks(monkeypatch: pytest.MonkeyPatch, content: str) -> dict[str, object]:
    observed: dict[str, object] = {}

    async def empty_provider_catalog() -> list[dict[str, object]]:
        return []

    monkeypatch.setattr(ai_workflows, "get_settings", configured_settings)
    monkeypatch.setattr(ai_workflows, "supabase_request", workspace_request)
    monkeypatch.setattr(ai_workflows, "list_provider_catalog", empty_provider_catalog)
    monkeypatch.setattr(ai_workflows, "_request_times", {})
    monkeypatch.setattr(ai_workflows.httpx, "AsyncClient", lambda **kwargs: FakeClient(FakeResponse(content), observed))
    return observed


def test_ai_status_is_workspace_scoped_and_lists_only_enabled_operations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_workflows, "get_settings", configured_settings)
    monkeypatch.setattr(ai_workflows, "supabase_request", workspace_request)
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: False)

    status = asyncio.run(ai_workflows.get_ai_status(member_context(), WORKSPACE_ID))

    assert status["assistant_name"] == "Sturdy-v1"
    assert status["provider"] == "AnyRouter"
    assert status["available"] is True
    assert {operation["type"] for operation in status["operations"]} == {"trigger.manual", "action.set"}


def test_ai_status_returns_only_safe_configured_app_capabilities(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_workflows, "get_settings", configured_settings)
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: True)

    async def provider_catalog() -> list[dict[str, object]]:
        return [
            {
                "provider": "slack",
                "display_name": "Slack",
                "connectable": True,
                "workflow_ready": True,
                "registered_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
                "runnable_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
                "integrations": [{"id": "private-nango-integration-key", "display_name": "Sturdy Slack"}],
            },
            {
                "provider": "gmail",
                "display_name": "Gmail",
                "connectable": True,
                "workflow_ready": False,
                "registered_operations": [],
                "runnable_operations": [],
                "integrations": [{"id": "private-gmail-integration-key", "display_name": "Sturdy Gmail"}],
            },
        ]

    async def workspace_with_connections(path: str, access_token: str, **kwargs: object) -> object:
        assert access_token == ACCESS_TOKEN
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": ORGANIZATION_ID}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        if path == "rest/v1/connections":
            assert kwargs["params"]["select"] == "provider"
            return [{"provider": "slack", "nango_connection_id": "private-account-id"}]
        raise AssertionError(f"Unexpected request: {path}")

    monkeypatch.setattr(ai_workflows, "supabase_request", workspace_with_connections)
    monkeypatch.setattr(ai_workflows, "list_provider_catalog", provider_catalog)

    status = asyncio.run(ai_workflows.get_ai_status(member_context(), WORKSPACE_ID))

    assert status["apps"] == [
        {
            "provider": "gmail",
            "display_name": "Gmail",
            "connectable": True,
            "connected": False,
            "registered_operations": [],
            "runnable_operations": [],
        },
        {
            "provider": "slack",
            "display_name": "Slack",
            "connectable": True,
            "connected": True,
            "registered_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
            "runnable_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
        },
    ]
    assert {operation["type"] for operation in status["operations"]} == {
        "trigger.manual", "action.set", "action.slack.send_message",
    }
    assert "private-nango-integration-key" not in str(status)
    assert "private-account-id" not in str(status)


def test_ai_workflow_request_requires_explicit_disclosure_acceptance() -> None:
    with pytest.raises(ValidationError):
        AIWorkflowDraftRequest.model_validate({
            "workspace_id": str(WORKSPACE_ID),
            "prompt": "Create a Sturdy workflow",
            "ai_disclosure_accepted": False,
        })


def test_ai_workflow_draft_is_sanitized_validated_and_not_saved_or_executed(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "message": "I drafted a simple value-setting workflow.",
        "drafts": [{
            "name": "Prepare a lead note",
            "summary": "Create a reviewable manual workflow.",
            "steps": [{"type": "action.set", "label": "Set lead note", "config": {"value": "New lead received"}}],
        }],
    }
    observed = install_workspace_and_ai_mocks(monkeypatch, json.dumps(response))
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: False)

    result = asyncio.run(ai_workflows.generate_workflow_drafts(
        member_context(),
        workspace_id=WORKSPACE_ID,
        prompt="Set this note. api_key=sk-secret-value, contact me at member@example.com or https://private.test/path",
        max_drafts=1,
        ai_disclosure_accepted=True,
    ))

    payload = observed["payload"]
    request_text = str(payload["messages"][-1]["content"])
    definition = result["drafts"][0]["definition"]
    assert observed["url"] == ai_workflows.ANYROUTER_CHAT_COMPLETIONS_URL
    assert observed["headers"]["Authorization"] == "Bearer server-only-test-key"
    assert observed["headers"]["HTTP-Referer"] == "https://www.usesturdy.online"
    assert "sk-secret-value" not in request_text
    assert "member@example.com" not in request_text
    assert "private.test" not in request_text
    assert [node["type"] for node in definition["nodes"]] == ["trigger.manual", "action.set"]
    assert len(definition["connections"]) == 1
    assert result["auto_saved"] is False
    assert result["auto_executed"] is False


def test_ai_draft_allows_only_registered_provider_operations_and_never_invents_connection_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "message": "Review the channel before using this draft.",
        "drafts": [{
            "name": "Notify the team",
            "summary": "Create a Slack notification draft.",
            "steps": [{"type": "action.slack.send_message", "label": "Post update", "config": {"text": "A workflow needs review."}}],
        }],
    }
    install_workspace_and_ai_mocks(monkeypatch, json.dumps(response))
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: True)

    async def configured_slack_catalog() -> list[dict[str, object]]:
        return [{
            "provider": "slack",
            "display_name": "Slack",
            "connectable": True,
            "workflow_ready": True,
            "registered_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
            "runnable_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
            "integrations": [{"id": "private-integration-id", "display_name": "Sturdy Slack"}],
        }]

    monkeypatch.setattr(ai_workflows, "list_provider_catalog", configured_slack_catalog)

    result = asyncio.run(ai_workflows.generate_workflow_drafts(
        member_context(), workspace_id=WORKSPACE_ID, prompt="Draft a Slack notification", max_drafts=1, ai_disclosure_accepted=True
    ))

    action = result["drafts"][0]["definition"]["nodes"][1]
    assert action["type"] == "action.slack.send_message"
    assert "connection_record_id" not in action["config"]
    assert "channel" not in action["config"]
    assert "Connect a Slack account" in result["drafts"][0]["required_setup"][0]


def test_ai_explicit_app_request_uses_configured_operation_and_never_starts_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "message": "I drafted the Slack message. Connect and review the destination before saving.",
        "drafts": [{
            "name": "Notify the team",
            "summary": "Send the requested update through Slack.",
            "steps": [{"type": "action.slack.send_message", "label": "Send Slack update", "config": {"text": "A new item is ready for review."}}],
        }],
    }
    observed = install_workspace_and_ai_mocks(monkeypatch, json.dumps(response))
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: True)
    catalog_reads: list[str] = []

    async def configured_slack_catalog() -> list[dict[str, object]]:
        catalog_reads.append("catalog")
        return [{
            "provider": "slack",
            "display_name": "Slack",
            "connectable": True,
            "workflow_ready": True,
            "registered_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
            "runnable_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
            "integrations": [{"id": "must-not-reach-model", "display_name": "Private test integration"}],
        }]

    monkeypatch.setattr(ai_workflows, "list_provider_catalog", configured_slack_catalog)

    async def workspace_with_private_connection(path: str, access_token: str, **kwargs: object) -> object:
        assert access_token == ACCESS_TOKEN
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": ORGANIZATION_ID}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        if path == "rest/v1/connections":
            return [{
                "provider": "slack",
                "nango_connection_id": "private-account-id",
                "nango_integration_id": "private-integration-id",
                "account_email": "person@example.com",
            }]
        raise AssertionError(f"Unexpected request: {path}")

    monkeypatch.setattr(ai_workflows, "supabase_request", workspace_with_private_connection)
    result = asyncio.run(ai_workflows.generate_workflow_drafts(
        member_context(),
        workspace_id=WORKSPACE_ID,
        prompt="When I ask for an update, send it to Slack.",
        max_drafts=1,
        ai_disclosure_accepted=True,
    ))

    system_prompt = observed["payload"]["messages"][0]["content"]
    action = result["drafts"][0]["definition"]["nodes"][1]
    assert "Slack" in system_prompt
    assert "action.slack.send_message" in system_prompt
    assert "user-initiated" in system_prompt
    assert '"connected":true' in system_prompt
    assert "private-account-id" not in system_prompt
    assert "private-integration-id" not in system_prompt
    assert "Private test integration" not in system_prompt
    assert "person@example.com" not in system_prompt
    assert action["type"] == "action.slack.send_message"
    assert "connection_record_id" not in action["config"]
    assert "Select a connected Slack account" in result["drafts"][0]["required_setup"][0]
    assert catalog_reads == ["catalog"]
    assert "rest/v1/integrations/connect-session" not in str(observed)


def test_ai_can_return_an_explanation_without_a_fake_partial_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "message": "Gmail actions are not available in workflow drafts yet, so I haven’t replaced that step with another app.",
        "drafts": [],
    }
    install_workspace_and_ai_mocks(monkeypatch, json.dumps(response))

    result = asyncio.run(ai_workflows.generate_workflow_drafts(
        member_context(),
        workspace_id=WORKSPACE_ID,
        prompt="When a new email arrives in Gmail, send a Slack message.",
        max_drafts=1,
        ai_disclosure_accepted=True,
    ))

    assert result["drafts"] == []
    assert "Gmail actions are not available" in result["message"]


def test_ai_draft_rejects_an_operation_when_restricted_egress_is_not_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "message": "Drafted.",
        "drafts": [{
            "name": "Send Slack notification",
            "summary": "Notify a channel.",
            "steps": [{"type": "action.slack.send_message", "label": "Notify", "config": {"text": "Done"}}],
        }],
    }
    install_workspace_and_ai_mocks(monkeypatch, json.dumps(response))
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: False)

    with pytest.raises(HTTPException) as error:
        asyncio.run(ai_workflows.generate_workflow_drafts(
            member_context(), workspace_id=WORKSPACE_ID, prompt="Send a Slack message", max_drafts=1, ai_disclosure_accepted=True
        ))

    assert error.value.status_code == 502
    assert "not enabled" in error.value.detail


def test_ai_draft_rejects_arbitrary_http_nodes_and_sensitive_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "message": "Drafted.",
        "drafts": [{
            "name": "Fetch data",
            "summary": "Use an arbitrary URL.",
            "steps": [{"type": "action.http", "label": "Fetch", "config": {"url": "https://example.test"}}],
        }],
    }
    install_workspace_and_ai_mocks(monkeypatch, json.dumps(response))
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: False)

    with pytest.raises(HTTPException) as error:
        asyncio.run(ai_workflows.generate_workflow_drafts(
            member_context(), workspace_id=WORKSPACE_ID, prompt="Make a request", max_drafts=1, ai_disclosure_accepted=True
        ))
    assert error.value.status_code == 502


def test_ai_draft_discards_model_output_that_looks_like_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    response = {
        "message": "Here is the draft.",
        "drafts": [{
            "name": "Save credential",
            "summary": "The model echoed a credential-like value.",
            "steps": [{"type": "action.set", "label": "Store it", "config": {"value": "sk-ar-v1-012345678901234567890123"}}],
        }],
    }
    install_workspace_and_ai_mocks(monkeypatch, json.dumps(response))
    monkeypatch.setattr(ai_workflows, "restricted_egress_ready", lambda: False)

    with pytest.raises(HTTPException) as error:
        asyncio.run(ai_workflows.generate_workflow_drafts(
            member_context(), workspace_id=WORKSPACE_ID, prompt="Create a workflow", max_drafts=1, ai_disclosure_accepted=True
        ))

    assert error.value.status_code == 502
    assert "credential" in error.value.detail


def test_ai_draft_rejects_non_member_workspace_and_viewer_role(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_membership(path: str, *args: object, **kwargs: object) -> object:
        return [{"id": str(WORKSPACE_ID), "organization_id": ORGANIZATION_ID}] if path == "rest/v1/workspaces" else []

    monkeypatch.setattr(ai_workflows, "supabase_request", no_membership)
    with pytest.raises(HTTPException) as missing_membership:
        asyncio.run(ai_workflows.get_ai_status(member_context(), WORKSPACE_ID))
    assert missing_membership.value.status_code == 404

    async def viewer_membership(path: str, *args: object, **kwargs: object) -> object:
        return [{"id": str(WORKSPACE_ID), "organization_id": ORGANIZATION_ID}] if path == "rest/v1/workspaces" else [{"role": "viewer"}]

    monkeypatch.setattr(ai_workflows, "supabase_request", viewer_membership)
    with pytest.raises(HTTPException) as viewer:
        asyncio.run(ai_workflows.get_ai_status(member_context("viewer"), WORKSPACE_ID))
    assert viewer.value.status_code == 403


def test_ai_draft_rate_limit_is_per_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_workflows, "_request_times", {})
    monkeypatch.setattr(ai_workflows.time, "monotonic", lambda: 10.0)
    for _ in range(ai_workflows.MAX_DRAFTS_PER_MINUTE):
        ai_workflows._check_request_rate(USER_ID)
    with pytest.raises(HTTPException) as error:
        ai_workflows._check_request_rate(USER_ID)
    assert error.value.status_code == 429


def test_execution_route_accepts_registered_provider_nodes_only_when_egress_is_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.schemas import WorkflowDefinition

    workflow_id = uuid4()
    version_id = uuid4()
    execution_id = uuid4()
    connection_id = uuid4()
    trigger_id = str(uuid4())
    action_id = str(uuid4())
    definition = WorkflowDefinition.model_validate({
        "nodes": [
            {"id": trigger_id, "type": "trigger.manual", "config": {}},
            {"id": action_id, "type": "action.slack.send_message", "config": {
                "connection_record_id": str(connection_id), "channel": "C0123456789", "text": "Review needed",
            }},
        ],
        "connections": [{"source": trigger_id, "target": action_id}],
    }).model_dump(mode="json")
    calls: list[str] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        calls.append(path)
        if path == "rest/v1/workflows":
            return [{"id": str(workflow_id), "current_version_id": str(version_id)}]
        if path == "rest/v1/workflow_versions":
            return [{"definition": definition}]
        if path == "rest/v1/rpc/create_workflow_execution":
            return [{"id": str(execution_id)}]
        raise AssertionError(f"Unexpected request: {path}")

    queued: list[object] = []
    async def fake_threadpool(func: object, *args: object, **kwargs: object) -> object:
        if func is api_router.get_execution_queue:
            return object()
        if func is api_router.enqueue_execution:
            queued.extend(args)
            return None
        raise AssertionError("Unexpected threadpool function")

    monkeypatch.setattr(api_router, "get_settings", lambda: SimpleNamespace(redis_url="redis://queue"))
    monkeypatch.setattr(api_router, "run_in_threadpool", fake_threadpool)
    monkeypatch.setattr(api_router, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(api_router, "restricted_egress_ready", lambda: True)

    result = asyncio.run(api_router.execute_workflow(workflow_id, member_context()))

    assert result["status"] == "queued"
    assert "rest/v1/rpc/create_workflow_execution" in calls
    assert queued[-1] == execution_id


def test_execution_route_refuses_provider_nodes_without_restricted_egress(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.schemas import WorkflowDefinition

    workflow_id = uuid4()
    trigger_id = str(uuid4())
    action_id = str(uuid4())
    definition = WorkflowDefinition.model_validate({
        "nodes": [
            {"id": trigger_id, "type": "trigger.manual", "config": {}},
            {"id": action_id, "type": "action.slack.send_message", "config": {
                "connection_record_id": str(uuid4()), "channel": "C0123456789", "text": "Review needed",
            }},
        ],
        "connections": [{"source": trigger_id, "target": action_id}],
    }).model_dump(mode="json")

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        if path == "rest/v1/workflows":
            return [{"id": str(workflow_id), "current_version_id": str(uuid4())}]
        if path == "rest/v1/workflow_versions":
            return [{"definition": definition}]
        raise AssertionError(f"The route should stop before {path}")

    async def fake_threadpool(func: object, *args: object, **kwargs: object) -> object:
        return object()

    monkeypatch.setattr(api_router, "get_settings", lambda: SimpleNamespace(redis_url="redis://queue"))
    monkeypatch.setattr(api_router, "run_in_threadpool", fake_threadpool)
    monkeypatch.setattr(api_router, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(api_router, "restricted_egress_ready", lambda: False)

    with pytest.raises(HTTPException) as error:
        asyncio.run(api_router.execute_workflow(workflow_id, member_context()))
    assert error.value.status_code == 503
    assert "Restricted provider egress" in error.value.detail