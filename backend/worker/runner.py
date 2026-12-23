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
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "spreadsheet_id", "range", "values"],
        "ai_config_fields": ["values"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "spreadsheet_id": {"type": "string", "required": True, "max_length": 200},
            "range": {"type": "string", "required": True, "max_length": 200},
            "values": {"type": "scalar_array", "required": True, "max_items": 100},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.slack.send_message": {
        "provider": "slack",
        "operation": "send_message",
        "title": "Send message",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "channel", "text"],
        "ai_config_fields": ["text"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "channel": {"type": "string", "required": True, "max_length": 80},
            "text": {"type": "string", "required": True, "max_length": 10000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
}
DATA_OPERATIONS = {
    "logic.filter": "Filter items",
    "data.sort": "Sort items",
    "data.limit": "Limit items",
    "data.rename_fields": "Rename a field",
}
DATA_OPERATION_FIELDS = {
    "logic.filter": {"field", "operator", "value"},
    "data.sort": {"field", "direction"},
    "data.limit": {"limit"},
    "data.rename_fields": {"source_field", "target_field"},
}
FILTER_OPERATORS = {"equals", "not_equals", "contains", "exists", "not_exists"}
REPLAYABLE_NODE_TYPES = {"action.set", *PROVIDER_OPERATIONS, *DATA_OPERATIONS}
WORKFLOW_NODE_TYPES = {"trigger.manual", *REPLAYABLE_NODE_TYPES}

CORE_OPERATIONS = {
    "trigger.manual": {
        "provider": None,
        "operation": "manual",
        "title": "Manual Trigger",
        "input_ports": [],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": [],
        "ai_config_fields": [],
        "config_schema": {"label": {"type": "string", "required": False, "max_length": 120}},
        "allow_multiple_inputs": False,
        "entrypoint": True,
    },
    "action.set": {
        "provider": None,
        "operation": "set_value",
        "title": "Edit Fields",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": [],
        "ai_config_fields": ["value"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "value": {"type": "json", "required": False},
        },
        "allow_multiple_inputs": True,
        "join_semantics": "wait_for_all_parent_outputs",
        "entrypoint": False,
    },
    "logic.filter": {
        "provider": None,
        "operation": "filter",
        "title": "Filter items",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["field", "operator"],
        "ai_config_fields": ["field", "operator", "value"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "field": {"type": "string", "required": True, "max_length": 120},
            "operator": {"type": "string", "required": True, "enum": sorted(FILTER_OPERATORS)},
            "value": {"type": "string", "required": False, "max_length": 2000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "data.sort": {
        "provider": None,
        "operation": "sort",
        "title": "Sort items",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["field", "direction"],
        "ai_config_fields": ["field", "direction"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "field": {"type": "string", "required": True, "max_length": 120},
            "direction": {"type": "string", "required": True, "enum": ["asc", "desc"]},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "data.limit": {
        "provider": None,
        "operation": "limit",
        "title": "Limit items",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["limit"],
        "ai_config_fields": ["limit"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "limit": {"type": "integer", "required": True, "minimum": 0, "maximum": 1000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "data.rename_fields": {
        "provider": None,
        "operation": "rename_field",
        "title": "Rename a field",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["source_field", "target_field"],
        "ai_config_fields": ["source_field", "target_field"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "source_field": {"type": "string", "required": True, "max_length": 120},
            "target_field": {"type": "string", "required": True, "max_length": 120},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
}

NODE_CONTRACTS = {**CORE_OPERATIONS, **PROVIDER_OPERATIONS}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_provider_config(node_type: str, config: dict[str, Any]) -> dict[str, str]:
    operation = PROVIDER_OPERATIONS.get(node_type)
    if operation is None:
        raise ValueError("Provider operation is not enabled in this execution build.")
    if isinstance(config, dict) and set(config) - set(operation["config_schema"]):
        raise ValueError("Provider operation settings contain unsupported fields.")
    validate_node_config(node_type, config, require_required=True)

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


def validate_node_config(node_type: str, config: Any, *, require_required: bool = False) -> None:
    contract = NODE_CONTRACTS.get(node_type)
    if contract is None:
        raise ValueError("Node type is not registered for execution.")
    if not isinstance(config, dict):
        raise ValueError("Node settings must be an object.")

    config_schema = contract["config_schema"]
    unexpected = set(config) - set(config_schema)
    if unexpected:
        raise ValueError("Node settings contain an unsupported configuration field.")
    if require_required:
        missing = set(contract["required_fields"]) - set(config)
        if missing:
            raise ValueError("Node settings are missing required fields.")

    for key, value in config.items():
        field = config_schema[key]
        field_type = field["type"]
        if field_type == "string" and not isinstance(value, str):
            raise ValueError(f"Node setting '{key}' must be text.")
        if field_type == "string" and field.get("enum") and value not in field["enum"]:
            raise ValueError(f"Node setting '{key}' must be one of the supported options.")
        if field_type == "integer":
            if type(value) is not int:
                raise ValueError(f"Node setting '{key}' must be a whole number.")
            if value < field.get("minimum", value) or value > field.get("maximum", value):
                raise ValueError(f"Node setting '{key}' is outside the supported range.")
        if field_type == "uuid":
            if value == "" and not require_required:
                continue
            try:
                UUID(value)
            except (ValueError, TypeError, AttributeError) as error:
                raise ValueError(f"Node setting '{key}' must be a valid reference.") from error
        if field_type == "scalar_array":
            if not isinstance(value, list) or not value or len(value) > field.get("max_items", 100):
                raise ValueError(f"Node setting '{key}' must be a non-empty list of values.")
            if any(
                not isinstance(item, (str, int, float, bool, type(None)))
                or isinstance(item, float) and not math.isfinite(item)
                or isinstance(item, str) and len(item) > 10000
                for item in value
            ):
                raise ValueError(f"Node setting '{key}' contains an invalid value.")
        if field_type == "json":
            try:
                json.dumps(value, allow_nan=False)
            except (TypeError, ValueError) as error:
                raise ValueError(f"Node setting '{key}' must be valid JSON data.") from error
        maximum = field.get("max_length")
        if maximum is not None and isinstance(value, str) and len(value) > maximum:
            raise ValueError(f"Node setting '{key}' is too long.")
    if node_type in DATA_OPERATIONS:
        validate_data_config(node_type, config)


def validate_data_config(node_type: str, config: dict[str, Any]) -> dict[str, Any]:
    fields = DATA_OPERATION_FIELDS.get(node_type)
    if fields is None:
        raise ValueError("Data operation is not enabled in this execution build.")
    if not isinstance(config, dict):
        raise ValueError("Data operation settings must be an object.")
    if set(config) - (fields | {"label"}):
        raise ValueError("Data operation settings contain unsupported fields.")
    label = config.get("label")
    if label is not None and (not isinstance(label, str) or len(label) > 120):
        raise ValueError("Data operation step name must be at most 120 characters.")

    validated: dict[str, Any] = {}
    if label is not None:
        validated["label"] = label
    if node_type == "logic.filter":
        field = config.get("field")
        operator = config.get("operator")
        if not isinstance(field, str) or not field.strip() or len(field) > 120:
            raise ValueError("Enter a field name to filter.")
        if not isinstance(operator, str) or operator not in FILTER_OPERATORS:
            raise ValueError("Choose a supported filter operator.")
        validated.update({"field": field.strip(), "operator": operator})
        if operator in {"equals", "not_equals", "contains"}:
            value = config.get("value")
            if not isinstance(value, str) or len(value) > 2000:
                raise ValueError("Filter values must be text no longer than 2,000 characters.")
            validated["value"] = value
        elif "value" in config:
            raise ValueError("This filter operator does not accept a value.")
    elif node_type == "data.sort":
        field = config.get("field")
        direction = config.get("direction", "asc")
        if not isinstance(field, str) or not field.strip() or len(field) > 120:
            raise ValueError("Enter a field name to sort by.")
        if not isinstance(direction, str) or direction not in {"asc", "desc"}:
            raise ValueError("Choose ascending or descending sort order.")
        validated.update({"field": field.strip(), "direction": direction})
    elif node_type == "data.limit":
        limit = config.get("limit")
        if type(limit) is not int or not 0 <= limit <= 1000:
            raise ValueError("The item limit must be a whole number from 0 to 1,000.")
        validated["limit"] = limit
    else:
        source_field = config.get("source_field")
        target_field = config.get("target_field")
        if not isinstance(source_field, str) or not source_field.strip() or len(source_field) > 120:
            raise ValueError("Enter the current field name.")
        if not isinstance(target_field, str) or not target_field.strip() or len(target_field) > 120:
            raise ValueError("Enter the new field name.")
        if source_field.strip() == target_field.strip():
            raise ValueError("The current and new field names must be different.")
        validated.update({"source_field": source_field.strip(), "target_field": target_field.strip()})
    return validated


def _is_finite_number(value: Any) -> bool:
    return type(value) is int or type(value) is float and math.isfinite(value)


def _filter_text(value: Any) -> str | None:
    if value is None:
        return "null"
    if isinstance(value, str):
        return value
    if type(value) is bool:
        return "true" if value else "false"
    if _is_finite_number(value):
        return json.dumps(value, separators=(",", ":"))
    return None


def _filter_items(items: Any, config: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ValueError("Filter items requires a list of records.")
    if any(not isinstance(item, dict) for item in items):
        raise ValueError("Filter items requires every list entry to be an object.")
    field = config["field"]
    operator = config["operator"]
    expected = config.get("value")
    filtered: list[dict[str, Any]] = []
    for item in items:
        exists = field in item
        actual = item.get(field)
        if operator == "exists":
            matches = exists
        elif operator == "not_exists":
            matches = not exists
        elif not exists:
            matches = operator == "not_equals"
        elif operator == "contains":
            matches = isinstance(actual, str) and expected in actual
        elif operator == "equals":
            matches = _filter_text(actual) == expected
        else:
            matches = _filter_text(actual) != expected
        if matches:
            filtered.append(item)
    return filtered


def _sort_items(items: Any, config: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ValueError("Sort items requires a list of records.")
    if any(not isinstance(item, dict) for item in items):
        raise ValueError("Sort items requires every list entry to be an object.")

    field = config["field"]
    present: list[tuple[dict[str, Any], Any]] = []
    missing: list[dict[str, Any]] = []
    value_type: str | None = None
    for item in items:
        value = item.get(field)
        if field not in item or value is None:
            missing.append(item)
            continue
        if type(value) is bool:
            current_type = "boolean"
        elif _is_finite_number(value):
            current_type = "number"
        elif isinstance(value, str):
            current_type = "text"
        else:
            raise ValueError("Sort values must be text, numbers, or booleans.")
        if value_type is not None and current_type != value_type:
            raise ValueError("Sort values must use the same data type.")
        value_type = current_type
        present.append((item, value))

    def sort_key(entry: tuple[dict[str, Any], Any]) -> Any:
        value = entry[1]
        if value_type == "text":
            return value.casefold()
        return value

    present.sort(key=sort_key, reverse=config["direction"] == "desc")
    return [item for item, _ in present] + missing


def _rename_fields(value: Any, config: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        items = [value]
        return_list = False
    elif isinstance(value, list):
        items = value
        return_list = True
    else:
        raise ValueError("Rename a field requires an object or a list of objects.")
    if any(not isinstance(item, dict) for item in items):
        raise ValueError("Rename a field requires every list entry to be an object.")

    source_field = config["source_field"]
    target_field = config["target_field"]
    renamed: list[dict[str, Any]] = []
    for item in items:
        if source_field not in item:
            renamed.append(item)
            continue
        if target_field in item:
            raise ValueError("The new field name already exists and would overwrite data.")
        result = {key: item_value for key, item_value in item.items() if key != source_field}
        result[target_field] = item[source_field]
        renamed.append(result)
    return renamed if return_list else renamed[0]


def run_data_operation(node_type: str, config: dict[str, Any], input_value: Any) -> Any:
    validated = validate_data_config(node_type, config)
    if node_type == "logic.filter":
        return _filter_items(input_value, validated)
    if node_type == "data.sort":
        return _sort_items(input_value, validated)
    if node_type == "data.limit":
        if not isinstance(input_value, list):
            raise ValueError("Limit items requires a list.")
        return input_value[:validated["limit"]]
    return _rename_fields(input_value, validated)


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


def _handle_manual_trigger(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    return step_input


def _handle_set_value(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    return {"value": config.get("value")}


def _handle_provider_operation(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    validate_provider_config(node_type, config)
    return _call_egress_proxy(node_id, node_type, config)


def _handle_data_operation(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    return run_data_operation(node_type, config, step_input)


NODE_HANDLERS = {
    "trigger.manual": _handle_manual_trigger,
    "action.set": _handle_set_value,
    **{node_type: _handle_provider_operation for node_type in PROVIDER_OPERATIONS},
    **{node_type: _handle_data_operation for node_type in DATA_OPERATIONS},
}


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
            or ordered[0].get("type") not in set(NODE_HANDLERS) - {"trigger.manual"}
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
            validate_node_config(node_type, config, require_required=True)
            handler = NODE_HANDLERS.get(node_type)
            if handler is None:
                raise ValueError(f"Node type '{node_type}' is not enabled in this execution build.")
            output = handler(node["id"], node_type, config, step_input)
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