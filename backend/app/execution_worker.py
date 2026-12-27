import json
import subprocess
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx

from app.config import get_settings, supabase_admin_headers
from app.egress_security import config_digest, create_execution_grant
from app.integrations import ai_node_execution_ready, http_node_execution_ready
from worker.runner import AI_NODE_TYPES, HTTP_NODE_TYPES, MAX_INPUT_BYTES, MAX_OUTPUT_BYTES, PROVIDER_OPERATIONS, REPLAYABLE_NODE_TYPES, validate_ai_model_config, validate_http_request_config, validate_provider_config


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkerStore:
    def __init__(self) -> None:
        settings = get_settings()
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise RuntimeError("The worker requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.")
        self.base_url = settings.supabase_url
        self.service_role_key = settings.supabase_service_role_key

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        payload: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = supabase_admin_headers(self.service_role_key)
        if prefer:
            headers["Prefer"] = prefer
        try:
            with httpx.Client(timeout=20) as client:
                response = client.request(
                    method,
                    f"{self.base_url}/{path.lstrip('/')}",
                    params=params,
                    json=payload,
                    headers=headers,
                )
        except httpx.RequestError as error:
            raise RuntimeError("The worker could not reach Supabase.") from error
        if response.status_code >= 400:
            raise RuntimeError(f"Supabase worker request failed ({response.status_code}).")
        if not response.content:
            return None
        return response.json()


