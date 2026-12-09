import json
import subprocess
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx

from app.config import get_settings
from worker.runner import MAX_INPUT_BYTES, MAX_OUTPUT_BYTES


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
        headers = {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
        }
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
) -> dict[str, Any]:
    settings = get_settings()
    request_bytes = json.dumps(
        {"definition": definition, "trigger_payload": trigger_payload},
        separators=(",", ":"),
    ).encode("utf-8")
    if len(request_bytes) > MAX_INPUT_BYTES:
        raise RuntimeError("Execution input exceeds the sandbox limit.")

    container_name = f"sturdy-run-{UUID(execution_id)}"
    command = [
        "docker", "run", "--rm", "--interactive",
        f"--name={container_name}",
        f"--label=com.sturdy.execution={execution_id}",
        "--network=none",
        "--read-only",
        "--memory=256m",
        "--cpus=0.5",
        "--pids-limit=32",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=16m",
        "--pull=never",
        settings.sandbox_image,
    ]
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


def run_execution(execution_id: str) -> None:
    UUID(execution_id)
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
        result = run_in_sandbox(execution_id, versions[0]["definition"], execution.get("trigger_payload") or {})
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