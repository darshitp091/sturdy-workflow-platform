from collections import defaultdict, deque
from typing import Any, Iterable

from worker.runner import AI_NODE_TYPES, DATA_MAPPING_FIELDS, HTTP_NODE_TYPES, NODE_CONTRACTS, NODE_HANDLERS, NODE_OUTPUT_DESCRIPTIONS, has_node_input_mappings, validate_node_config


def _port_metadata(ports: Iterable[Any]) -> dict[str, dict[str, Any]]:
    result = {}
    for port in ports:
        if isinstance(port, str):
            result[port] = {"name": port, "data_type": "any"}
        elif isinstance(port, dict) and isinstance(port.get("name"), str):
            result[port["name"]] = port
    return result


def _port_handle(handle: str | None, ports: dict[str, dict[str, Any]], direction: str) -> str:
    if handle is None:
        if len(ports) == 1:
            return next(iter(ports))
        if not ports:
            raise ValueError(f"This node has no {direction} port.")
        raise ValueError(f"A {direction} handle is required for this node.")
    if handle not in ports:
        raise ValueError(f"The connection uses an unsupported {direction} handle.")
    return handle


def validate_workflow_graph(
    nodes: Iterable[Any],
    connections: Iterable[Any],
    *,
    contracts: dict[str, dict[str, Any]] | None = None,
    require_complete: bool = False,
    require_config: bool = False,
) -> None:
    registered_contracts = contracts if contracts is not None else NODE_CONTRACTS
    node_list = list(nodes)
    edge_list = list(connections)
    nodes_by_id: dict[str, Any] = {}

    for node in node_list:
        node_id = str(node.id if hasattr(node, "id") else node.get("id", ""))
        node_type = node.type if hasattr(node, "type") else node.get("type")
        config = node.config if hasattr(node, "config") else node.get("config", {})
        if not node_id or node_id in nodes_by_id:
            raise ValueError("Node IDs must be unique.")
        contract = registered_contracts.get(node_type)
        if contract is None:
            raise ValueError(f"Node type '{node_type}' is not registered for execution.")
        if contracts is None:
            validate_node_config(node_type, config, require_required=require_config)
        else:
            _validate_custom_config(node_type, config, contract, require_config)
        nodes_by_id[node_id] = {"id": node_id, "type": node_type, "contract": contract, "config": config}

    if len(edge_list) > 500:
        raise ValueError("Workflows may contain no more than 500 connections.")

    outgoing: dict[str, list[str]] = {node_id: [] for node_id in nodes_by_id}
    incoming: dict[str, list[str]] = {node_id: [] for node_id in nodes_by_id}
    outgoing_counts: dict[tuple[str, str], int] = defaultdict(int)
    incoming_counts: dict[tuple[str, str], int] = defaultdict(int)
    edge_signatures: set[tuple[str, str, str, str]] = set()

    for edge in edge_list:
        source = str(edge.source if hasattr(edge, "source") else edge.get("source", ""))
        target = str(edge.target if hasattr(edge, "target") else edge.get("target", ""))
        source_handle = edge.source_handle if hasattr(edge, "source_handle") else edge.get("source_handle")
        target_handle = edge.target_handle if hasattr(edge, "target_handle") else edge.get("target_handle")
        if source not in nodes_by_id or target not in nodes_by_id:
            raise ValueError("Every connection must reference an existing node.")
        if source == target:
            raise ValueError("Workflow connections cannot loop directly to the same node.")

        source_contract = nodes_by_id[source]["contract"]
        target_contract = nodes_by_id[target]["contract"]
        source_ports = _port_metadata(source_contract.get("output_ports", []))
        target_ports = _port_metadata(target_contract.get("input_ports", []))
        resolved_source = _port_handle(source_handle, source_ports, "source")
        resolved_target = _port_handle(target_handle, target_ports, "target")
        signature = (source, target, resolved_source, resolved_target)
        if signature in edge_signatures:
            raise ValueError("Workflow contains a duplicate connection.")
        edge_signatures.add(signature)

        source_type = source_ports[resolved_source].get("data_type", "any")
        target_type = target_ports[resolved_target].get("data_type", "any")
        if source_type != "any" and target_type != "any" and source_type != target_type:
            raise ValueError("Connection data types do not match.")

        outgoing_counts[(source, resolved_source)] += 1
        incoming_counts[(target, resolved_target)] += 1
        source_maximum = source_ports[resolved_source].get("max_connections")
        target_maximum = target_ports[resolved_target].get("max_connections", 1)
        if source_maximum is not None and outgoing_counts[(source, resolved_source)] > source_maximum:
            raise ValueError("A source port has too many connections.")
        if target_contract.get("allow_multiple_inputs") is not True and target_maximum is not None:
            if incoming_counts[(target, resolved_target)] > target_maximum:
                raise ValueError("A target input port has too many connections.")

        outgoing[source].append(target)
        incoming[target].append(source)

    indegree = {node_id: len(parents) for node_id, parents in incoming.items()}
    ready = deque(node_id for node_id, count in indegree.items() if count == 0)
    visited = 0
    while ready:
        node_id = ready.popleft()
        visited += 1
        for target in outgoing[node_id]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    if visited != len(nodes_by_id):
        raise ValueError("Workflow connections contain a cycle.")

    for node_id, node in nodes_by_id.items():
        if has_node_input_mappings(node["type"], node["config"]) and len(incoming[node_id]) != 1:
            raise ValueError("A mapped input reference requires one connected previous step.")

    if not require_complete:
        return
    if not nodes_by_id:
        raise ValueError("A complete workflow must contain at least one node.")

    for node_id, node in nodes_by_id.items():
        contract = node["contract"]
        input_ports = _port_metadata(contract.get("input_ports", []))
        for input_name, port in input_ports.items():
            minimum = port.get("min_connections", 1 if port.get("required") is True else 0)
            if incoming_counts[(node_id, input_name)] < minimum:
                raise ValueError("A required input port is missing a connection.")
        output_ports = _port_metadata(contract.get("output_ports", []))
        for output_name in contract.get("required_output_ports", []):
            if output_name not in output_ports or outgoing_counts[(node_id, output_name)] == 0:
                raise ValueError("Every required branch output must have a connection.")

    roots = [node_id for node_id, parents in incoming.items() if not parents]
    entrypoints = [node_id for node_id in roots if nodes_by_id[node_id]["contract"].get("entrypoint") is True]
    if len(entrypoints) != 1:
        raise ValueError("A complete workflow needs exactly one connected trigger at its start.")
    if len(roots) != 1:
        raise ValueError("A complete workflow cannot contain unconnected nodes.")

    reachable = set(entrypoints)
    pending = deque(entrypoints)
    while pending:
        for target in outgoing[pending.popleft()]:
            if target not in reachable:
                reachable.add(target)
                pending.append(target)
    if len(reachable) != len(nodes_by_id):
        raise ValueError("A complete workflow cannot contain unconnected nodes.")

