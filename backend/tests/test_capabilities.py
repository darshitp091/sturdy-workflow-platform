import asyncio
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.auth import AuthContext
from app.capabilities import build_node_capabilities, validate_workflow_graph
from app.main import app
from app.schemas import WorkflowDefinition


def _node(node_type: str, config: dict[str, object] | None = None) -> dict[str, object]:
    return {"id": str(uuid4()), "type": node_type, "config": config or {}}


def test_capability_manifest_distinguishes_live_needs_connection_and_unavailable() -> None:
    providers = [{
        "provider": "slack",
        "display_name": "Slack",
        "connectable": True,
        "workflow_ready": True,
        "registered_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
        "runnable_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
    }]

    manifest = build_node_capabilities(providers, {"slack"}, catalog_available=True)
    by_type = {node["type"]: node for node in manifest["nodes"]}

    assert by_type["trigger.manual"]["availability"] == "live"
    assert by_type["action.set"]["ai_eligible"] is True
    assert by_type["action.slack.send_message"]["availability"] == "live"
    assert by_type["action.slack.send_message"]["provider"] == "slack"
    assert by_type["action.slack.send_message"]["required_fields"] == ["channel", "text"]
    assert by_type["action.slack.send_message"]["connection_required"] is True
    assert by_type["action.slack.send_message"]["data_mapping_fields"] == ["text"]
    assert by_type["action.slack.send_message"]["supports_dynamic_data_mapping"] is True
    assert by_type["trigger.manual"]["supports_dynamic_data_mapping"] is False
    assert by_type["action.set"]["output_data_description"] == "An object with one value property containing the configured value."
    assert "do not assume an output path" in by_type["action.slack.send_message"]["output_data_description"]
    assert "credentials" not in str(manifest)
    assert "private-account-id" not in str(manifest)

    disconnected = build_node_capabilities(providers, set(), catalog_available=True)
    disconnected_slack = next(
        node for node in disconnected["nodes"] if node["type"] == "action.slack.send_message"
    )
    assert disconnected_slack["availability"] == "needs_connection"
    assert disconnected_slack["ai_eligible"] is True


def test_capability_manifest_fails_closed_when_app_is_not_configured_or_egress_is_off() -> None:
    registered_slack = [{
        "provider": "slack",
        "display_name": "Slack",
        "connectable": True,
        "workflow_ready": False,
        "registered_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
        "runnable_operations": [],
    }]

    not_ready = build_node_capabilities(registered_slack, {"slack"}, catalog_available=True)
    slack = next(node for node in not_ready["nodes"] if node["type"] == "action.slack.send_message")
    assert slack["availability"] == "coming_soon"
    assert slack["ai_eligible"] is False

    unconfigured = build_node_capabilities([], set(), catalog_available=False)
    slack = next(node for node in unconfigured["nodes"] if node["type"] == "action.slack.send_message")
    assert slack["connectable"] is False
    assert slack["ai_eligible"] is False
    assert unconfigured["catalog_available"] is False


def test_ai_model_capability_waits_for_isolated_egress_and_encryption() -> None:
    unavailable = build_node_capabilities([], set(), catalog_available=False, ai_nodes_ready=False)
    ai_node = next(node for node in unavailable["nodes"] if node["type"] == "ai.model")
    assert ai_node["availability"] == "coming_soon"
    assert ai_node["ai_eligible"] is False

    ready = build_node_capabilities([], set(), catalog_available=False, ai_nodes_ready=True)
    ai_node = next(node for node in ready["nodes"] if node["type"] == "ai.model")
    assert ai_node["availability"] == "live"
    assert ai_node["ai_eligible"] is True
    assert ai_node["connection_required"] is False


def test_http_node_capability_requires_a_configured_allowlist() -> None:
    unavailable = build_node_capabilities([], set(), catalog_available=False, http_nodes_ready=False)
    http_node = next(node for node in unavailable["nodes"] if node["type"] == "action.http")
    assert http_node["availability"] == "coming_soon"

    ready = build_node_capabilities([], set(), catalog_available=False, http_nodes_ready=True)
    http_node = next(node for node in ready["nodes"] if node["type"] == "action.http")
    assert http_node["availability"] == "live"
    assert http_node["connection_required"] is False


