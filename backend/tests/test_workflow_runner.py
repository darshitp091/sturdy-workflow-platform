import pytest

from worker.runner import run_workflow


def test_single_step_replay_runs_only_the_saved_action_with_its_recorded_input() -> None:
    result = run_workflow(
        {
            "nodes": [{"id": "step-a", "type": "action.set", "config": {"value": "replayed"}}],
            "connections": [],
        },
        {},
        {"node_id": "step-a", "input": {"lead": "example"}},
    )

    assert result["status"] == "succeeded"
    assert len(result["steps"]) == 1
    assert result["steps"][0]["node_id"] == "step-a"
    assert result["steps"][0]["input"] == {"lead": "example"}
    assert result["steps"][0]["output"] == {"value": "replayed"}


def test_single_step_replay_rejects_triggers_and_multi_node_definitions() -> None:
    trigger = {"nodes": [{"id": "step-a", "type": "trigger.manual", "config": {}}], "connections": []}
    multi_node = {
        "nodes": [
            {"id": "step-a", "type": "action.set", "config": {}},
            {"id": "step-b", "type": "action.set", "config": {}},
        ],
        "connections": [{"source": "step-a", "target": "step-b"}],
    }
    request = {"node_id": "step-a", "input": {}}

    with pytest.raises(ValueError, match="cannot be replayed"):
        run_workflow(trigger, {}, request)
    with pytest.raises(ValueError, match="cannot be replayed"):
        run_workflow(multi_node, {}, request)


def test_workflow_runs_filter_sort_limit_and_rename_fields_in_order() -> None:
    nodes = [
        {"id": "trigger", "type": "trigger.manual", "config": {}},
        {"id": "filter", "type": "logic.filter", "config": {"field": "status", "operator": "equals", "value": "ready"}},
        {"id": "sort", "type": "data.sort", "config": {"field": "score", "direction": "desc"}},
        {"id": "limit", "type": "data.limit", "config": {"limit": 2}},
        {"id": "rename", "type": "data.rename_fields", "config": {"source_field": "name", "target_field": "person"}},
    ]
    connections = [
        {"source": nodes[index]["id"], "target": nodes[index + 1]["id"]}
        for index in range(len(nodes) - 1)
    ]

    result = run_workflow(
        {"nodes": nodes, "connections": connections},
        [
            {"name": "Ada", "status": "ready", "score": 5},
            {"name": "Lin", "status": "ready", "score": 7},
            {"name": "Mira", "status": "paused", "score": 100},
            {"name": "Zoe", "status": "ready", "score": 9},
        ],
    )

    assert result["status"] == "succeeded"
    assert result["outputs"]["rename"] == [
        {"person": "Zoe", "status": "ready", "score": 9},
        {"person": "Lin", "status": "ready", "score": 7},
    ]
    assert [step["status"] for step in result["steps"]] == ["succeeded"] * 5


def test_workflow_data_nodes_reject_invalid_configs_and_input_shapes() -> None:
    invalid_operator = run_workflow(
        {
            "nodes": [{"id": "filter", "type": "logic.filter", "config": {
                "field": "status", "operator": "regex", "value": "ready",
            }}],
            "connections": [],
        },
        [{"status": "ready"}],
        {"node_id": "filter", "input": [{"status": "ready"}]},
    )
    invalid_input = run_workflow(
        {
            "nodes": [{"id": "limit", "type": "data.limit", "config": {"limit": 2}}],
            "connections": [],
        },
        {},
        {"node_id": "limit", "input": {"items": [1, 2]}},
    )

    assert invalid_operator["status"] == "failed"
    assert "operator" in invalid_operator["steps"][0]["error"]["message"].lower()
    assert invalid_input["status"] == "failed"
    assert "list" in invalid_input["steps"][0]["error"]["message"].lower()


def test_data_limit_supports_single_step_replay() -> None:
    result = run_workflow(
        {"nodes": [{"id": "limit", "type": "data.limit", "config": {"limit": 1}}], "connections": []},
        {},
        {"node_id": "limit", "input": ["first", "second"]},
    )

    assert result["status"] == "succeeded"
    assert result["steps"][0]["output"] == ["first"]


def test_filter_contains_and_field_presence_operators() -> None:
    emails = [
        {"email": "ada@example.test"},
        {"email": "lin@example.test"},
        {"name": "Mira"},
    ]
    contains_result = run_workflow(
        {
            "nodes": [{"id": "filter", "type": "logic.filter", "config": {
                "field": "email", "operator": "contains", "value": "ada@",
            }}],
            "connections": [],
        },
        {},
        {"node_id": "filter", "input": emails},
    )
    missing_result = run_workflow(
        {
            "nodes": [{"id": "filter", "type": "logic.filter", "config": {
                "field": "email", "operator": "not_exists",
            }}],
            "connections": [],
        },
        {},
        {"node_id": "filter", "input": emails},
    )

    assert contains_result["status"] == "succeeded"
    assert contains_result["steps"][0]["output"] == [{"email": "ada@example.test"}]
    assert missing_result["status"] == "succeeded"
    assert missing_result["steps"][0]["output"] == [{"name": "Mira"}]


def test_sort_rejects_mixed_value_types_and_rename_never_overwrites() -> None:
    mixed_sort = run_workflow(
        {"nodes": [{"id": "sort", "type": "data.sort", "config": {"field": "score", "direction": "asc"}}], "connections": []},
        {},
        {"node_id": "sort", "input": [{"score": 1}, {"score": "2"}]},
    )
    overwrite = run_workflow(
        {"nodes": [{"id": "rename", "type": "data.rename_fields", "config": {
            "source_field": "name", "target_field": "person",
        }}], "connections": []},
        {},
        {"node_id": "rename", "input": [{"name": "Ada", "person": "Existing"}]},
    )

    assert mixed_sort["status"] == "failed"
    assert "same data type" in mixed_sort["steps"][0]["error"]["message"].lower()
    assert overwrite["status"] == "failed"
    assert "overwrite" in overwrite["steps"][0]["error"]["message"].lower()