def run_in_sandbox(
    execution_id: str,
    definition: dict[str, Any],
    trigger_payload: dict[str, Any],
    *,
    egress_grant: str | None = None,
    single_step: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    request_bytes = json.dumps(
        {"definition": definition, "trigger_payload": trigger_payload, "single_step": single_step},
        separators=(",", ":"),
    ).encode("utf-8")
    if len(request_bytes) > MAX_INPUT_BYTES:
        raise RuntimeError("Execution input exceeds the sandbox limit.")

    provider_nodes = [node for node in definition.get("nodes", []) if node.get("type") in PROVIDER_OPERATIONS or node.get("type") in AI_NODE_TYPES or node.get("type") in HTTP_NODE_TYPES]
    if provider_nodes:
        if not settings.execution_egress_enabled or not egress_grant or not settings.egress_proxy_signing_key:
            raise RuntimeError("Restricted provider egress is not configured for this execution.")
        if settings.execution_docker_network != "sturdy-jobs":
            raise RuntimeError("Provider jobs must use the dedicated sturdy-jobs network.")
        try:
            network = subprocess.run(
                ["docker", "network", "inspect", "--format", "{{.Internal}}", "sturdy-jobs"],
                capture_output=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise RuntimeError("The restricted Docker network could not be verified.") from error
        if network.returncode != 0 or network.stdout.decode("utf-8", errors="replace").strip().lower() != "true":
            raise RuntimeError("The sturdy-jobs Docker network must exist and be internal.")
        docker_network = "sturdy-jobs"
    else:
        docker_network = "none"

    container_name = f"sturdy-run-{UUID(execution_id)}"
    command = [
        "docker", "run", "--rm", "--interactive",
        f"--name={container_name}",
        f"--label=com.sturdy.execution={execution_id}",
        f"--network={docker_network}",
        "--read-only",
        "--memory=256m",
        "--cpus=0.5",
        "--pids-limit=32",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=16m",
        "--pull=never",
    ]
    if provider_nodes:
        command.extend([
            "--env=STURDY_EGRESS_PROXY_URL=http://sturdy-egress-proxy:8080",
            f"--env=STURDY_EGRESS_GRANT={egress_grant}",
        ])
    command.append(settings.sandbox_image)
    try:
        completed = subprocess.run(
            command,
            input=request_bytes,
            capture_output=True,
            timeout=settings.execution_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        subprocess.run(["docker", "kill", container_name], capture_output=True, timeout=10, check=False)
        raise RuntimeError("Execution exceeded its wall-clock limit.") from error
    except OSError as error:
        raise RuntimeError("Docker is unavailable to the execution worker.") from error

    if len(completed.stdout) > MAX_OUTPUT_BYTES:
        raise RuntimeError("Execution output exceeds the sandbox limit.")
    if completed.returncode != 0:
        message = completed.stderr.decode("utf-8", errors="replace")[:500]
        raise RuntimeError(message or "The sandbox runner failed.")
    try:
        result = json.loads(completed.stdout)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise RuntimeError("The sandbox returned an invalid result.") from error
    if result.get("status") not in {"succeeded", "failed"} or not isinstance(result.get("steps"), list):
        raise RuntimeError("The sandbox returned an invalid result.")
    return result


def _save_steps(
    store: WorkerStore,
    execution: dict[str, Any],
    version_id: str,
    steps: list[dict[str, Any]],
) -> None:
    if not steps:
        return
    rows = store.request(
        "GET",
        "rest/v1/nodes",
        params={"select": "id,node_key", "workflow_version_id": f"eq.{version_id}"},
    )
    node_rows = {row["node_key"]: row["id"] for row in rows}
    payload = []
    for step in steps:
        node_key = step.get("node_id")
        payload.append({
            "organization_id": execution["organization_id"],
            "execution_id": execution["id"],
            "node_id": node_rows.get(node_key),
            "status": step["status"],
            "input": step.get("input"),
            "output": step.get("output"),
            "error": step.get("error"),
            "started_at": step.get("started_at"),
            "finished_at": step.get("finished_at"),
        })
    store.request(
        "POST",
        "rest/v1/execution_steps?on_conflict=execution_id,node_id",
        payload=payload,
        prefer="resolution=merge-duplicates,return=minimal",
    )


def _create_egress_grant(
    store: WorkerStore,
    execution: dict[str, Any],
    definition: dict[str, Any],
) -> str | None:
    nango_nodes = [node for node in definition.get("nodes", []) if node.get("type") in PROVIDER_OPERATIONS]
    ai_nodes = [node for node in definition.get("nodes", []) if node.get("type") in AI_NODE_TYPES]
    http_nodes = [node for node in definition.get("nodes", []) if node.get("type") in HTTP_NODE_TYPES]
    if not nango_nodes and not ai_nodes and not http_nodes:
        return None

    settings = get_settings()
    if not settings.execution_egress_enabled:
        raise RuntimeError("Restricted provider egress is disabled for this deployment.")
    if nango_nodes and not getattr(settings, "nango_api_key", ""):
        raise RuntimeError("Nango provider execution is not configured for this deployment.")
    if ai_nodes and not ai_node_execution_ready(settings):
        raise RuntimeError("BYO AI provider execution is not configured for this deployment.")
    if http_nodes and not http_node_execution_ready(settings):
        raise RuntimeError("Generic HTTP execution is not configured with an approved host allowlist.")
    grants = []
    for node in [*nango_nodes, *ai_nodes, *http_nodes]:
        if node.get("type") in AI_NODE_TYPES:
            ai_config = validate_ai_model_config(node.get("config", {}))
            credentials = store.request(
                "GET",
                "rest/v1/ai_provider_credentials",
                params={
                    "select": "provider",
                    "organization_id": f"eq.{execution['organization_id']}",
                    "provider": f"eq.{ai_config['provider']}",
                    "limit": "1",
                },
            )
            if not credentials:
                raise RuntimeError("An organization admin must add the selected AI provider key before running this workflow.")
            grants.append({
                "node_id": str(node["id"]),
                "node_type": node["type"],
                "provider": "byok-ai",
                "credential_provider": ai_config["provider"],
                "config_sha256": config_digest(node.get("config", {})),
            })
            continue
        if node.get("type") in HTTP_NODE_TYPES:
            http_config = validate_http_request_config(node.get("config", {}), settings.http_request_allowed_hosts)
            grants.append({
                "node_id": str(node["id"]),
                "node_type": node["type"],
                "provider": "http-allowlist",
                "allowed_host": http_config["host"],
                "config_sha256": config_digest(node.get("config", {})),
            })
            continue
        operation = validate_provider_config(node["type"], node.get("config", {}))
        connection_record_id = str(UUID(node["config"]["connection_record_id"]))
        connections = store.request(
            "GET",
            "rest/v1/connections",
            params={
                "select": "id,organization_id,provider,nango_connection_id,nango_integration_id",
                "id": f"eq.{connection_record_id}",
                "organization_id": f"eq.{execution['organization_id']}",
                "provider": f"eq.{operation['provider']}",
                "limit": "1",
            },
        )
        if not connections:
            raise RuntimeError("The selected connected account is unavailable to this organization.")
        connection = connections[0]
        nango_connection_id = connection.get("nango_connection_id")
        integration_id = connection.get("nango_integration_id")
        if not isinstance(nango_connection_id, str) or not nango_connection_id or not isinstance(integration_id, str) or not integration_id:
            raise RuntimeError("The selected connected account is missing its Nango configuration.")
        grants.append({
            "node_id": str(node["id"]),
            "node_type": node["type"],
            "provider": operation["provider"],
            "integration_id": integration_id,
            "connection_id": nango_connection_id,
            "config_sha256": config_digest(node.get("config", {})),
        })

    return create_execution_grant(
        execution_id=str(execution["id"]),
        organization_id=str(execution["organization_id"]),
        operations=grants,
        signing_key=settings.egress_proxy_signing_key,
        expires_in=settings.execution_timeout_seconds + 30,
    )


def run_execution(
    execution_id: str,
    replay_node_id: str | None = None,
    replay_input: Any = None,
) -> None:
    UUID(execution_id)
    if replay_node_id is not None:
        UUID(replay_node_id)
    store = WorkerStore()
    executions = store.request(
        "GET",
        "rest/v1/executions",
        params={"select": "id,organization_id,workflow_id,workflow_version_id,status,trigger_payload", "id": f"eq.{execution_id}", "limit": "1"},
    )
    if not executions:
        raise RuntimeError("Execution record was not found.")
    execution = executions[0]
    if execution["status"] in {"succeeded", "failed", "cancelled"}:
        return

    started_at = _timestamp()
    store.request(
        "PATCH",
        "rest/v1/executions",
        params={"id": f"eq.{execution_id}"},
        payload={"status": "running", "started_at": started_at},
        prefer="return=minimal",
    )
    try:
        versions = store.request(
            "GET",
            "rest/v1/workflow_versions",
            params={"select": "definition", "id": f"eq.{execution['workflow_version_id']}", "limit": "1"},
        )
        if not versions:
            raise RuntimeError("Workflow version was not found.")
        definition = versions[0]["definition"]
        single_step = None
        if replay_node_id is not None:
            replay_node = next((node for node in definition.get("nodes", []) if node.get("id") == replay_node_id), None)
            if replay_node is None or replay_node.get("type") not in REPLAYABLE_NODE_TYPES:
                raise RuntimeError("The failed workflow step is not available for replay.")
            definition = {"nodes": [replay_node], "connections": []}
            single_step = {"node_id": replay_node_id, "input": replay_input}
        egress_grant = _create_egress_grant(store, execution, definition)
        result = run_in_sandbox(
            execution_id,
            definition,
            execution.get("trigger_payload") or {},
            egress_grant=egress_grant,
            single_step=single_step,
        )
        _save_steps(store, execution, execution["workflow_version_id"], result["steps"])
        store.request(
            "PATCH",
            "rest/v1/executions",
            params={"id": f"eq.{execution_id}"},
            payload={"status": result["status"], "finished_at": _timestamp()},
            prefer="return=minimal",
        )
    except Exception as error:
        try:
            _save_steps(store, execution, execution["workflow_version_id"], [{
                "node_id": None,
                "status": "failed",
                "input": None,
                "output": None,
                "error": {"field": "execution", "message": str(error)[:500]},
                "started_at": started_at,
                "finished_at": _timestamp(),
            }])
        except Exception:
            pass
        store.request(
            "PATCH",
            "rest/v1/executions",
            params={"id": f"eq.{execution_id}"},
            payload={"status": "failed", "finished_at": _timestamp()},
            prefer="return=minimal",
        )
        raise RuntimeError("The workflow execution failed.") from error