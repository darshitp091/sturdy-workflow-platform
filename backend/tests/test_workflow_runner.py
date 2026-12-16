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