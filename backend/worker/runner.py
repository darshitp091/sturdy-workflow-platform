import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

MAX_INPUT_BYTES = 4 * 1024 * 1024
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
MAX_PROVIDER_RESPONSE_BYTES = 1024 * 1024

PROVIDER_OPERATIONS = {
    "action.google_sheets.append_row": {
        "provider": "google-sheet",
        "operation": "append_row",
        "title": "Append row",
    },
    "action.slack.send_message": {
        "provider": "slack",
        "operation": "send_message",
        "title": "Send message",
    },
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_provider_config(node_type: str, config: dict[str, Any]) -> dict[str, str]:
    operation = PROVIDER_OPERATIONS.get(node_type)
    if operation is None:
        raise ValueError("Provider operation is not enabled in this execution build.")
    if not isinstance(config, dict):
        raise ValueError("Provider operation settings must be an object.")

    allowed_keys = {"label", "connection_record_id"}
    if node_type == "action.google_sheets.append_row":
        allowed_keys.update({"spreadsheet_id", "range", "values"})
    else:
        allowed_keys.update({"channel", "text"})
    if set(config) - allowed_keys:
        raise ValueError("Provider operation settings contain unsupported fields.")

    connection_record_id = config.get("connection_record_id")
    try:
        UUID(connection_record_id)
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("Select a connected account before running this operation.") from error

    if node_type == "action.google_sheets.append_row":
        spreadsheet_id = config.get("spreadsheet_id")
        sheet_range = config.get("range")
        values = config.get("values")
        if not isinstance(spreadsheet_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", spreadsheet_id):
            raise ValueError("Enter a valid Google spreadsheet ID.")
        if not isinstance(sheet_range, str) or not re.fullmatch(r"[A-Za-z0-9_ !:$'.,-]{1,200}", sheet_range):
            raise ValueError("Enter a valid Google Sheets range, such as Sheet1!A1.")
        if not isinstance(values, list) or not values or len(values) > 100:
            raise ValueError("Add between 1 and 100 cell values for the new row.")
        if any(
            not isinstance(value, (str, int, float, bool, type(None)))
            or isinstance(value, float) and not math.isfinite(value)
            or isinstance(value, str) and len(value) > 10000
            for value in values
        ):
            raise ValueError("Google Sheets row values must be short JSON scalar values.")
    else:
        channel = config.get("channel")
        text = config.get("text")
        if not isinstance(channel, str) or not re.fullmatch(r"[A-Z0-9]{2,80}", channel):
            raise ValueError("Enter a Slack channel or conversation ID.")
        if not isinstance(text, str) or not text.strip() or len(text) > 10000:
            raise ValueError("Enter a Slack message with 1 to 10,000 characters.")

    return operation


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request: Any, file: Any, code: int, message: str, headers: Any, new_url: str) -> None:
        return None


def _call_egress_proxy(
    node_id: str,
    node_type: str,
    config: dict[str, Any],
) -> Any:
    proxy_url = os.environ.get("STURDY_EGRESS_PROXY_URL", "")
    grant = os.environ.get("STURDY_EGRESS_GRANT", "")
    parsed_proxy_url = urlsplit(proxy_url)
    if (
        parsed_proxy_url.scheme != "http"
        or parsed_proxy_url.hostname != "sturdy-egress-proxy"
        or parsed_proxy_url.port != 8080
        or parsed_proxy_url.path not in {"", "/"}
        or parsed_proxy_url.query
        or parsed_proxy_url.fragment
        or not grant
    ):
        raise ValueError("The restricted provider proxy is not configured for this execution.")

    payload = json.dumps({
        "node_id": node_id,
        "node_type": node_type,
        "config": config,
    }, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(
        f"{proxy_url.rstrip('/')}/v1/operations",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "X-Sturdy-Execution-Grant": grant,
        },
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())
    try:
        with opener.open(request, timeout=20) as response:
            result_bytes = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise ValueError(f"The provider proxy rejected the operation (HTTP {error.code}).") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ValueError("The restricted provider proxy could not complete the operation.") from error

    if len(result_bytes) > MAX_PROVIDER_RESPONSE_BYTES:
        raise ValueError("Provider response exceeds the sandbox output limit.")
    try:
        result = json.loads(result_bytes)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("The provider proxy returned an invalid response.") from error
    if not isinstance(result, dict) or "output" not in result:
        raise ValueError("The provider proxy returned an invalid response.")
    return result["output"]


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


def run_workflow(
    definition: dict[str, Any],
    trigger_payload: Any,
    single_step: dict[str, Any] | None = None,
) -> dict[str, Any]:
    input_size = len(json.dumps({"definition": definition, "trigger_payload": trigger_payload, "single_step": single_step}).encode("utf-8"))
    if input_size > MAX_INPUT_BYTES:
        raise ValueError("Workflow input exceeds the sandbox limit.")

    ordered = _ordered_nodes(definition)
    edges = definition.get("connections", [])
    incoming: dict[str, list[str]] = {node["id"]: [] for node in ordered}
    outgoing: dict[str, list[str]] = {node["id"]: [] for node in ordered}
    for edge in edges:
        incoming[edge["target"]].append(edge["source"])
        outgoing[edge["source"]].append(edge["target"])

    if single_step is not None:
        if (
            not isinstance(single_step, dict)
            or set(single_step) != {"node_id", "input"}
            or len(ordered) != 1
            or ordered[0]["id"] != single_step.get("node_id")
            or ordered[0].get("type") not in {"action.set", *PROVIDER_OPERATIONS}
        ):
            raise ValueError("The requested workflow step cannot be replayed.")
    else:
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
        if single_step is not None:
            step_input = single_step["input"]
        elif not parents:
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
            elif node_type in PROVIDER_OPERATIONS:
                validate_provider_config(node_type, config)
                output = _call_egress_proxy(node["id"], node_type, config)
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
        result = run_workflow(request["definition"], request.get("trigger_payload", {}), request.get("single_step"))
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