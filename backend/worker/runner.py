import json
import sys
from datetime import datetime, timezone
from typing import Any

MAX_INPUT_BYTES = 4 * 1024 * 1024
MAX_OUTPUT_BYTES = 4 * 1024 * 1024


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ordered_nodes(definition: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = definition.get("nodes", [])
    connections = definition.get("connections", [])
    by_id = {node["id"]: node for node in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("Node IDs must be unique.")

    outgoing: dict[str, list[str]] = {node_id: [] for node_id in by_id}
    incoming: dict[str, int] = {node_id: 0 for node_id in by_id}
    for edge in connections:
        source = edge["source"]
        target = edge["target"]
        if source not in by_id or target not in by_id:
            raise ValueError("Every connection must reference an existing node.")
        outgoing[source].append(target)
        incoming[target] += 1

    ready = [node["id"] for node in nodes if incoming[node["id"]] == 0]
    ordered: list[dict[str, Any]] = []
    while ready:
        node_id = ready.pop(0)
        ordered.append(by_id[node_id])
        for target in outgoing[node_id]:
            incoming[target] -= 1
            if incoming[target] == 0:
                ready.append(target)

    if len(ordered) != len(nodes):
        raise ValueError("Workflow connections contain a cycle.")
    return ordered


def run_workflow(definition: dict[str, Any], trigger_payload: dict[str, Any]) -> dict[str, Any]:
    input_size = len(json.dumps({"definition": definition, "trigger_payload": trigger_payload}).encode("utf-8"))
    if input_size > MAX_INPUT_BYTES:
        raise ValueError("Workflow input exceeds the sandbox limit.")

    ordered = _ordered_nodes(definition)
    edges = definition.get("connections", [])
    incoming: dict[str, list[str]] = {node["id"]: [] for node in ordered}
    outgoing: dict[str, list[str]] = {node["id"]: [] for node in ordered}
    for edge in edges:
        incoming[edge["target"]].append(edge["source"])
        outgoing[edge["source"]].append(edge["target"])

    manual_triggers = [node["id"] for node in ordered if node["type"] == "trigger.manual"]
    if len(manual_triggers) != 1 or incoming[manual_triggers[0]]:
        raise ValueError("A workflow run needs one manual trigger at its start.")
    reachable = {manual_triggers[0]}
    pending = [manual_triggers[0]]
    while pending:
        for target in outgoing[pending.pop(0)]:
            if target not in reachable:
                reachable.add(target)
                pending.append(target)
    if len(reachable) != len(ordered):
        raise ValueError("Every workflow node must be connected to the manual trigger.")

    outputs: dict[str, Any] = {}
    steps: list[dict[str, Any]] = []
    saw_manual_trigger = False
    execution_status = "succeeded"

    for node in ordered:
        started_at = _now()
        parents = incoming[node["id"]]
        if not parents:
            step_input: Any = trigger_payload
        elif len(parents) == 1:
            step_input = outputs[parents[0]]
        else:
            step_input = {parent: outputs[parent] for parent in parents}

        try:
            node_type = node["type"]
            config = node.get("config", {})
            if node_type == "trigger.manual":
                saw_manual_trigger = True
                output = trigger_payload
            elif node_type == "action.set":
                output = {"value": config.get("value")}
            else:
                raise ValueError(f"Node type '{node_type}' is not enabled in this execution build.")
            outputs[node["id"]] = output
            steps.append({
                "node_id": node["id"],
                "status": "succeeded",
                "input": step_input,
                "output": output,
                "error": None,
                "started_at": started_at,
                "finished_at": _now(),
            })
        except (KeyError, TypeError, ValueError) as error:
            steps.append({
                "node_id": node["id"],
                "status": "failed",
                "input": step_input,
                "output": None,
                "error": {"field": "type", "message": str(error)},
                "started_at": started_at,
                "finished_at": _now(),
            })
            execution_status = "failed"
            break

    result = {"status": execution_status, "steps": steps, "outputs": outputs}
    if len(json.dumps(result).encode("utf-8")) > MAX_OUTPUT_BYTES:
        raise ValueError("Workflow output exceeds the sandbox limit.")
    return result


def main() -> int:
    raw_input = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
    if len(raw_input) > MAX_INPUT_BYTES:
        sys.stderr.write("Sandbox input exceeds the configured limit.\n")
        return 2
    try:
        request = json.loads(raw_input)
        result = run_workflow(request["definition"], request.get("trigger_payload", {}))
        serialized = json.dumps(result, separators=(",", ":")).encode("utf-8")
        if len(serialized) > MAX_OUTPUT_BYTES:
            sys.stderr.write("Sandbox output exceeds the configured limit.\n")
            return 2
        sys.stdout.buffer.write(serialized)
        return 0
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        sys.stderr.write(f"Sandbox could not run the workflow: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())