def test_workflow_definition_rejects_unknown_nodes_and_uncontracted_config() -> None:
    with pytest.raises(ValidationError, match="not registered"):
        WorkflowDefinition.model_validate({"nodes": [_node("logic.if")], "connections": []})

    with pytest.raises(ValidationError, match="unsupported configuration field"):
        WorkflowDefinition.model_validate({
            "nodes": [_node("action.set", {"value": "ok", "mystery": True})],
            "connections": [],
        })


def test_workflow_mapping_requires_a_connected_input_and_valid_json_pointer() -> None:
    disconnected = _node("action.set", {"value": "{{input#/name}}"})
    with pytest.raises(ValueError, match="connected previous step"):
        validate_workflow_graph([disconnected], [])

    trigger = _node("trigger.manual")
    malformed = _node("action.set", {"value": "{{input#/name~2value}}"})
    with pytest.raises(ValueError, match="mapping reference"):
        validate_workflow_graph(
            [trigger, malformed],
            [{"source": trigger["id"], "target": malformed["id"]}],
        )


def test_workflow_mapping_rejects_non_allowlisted_target_fields() -> None:
    trigger = _node("trigger.manual")
    http = _node("action.http", {"host": "{{input#/host}}", "method": "GET", "path": "/items"})

    with pytest.raises(ValueError, match="does not support mapped input"):
        validate_workflow_graph(
            [trigger, http],
            [{"source": trigger["id"], "target": http["id"]}],
        )


def test_workflow_definition_rejects_bad_ports_duplicate_edges_cycles_and_unsupported_fan_in() -> None:
    trigger = _node("trigger.manual")
    first = _node("action.set", {"value": "a"})
    second = _node("action.slack.send_message", {"connection_record_id": "", "channel": "C0123456789", "text": "b"})
    trigger_id = trigger["id"]
    first_id = first["id"]
    second_id = second["id"]

    with pytest.raises(ValidationError, match="source handle"):
        WorkflowDefinition.model_validate({
            "nodes": [trigger, first],
            "connections": [{"source": trigger_id, "target": first_id, "source_handle": "missing"}],
        })

    with pytest.raises(ValidationError, match="duplicate connection"):
        WorkflowDefinition.model_validate({
            "nodes": [trigger, first],
            "connections": [
                {"source": trigger_id, "target": first_id},
                {"source": trigger_id, "target": first_id},
            ],
        })

    first_cycle_node = _node("action.set", {"value": "cycle-a"})
    second_cycle_node = _node("action.set", {"value": "cycle-b"})
    with pytest.raises(ValidationError, match="cycle"):
        WorkflowDefinition.model_validate({
            "nodes": [first_cycle_node, second_cycle_node],
            "connections": [
                {"source": first_cycle_node["id"], "target": second_cycle_node["id"]},
                {"source": second_cycle_node["id"], "target": first_cycle_node["id"]},
            ],
        })

    with pytest.raises(ValidationError, match="input port"):
        WorkflowDefinition.model_validate({
            "nodes": [trigger, first, second],
            "connections": [
                {"source": trigger_id, "target": first_id},
                {"source": trigger_id, "target": second_id},
                {"source": first_id, "target": second_id},
            ],
        })