def _validate_custom_config(node_type: str, config: Any, contract: dict[str, Any], require_config: bool) -> None:
    if not isinstance(config, dict):
        raise ValueError("Node settings must be an object.")
    schema = contract.get("config_schema", {})
    if set(config) - set(schema):
        raise ValueError(f"Node type '{node_type}' contains an unsupported configuration field.")
    if require_config and set(contract.get("required_fields", [])) - set(config):
        raise ValueError(f"Node type '{node_type}' is missing required configuration fields.")
    for key, value in config.items():
        field = schema[key]
        field_type = field.get("type") if isinstance(field, dict) else field
        if field_type == "string" and not isinstance(value, str):
            raise ValueError(f"Node setting '{key}' must be text.")


def build_node_capabilities(
    providers: list[dict[str, Any]],
    connected_providers: set[str],
    *,
    catalog_available: bool,
    ai_nodes_ready: bool = False,
    http_nodes_ready: bool = False,
) -> dict[str, Any]:
    providers_by_slug = {
        provider.get("provider"): provider
        for provider in providers
        if isinstance(provider.get("provider"), str)
    }
    nodes = []
    for node_type, contract in NODE_CONTRACTS.items():
        if node_type not in NODE_HANDLERS:
            continue
        provider_slug = contract.get("provider")
        app = providers_by_slug.get(provider_slug) if provider_slug else None
        registered_types = {
            operation.get("type")
            for operation in (app or {}).get("registered_operations", [])
            if isinstance(operation, dict)
        }
        runnable_types = {
            operation.get("type")
            for operation in (app or {}).get("runnable_operations", [])
            if isinstance(operation, dict)
        }
        connectable = bool(app and app.get("connectable") is True and node_type in registered_types)
        ai_eligible = bool(connectable and (app or {}).get("workflow_ready") is True and node_type in runnable_types)
        if node_type in AI_NODE_TYPES:
            connectable = False
            ai_eligible = ai_nodes_ready
            availability = "live" if ai_nodes_ready else "coming_soon"
        elif node_type in HTTP_NODE_TYPES:
            connectable = False
            ai_eligible = http_nodes_ready
            availability = "live" if http_nodes_ready else "coming_soon"
        elif provider_slug is None:
            connectable = False
            ai_eligible = True
            availability = "live"
        elif not ai_eligible:
            availability = "coming_soon"
        elif provider_slug in connected_providers:
            availability = "live"
        else:
            availability = "needs_connection"

        nodes.append({
            "type": node_type,
            "title": contract["title"],
            "provider": provider_slug,
            "operation": contract["operation"],
            "input_ports": [dict(port) for port in contract["input_ports"]],
            "output_ports": [dict(port) for port in contract["output_ports"]],
            "required_output_ports": list(contract["required_output_ports"]),
            "allow_multiple_inputs": contract.get("allow_multiple_inputs") is True,
            "join_semantics": contract.get("join_semantics"),
            "required_fields": [field for field in contract["required_fields"] if field != "connection_record_id"],
            "connection_required": "connection_record_id" in contract["config_schema"],
            "ai_config_fields": list(contract["ai_config_fields"]),
            "data_mapping_fields": sorted(DATA_MAPPING_FIELDS.get(node_type, set())),
            "supports_dynamic_data_mapping": bool(DATA_MAPPING_FIELDS.get(node_type)),
            "output_data_description": NODE_OUTPUT_DESCRIPTIONS.get(
                node_type,
                "A provider-defined JSON response; its field names are not declared by Sturdy, so do not assume an output path.",
            ),
            "config_schema": {
                key: dict(field)
                for key, field in contract["config_schema"].items()
                if key != "connection_record_id"
            },
            "connectable": connectable,
            "workflow_ready": ai_eligible,
            "ai_eligible": ai_eligible,
            "availability": availability,
        })

    return {
        "manifest_version": "node-contracts-v3",
        "catalog_available": catalog_available,
        "nodes": nodes,
    }