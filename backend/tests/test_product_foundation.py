import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.main import app
import app.router as api_router
from app.schemas import WorkflowDefinition, WorkflowCreate
from app.execution_queue import get_execution_queue
from app.execution_worker import run_in_sandbox
from app.supabase_client import supabase_request
from worker.runner import run_workflow, validate_node_config


def test_workflow_rejects_connections_to_missing_nodes() -> None:
    with pytest.raises(ValidationError, match="Every connection must reference an existing node"):
        WorkflowDefinition.model_validate({
            "nodes": [],
            "connections": [{"source": str(uuid4()), "target": str(uuid4())}],
        })


def test_workflow_rejects_raw_credentials_in_node_config() -> None:
    with pytest.raises(ValidationError, match="Store credentials in an integration connection"):
        WorkflowDefinition.model_validate({
            "nodes": [{
                "id": str(uuid4()),
                "type": "action.http",
                "config": {"headers": {"apiKey": "should-not-be-saved"}},
            }],
            "connections": [],
        })


def test_workflow_accepts_a_connected_trigger_and_action() -> None:
    trigger_id = uuid4()
    action_id = uuid4()
    definition = WorkflowDefinition.model_validate({
        "nodes": [
            {"id": str(trigger_id), "type": "trigger.manual", "config": {}},
            {"id": str(action_id), "type": "action.set", "config": {"value": "hello"}},
        ],
        "connections": [{"source": str(trigger_id), "target": str(action_id)}],
    })

    assert len(definition.nodes) == 2
    assert len(definition.connections) == 1


def test_workflow_preserves_legacy_fan_in_join_execution() -> None:
    trigger_id, first_id, second_id, join_id = (uuid4() for _ in range(4))
    definition = WorkflowDefinition.model_validate({
        "nodes": [
            {"id": str(trigger_id), "type": "trigger.manual", "config": {}},
            {"id": str(first_id), "type": "action.set", "config": {"value": "first"}},
            {"id": str(second_id), "type": "action.set", "config": {"value": "second"}},
            {"id": str(join_id), "type": "action.set", "config": {"value": "joined"}},
        ],
        "connections": [
            {"source": str(trigger_id), "target": str(first_id)},
            {"source": str(trigger_id), "target": str(second_id)},
            {"source": str(first_id), "target": str(join_id)},
            {"source": str(second_id), "target": str(join_id)},
        ],
    })

    result = run_workflow(definition.model_dump(mode="json"), {})
    join_step = next(step for step in result["steps"] if step["node_id"] == str(join_id))

    assert result["status"] == "succeeded"
    assert join_step["input"] == {
        str(first_id): {"value": "first"},
        str(second_id): {"value": "second"},
    }
    assert result["outputs"][str(join_id)] == {"value": "joined"}


def test_workflow_draft_allows_unselected_provider_account_but_execution_does_not() -> None:
    trigger_id = uuid4()
    slack_id = uuid4()
    slack_config = {
        "connection_record_id": "",
        "channel": "C0123456789",
        "text": "A test message",
    }
    definition = WorkflowDefinition.model_validate({
        "nodes": [
            {"id": str(trigger_id), "type": "trigger.manual", "config": {}},
            {"id": str(slack_id), "type": "action.slack.send_message", "config": slack_config},
        ],
        "connections": [{"source": str(trigger_id), "target": str(slack_id)}],
    })

    assert definition.nodes[1].config["connection_record_id"] == ""
    with pytest.raises(ValueError, match="valid reference"):
        validate_node_config("action.slack.send_message", slack_config, require_required=True)


def test_workflow_rejects_non_finite_node_positions() -> None:
    with pytest.raises(ValidationError):
        WorkflowDefinition.model_validate({
            "nodes": [{"id": str(uuid4()), "type": "trigger.manual", "position_x": float("inf")}],
            "connections": [],
        })


def test_workflow_name_cannot_be_blank() -> None:
    with pytest.raises(ValidationError, match="Name must not be blank"):
        WorkflowCreate.model_validate({"workspace_id": str(uuid4()), "name": "  "})


def test_product_routes_require_a_bearer_token() -> None:
    async def request_workspaces() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            responses = [
                await client.get("/workspaces"),
                await client.get(f"/ai/status?workspace_id={uuid4()}"),
                await client.post("/ai/workflow-drafts", json={"workspace_id": str(uuid4()), "prompt": "Create a Sturdy workflow", "ai_disclosure_accepted": True}),
            ]
            assert [response.status_code for response in responses] == [401, 401, 401]
            return responses[0]

    response = asyncio.run(request_workspaces())

    assert response.status_code == 401


def test_supabase_request_fails_closed_when_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)

    with pytest.raises(HTTPException) as error:
        asyncio.run(supabase_request("rest/v1/workflows", "user-token"))

    assert error.value.status_code == 503


def test_delete_workflow_uses_guarded_atomic_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> None:
        calls.append({"path": path, "access_token": access_token, **kwargs})

    monkeypatch.setattr(api_router, "supabase_request", fake_supabase_request)
    workflow_id = uuid4()
    response = asyncio.run(api_router.delete_workflow(workflow_id, SimpleNamespace(access_token="workspace-token")))

    assert response.status_code == 204
    assert calls == [{
        "path": "rest/v1/rpc/delete_workflow",
        "access_token": "workspace-token",
        "method": "POST",
        "payload": {"p_workflow_id": str(workflow_id)},
    }]