def test_graph_completion_checks_branch_outputs_and_disconnected_nodes() -> None:
    branch_contracts = {
        "trigger.manual": {
            "input_ports": [],
            "output_ports": ["out"],
            "required_output_ports": [],
            "config_schema": {},
            "required_fields": [],
            "allow_multiple_inputs": False,
            "entrypoint": True,
        },
        "logic.branch.test": {
            "input_ports": ["in"],
            "output_ports": ["yes", "no"],
            "required_output_ports": ["yes", "no"],
            "config_schema": {},
            "required_fields": [],
            "allow_multiple_inputs": False,
            "entrypoint": False,
        },
        "action.set": {
            "input_ports": ["in"],
            "output_ports": ["out"],
            "required_output_ports": [],
            "config_schema": {"value": "string"},
            "required_fields": [],
            "allow_multiple_inputs": False,
            "entrypoint": False,
        },
    }
    trigger, branch, yes_node, no_node = (
        _node("trigger.manual"),
        _node("logic.branch.test"),
        _node("action.set", {"value": "yes"}),
        _node("action.set", {"value": "no"}),
    )
    edges = [
        {"source": trigger["id"], "target": branch["id"]},
        {"source": branch["id"], "target": yes_node["id"], "source_handle": "yes"},
        {"source": branch["id"], "target": no_node["id"], "source_handle": "no"},
    ]

    validate_workflow_graph([trigger, branch, yes_node, no_node], edges, contracts=branch_contracts, require_complete=True)

    with pytest.raises(ValueError, match="required branch output"):
        validate_workflow_graph([trigger, branch, yes_node, no_node], edges[:-1], contracts=branch_contracts, require_complete=True)

    with pytest.raises(ValueError, match="trigger|unconnected"):
        validate_workflow_graph([trigger, yes_node], [], contracts=branch_contracts, require_complete=True)


def test_graph_completion_enforces_declared_join_minimum_inputs() -> None:
    join_contracts = {
        "trigger.manual": {
            "input_ports": [],
            "output_ports": ["out"],
            "required_output_ports": [],
            "config_schema": {},
            "required_fields": [],
            "entrypoint": True,
        },
        "action.set": {
            "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
            "output_ports": ["out"],
            "required_output_ports": [],
            "config_schema": {"value": "string"},
            "required_fields": [],
            "entrypoint": False,
        },
        "logic.merge.test": {
            "input_ports": [{"name": "in", "data_type": "json", "min_connections": 2, "max_connections": None, "required": True}],
            "output_ports": ["out"],
            "required_output_ports": [],
            "config_schema": {},
            "required_fields": [],
            "allow_multiple_inputs": True,
            "entrypoint": False,
        },
    }
    trigger = _node("trigger.manual")
    first = _node("action.set", {"value": "first"})
    second = _node("action.set", {"value": "second"})
    merge = _node("logic.merge.test")
    nodes = [trigger, first, second, merge]
    edges = [
        {"source": trigger["id"], "target": first["id"]},
        {"source": trigger["id"], "target": second["id"]},
        {"source": first["id"], "target": merge["id"]},
        {"source": second["id"], "target": merge["id"]},
    ]

    validate_workflow_graph(nodes, edges, contracts=join_contracts, require_complete=True)

    with pytest.raises(ValueError, match="required input port"):
        validate_workflow_graph(nodes, edges[:-1], contracts=join_contracts, require_complete=True)


def test_workflow_definition_rejects_secret_like_values_and_oversized_graphs() -> None:
    with pytest.raises(ValidationError, match="Store credentials"):
        WorkflowDefinition.model_validate({
            "nodes": [_node("action.set", {"value": "sk-ar-v1-123456789012345678901234"})],
            "connections": [],
        })

    with pytest.raises(ValidationError, match="smaller than 64 KiB"):
        WorkflowDefinition.model_validate({
            "nodes": [_node("action.set", {"value": "x" * (64 * 1024)})],
            "connections": [],
        })


def test_authenticated_capability_route_is_required() -> None:
    async def request_capabilities() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get(f"/workflow/capabilities?workspace_id={uuid4()}")

    response = asyncio.run(request_capabilities())
    assert response.status_code == 401


def test_workspace_capability_route_omits_account_identifiers(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.router as api_router

    workspace_id = uuid4()

    async def fake_capabilities(context: AuthContext, requested_workspace_id: object) -> dict[str, object]:
        assert requested_workspace_id == workspace_id
        return build_node_capabilities([], set(), catalog_available=True)

    monkeypatch.setattr(api_router, "list_workspace_node_capabilities", fake_capabilities)
    result = asyncio.run(api_router.get_workflow_capabilities(
        workspace_id,
        AuthContext(access_token="safe-test", user={"id": str(uuid4())}),
    ))

    assert result["nodes"]
    assert "connection_record_id" not in str(result)
    edit_fields = next(node for node in result["nodes"] if node["type"] == "action.set")
    assert edit_fields["allow_multiple_inputs"] is True
    assert edit_fields["join_semantics"] == "wait_for_all_parent_outputs"
