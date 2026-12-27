import json
import subprocess
from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.execution_worker as execution_worker
from app.egress_security import verify_execution_grant

SIGNING_KEY = "worker-test-signing-key-that-is-at-least-32-bytes"
ORGANIZATION_ID = str(uuid4())
WORKFLOW_ID = str(uuid4())
NODE_ID = str(uuid4())
CONNECTION_RECORD_ID = str(uuid4())


def provider_definition() -> dict[str, object]:
    return {
        "nodes": [
            {"id": str(uuid4()), "type": "trigger.manual", "config": {}},
            {
                "id": NODE_ID,
                "type": "action.slack.send_message",
                "config": {
                    "label": "Notify",
                    "connection_record_id": CONNECTION_RECORD_ID,
                    "channel": "C0123456789",
                    "text": "Finished",
                },
            },
        ],
        "connections": [],
    }


class FakeStore:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def request(self, method: str, path: str, *, params: dict[str, str] | None = None, **kwargs: object) -> list[dict[str, object]]:
        self.calls.append((method, path, params or {}))
        return self.rows


def test_worker_grant_resolves_connection_inside_the_execution_organization(monkeypatch: pytest.MonkeyPatch) -> None:
    definition = provider_definition()
    store = FakeStore([{
        "id": CONNECTION_RECORD_ID,
        "organization_id": ORGANIZATION_ID,
        "provider": "slack",
        "nango_connection_id": "nango-connection-id",
        "nango_integration_id": "sturdy-slack",
    }])
    monkeypatch.setattr(execution_worker, "get_settings", lambda: SimpleNamespace(
        execution_egress_enabled=True,
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-test-nango-key",
        execution_timeout_seconds=60,
    ))
    execution = {"id": str(uuid4()), "organization_id": ORGANIZATION_ID, "workflow_id": WORKFLOW_ID}

    grant = execution_worker._create_egress_grant(store, execution, definition)

    assert grant
    claims = verify_execution_grant(grant, SIGNING_KEY)
    assert claims["organization_id"] == ORGANIZATION_ID
    assert claims["operations"][0]["node_id"] == NODE_ID
    assert claims["operations"][0]["provider"] == "slack"
    assert claims["operations"][0]["connection_id"] == "nango-connection-id"
    assert store.calls[0][2]["organization_id"] == f"eq.{ORGANIZATION_ID}"
    assert store.calls[0][2]["id"] == f"eq.{CONNECTION_RECORD_ID}"


def test_worker_refuses_cross_organization_and_incomplete_nango_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    definition = provider_definition()
    monkeypatch.setattr(execution_worker, "get_settings", lambda: SimpleNamespace(
        execution_egress_enabled=True,
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-test-nango-key",
        execution_timeout_seconds=60,
    ))
    execution = {"id": str(uuid4()), "organization_id": ORGANIZATION_ID}

    with pytest.raises(RuntimeError, match="unavailable to this organization"):
        execution_worker._create_egress_grant(FakeStore([]), execution, definition)

    with pytest.raises(RuntimeError, match="missing its Nango configuration"):
        execution_worker._create_egress_grant(FakeStore([{
            "id": CONNECTION_RECORD_ID,
            "organization_id": ORGANIZATION_ID,
            "provider": "slack",
            "nango_connection_id": "",
            "nango_integration_id": None,
        }]), execution, definition)


def test_provider_container_joins_only_the_restricted_proxy_network(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}
    expected_result = {"status": "succeeded", "steps": [], "outputs": {}}

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if command[1:3] == ["network", "inspect"]:
            observed["network_check"] = command
            return subprocess.CompletedProcess(command, 0, stdout=b"true\n", stderr=b"")
        observed["command"] = command
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(expected_result).encode(), stderr=b"")

    monkeypatch.setattr(execution_worker, "get_settings", lambda: SimpleNamespace(
        sandbox_image="sturdy-runner:test",
        execution_timeout_seconds=60,
        execution_egress_enabled=True,
        execution_docker_network="sturdy-jobs",
        egress_proxy_signing_key=SIGNING_KEY,
    ))
    monkeypatch.setattr(execution_worker.subprocess, "run", fake_run)

    result = execution_worker.run_in_sandbox(str(uuid4()), provider_definition(), {}, egress_grant="signed-grant")
    command = observed["command"]

    assert result == expected_result
    assert observed["network_check"] == ["docker", "network", "inspect", "--format", "{{.Internal}}", "sturdy-jobs"]
    assert "--network=sturdy-jobs" in command
    assert "--network=none" not in command
    assert "--env=STURDY_EGRESS_PROXY_URL=http://sturdy-egress-proxy:8080" in command
    assert "--env=STURDY_EGRESS_GRANT=signed-grant" in command
    assert "-v" not in command
    assert "--mount" not in command


def test_provider_container_fails_closed_when_egress_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(execution_worker, "get_settings", lambda: SimpleNamespace(
        sandbox_image="sturdy-runner:test",
        execution_timeout_seconds=60,
        execution_egress_enabled=False,
        execution_docker_network="sturdy-jobs",
        egress_proxy_signing_key=SIGNING_KEY,
    ))

    with pytest.raises(RuntimeError, match="not configured"):
        execution_worker.run_in_sandbox(str(uuid4()), provider_definition(), {}, egress_grant="signed-grant")


def test_provider_container_refuses_a_non_internal_docker_network(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=b"false\n", stderr=b"")

    monkeypatch.setattr(execution_worker, "get_settings", lambda: SimpleNamespace(
        sandbox_image="sturdy-runner:test",
        execution_timeout_seconds=60,
        execution_egress_enabled=True,
        execution_docker_network="sturdy-jobs",
        egress_proxy_signing_key=SIGNING_KEY,
    ))
    monkeypatch.setattr(execution_worker.subprocess, "run", fake_run)

    with pytest.raises(RuntimeError, match="must exist and be internal"):
        execution_worker.run_in_sandbox(str(uuid4()), provider_definition(), {}, egress_grant="signed-grant")
    assert commands == [["docker", "network", "inspect", "--format", "{{.Internal}}", "sturdy-jobs"]]