def test_execute_returns_actionable_client_error_for_invalid_stored_graph(monkeypatch: pytest.MonkeyPatch) -> None:
    workflow_id = uuid4()
    version_id = uuid4()
    trigger_id, first_id, second_id = (str(uuid4()) for _ in range(3))
    stored_definition = {
        "nodes": [
            {"id": trigger_id, "type": "trigger.manual", "config": {}},
            {"id": first_id, "type": "action.set", "config": {"value": "first"}},
            {"id": second_id, "type": "action.set", "config": {"value": "second"}},
        ],
        "connections": [
            {"source": trigger_id, "target": first_id},
            {"source": first_id, "target": second_id},
            {"source": second_id, "target": first_id},
        ],
    }

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> object:
        if path == "rest/v1/workflows":
            return [{"id": str(workflow_id), "current_version_id": str(version_id)}]
        if path == "rest/v1/workflow_versions":
            return [{"definition": stored_definition}]
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_threadpool(func: object, *args: object, **kwargs: object) -> object:
        if func is api_router.get_execution_queue:
            return object()
        raise AssertionError("This legacy graph must fail before an execution is enqueued.")

    monkeypatch.setattr(api_router, "get_settings", lambda: SimpleNamespace(redis_url="redis://test"))
    monkeypatch.setattr(api_router, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(api_router, "run_in_threadpool", fake_threadpool)

    with pytest.raises(HTTPException) as error:
        asyncio.run(api_router.execute_workflow(workflow_id, SimpleNamespace(access_token="workspace-token")))

    assert error.value.status_code == 422
    assert "saved workflow" in error.value.detail.lower()


def test_dashboard_execution_metrics_uses_organization_scoped_period_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, int]]:
        calls.append({"path": path, "access_token": access_token, **kwargs})
        return [{"current_runs": 3, "previous_runs": 2, "current_succeeded": 2, "current_failed": 1, "previous_succeeded": 1, "previous_failed": 1}]

    monkeypatch.setattr(api_router, "supabase_request", fake_supabase_request)
    organization_id = uuid4()
    current_start = datetime(2026, 12, 10, tzinfo=timezone.utc)
    previous_start = datetime(2026, 12, 3, tzinfo=timezone.utc)
    metrics = asyncio.run(api_router.get_dashboard_execution_metrics(
        organization_id,
        current_start,
        previous_start,
        SimpleNamespace(access_token="workspace-token"),
    ))

    assert metrics["current_runs"] == 3
    assert calls == [{
        "path": "rest/v1/rpc/get_dashboard_execution_metrics",
        "access_token": "workspace-token",
        "method": "POST",
        "payload": {
            "p_organization_id": str(organization_id),
            "p_current_start": current_start.isoformat(),
            "p_previous_start": previous_start.isoformat(),
        },
    }]


def test_execution_queue_fails_closed_without_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "")

    with pytest.raises(HTTPException) as error:
        get_execution_queue()

    assert error.value.status_code == 503


def test_sandbox_runner_executes_manual_trigger_and_set_value() -> None:
    trigger_id = str(uuid4())
    action_id = str(uuid4())
    result = run_workflow({
        "nodes": [
            {"id": trigger_id, "type": "trigger.manual", "config": {}},
            {"id": action_id, "type": "action.set", "config": {"value": "ready"}},
        ],
        "connections": [{"source": trigger_id, "target": action_id}],
    }, {"source": "manual"})

    assert result["status"] == "succeeded"
    assert [step["status"] for step in result["steps"]] == ["succeeded", "succeeded"]
    assert result["steps"][0]["output"] == {"source": "manual"}
    assert result["steps"][1]["output"] == {"value": "ready"}


def test_sandbox_runner_fails_closed_for_unimplemented_nodes() -> None:
    trigger_id = str(uuid4())
    http_id = str(uuid4())
    result = run_workflow({
        "nodes": [
            {"id": trigger_id, "type": "trigger.manual", "config": {}},
            {"id": http_id, "type": "action.http", "config": {"url": "https://example.com"}},
        ],
        "connections": [{"source": trigger_id, "target": http_id}],
    }, {})

    assert result["status"] == "failed"
    assert result["steps"][-1]["error"]["field"] == "type"


def test_sandbox_runner_rejects_cycles_and_unconnected_nodes() -> None:
    first_id = str(uuid4())
    second_id = str(uuid4())
    with pytest.raises(ValueError, match="cycle"):
        run_workflow({
            "nodes": [
                {"id": first_id, "type": "trigger.manual", "config": {}},
                {"id": second_id, "type": "action.set", "config": {}},
            ],
            "connections": [{"source": first_id, "target": second_id}, {"source": second_id, "target": first_id}],
        }, {})

    with pytest.raises(ValueError, match="connected to the manual trigger"):
        run_workflow({
            "nodes": [
                {"id": first_id, "type": "trigger.manual", "config": {}},
                {"id": second_id, "type": "action.set", "config": {}},
            ],
            "connections": [],
        }, {})


def test_docker_sandbox_has_no_network_or_mount_and_applies_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    import subprocess
    from types import SimpleNamespace

    import app.execution_worker as execution_worker

    observed: dict[str, object] = {}
    expected_result = {"status": "succeeded", "steps": [], "outputs": {}}

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        observed["command"] = command
        observed["input"] = kwargs["input"]
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(expected_result).encode(), stderr=b"")

    monkeypatch.setattr(execution_worker, "get_settings", lambda: SimpleNamespace(
        sandbox_image="sturdy-runner:test",
        execution_timeout_seconds=60,
    ))
    monkeypatch.setattr(execution_worker.subprocess, "run", fake_run)
    result = run_in_sandbox(str(uuid4()), {"nodes": [], "connections": []}, {})
    command = observed["command"]

    assert result == expected_result
    assert "--network=none" in command
    assert "--read-only" in command
    assert "--memory=256m" in command
    assert "--cpus=0.5" in command
    assert "--pids-limit=32" in command
    assert "--cap-drop=ALL" in command
    assert "--security-opt=no-new-privileges" in command
    assert "-v" not in command
    assert "--mount" not in command