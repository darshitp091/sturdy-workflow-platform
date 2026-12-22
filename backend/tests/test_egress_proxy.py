import asyncio
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

import app.egress_proxy as proxy
from app.egress_security import config_digest, create_execution_grant

SIGNING_KEY = "proxy-test-signing-key-that-is-at-least-32-bytes"
CONNECTION_RECORD_ID = str(uuid4())
NODE_ID = str(uuid4())


class FakeRedis:
    def __init__(self) -> None:
        self.claimed_keys: set[str] = set()

    async def set(self, key: str, value: str, *, nx: bool, ex: int) -> bool | None:
        if nx and key in self.claimed_keys:
            return None
        self.claimed_keys.add(key)
        return True


def slack_config() -> dict[str, object]:
    return {
        "label": "Notify team",
        "connection_record_id": CONNECTION_RECORD_ID,
        "channel": "C0123456789",
        "text": "Workflow finished",
    }


def grant_for(config: dict[str, object], *, node_id: str = NODE_ID, node_type: str = "action.slack.send_message") -> str:
    provider = "google-sheet" if node_type == "action.google_sheets.append_row" else "slack"
    return create_execution_grant(
        execution_id=str(uuid4()),
        organization_id=str(uuid4()),
        operations=[{
            "node_id": node_id,
            "node_type": node_type,
            "provider": provider,
            "integration_id": "sturdy-provider-config",
            "connection_id": "nango-connection-id",
            "config_sha256": config_digest(config),
        }],
        signing_key=SIGNING_KEY,
        expires_in=60,
    )


def test_proxy_rejects_non_nango_egress_destination(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        nango_api_key="server-only-nango-key",
        nango_api_url="https://attacker.example",
    ))

    def unexpected_client(**kwargs: object) -> object:
        pytest.fail("The proxy must reject an unapproved Nango API host before opening a connection.")

    monkeypatch.setattr(proxy.httpx, "AsyncClient", unexpected_client)

    async def call_proxy() -> None:
        with pytest.raises(HTTPException) as error:
            await proxy._call_nango_proxy("/proxy/api/chat.postMessage", {}, {}, {})
        assert error.value.status_code == 503

    asyncio.run(call_proxy())


async def post_operation(payload: dict[str, object], grant: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=proxy.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://proxy.test") as client:
        return await client.post(
            "/v1/operations",
            json=payload,
            headers={"X-Sturdy-Execution-Grant": grant},
        )


def test_proxy_rejects_modified_configuration_before_nango(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    nango_calls: list[object] = []
    monkeypatch.setattr(proxy, "_call_nango_proxy", lambda *args: nango_calls.append(args))
    config = slack_config()
    grant = grant_for(config)
    modified_config = {**config, "channel": "C9876543210"}

    response = asyncio.run(post_operation({
        "node_id": NODE_ID,
        "node_type": "action.slack.send_message",
        "config": modified_config,
    }, grant))

    assert response.status_code == 403
    assert nango_calls == []


def test_proxy_scopes_calls_to_signed_node_and_rejects_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    calls: list[tuple[str, dict[str, str], dict[str, str], dict[str, object]]] = []

    async def fake_nango(endpoint: str, headers: dict[str, str], params: dict[str, str], payload: dict[str, object]) -> dict[str, object]:
        calls.append((endpoint, headers, params, payload))
        return {"ok": True, "ts": "1712345678.0001"}

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = slack_config()
    grant = grant_for(config)
    request_payload = {"node_id": NODE_ID, "node_type": "action.slack.send_message", "config": config}

    response = asyncio.run(post_operation(request_payload, grant))
    replay = asyncio.run(post_operation(request_payload, grant))

    assert response.status_code == 200
    assert response.json() == {"output": {"ok": True, "ts": "1712345678.0001"}}
    assert replay.status_code == 409
    assert len(calls) == 1
    endpoint, headers, params, payload = calls[0]
    assert endpoint == "/proxy/api/chat.postMessage"
    assert headers["Authorization"] == "Bearer server-only-nango-key"
    assert headers["Connection-Id"] == "nango-connection-id"
    assert headers["Provider-Config-Key"] == "sturdy-provider-config"
    assert params == {}
    assert payload == {"channel": "C0123456789", "text": "Workflow finished"}
    assert "server-only-nango-key" not in response.text


def test_proxy_uses_fixed_google_sheets_append_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    calls: list[tuple[str, dict[str, str], dict[str, str], dict[str, object]]] = []

    async def fake_nango(endpoint: str, headers: dict[str, str], params: dict[str, str], payload: dict[str, object]) -> dict[str, object]:
        calls.append((endpoint, headers, params, payload))
        return {"updates": {"updatedRows": 1}}

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = {
        "connection_record_id": CONNECTION_RECORD_ID,
        "spreadsheet_id": "sheet_ID-123",
        "range": "Sheet 1!A1:C1",
        "values": ["ready", 7, True],
    }
    node_id = str(uuid4())
    grant = grant_for(config, node_id=node_id, node_type="action.google_sheets.append_row")
    response = asyncio.run(post_operation({
        "node_id": node_id,
        "node_type": "action.google_sheets.append_row",
        "config": config,
    }, grant))

    assert response.status_code == 200
    assert calls[0][0] == "/proxy/v4/spreadsheets/sheet_ID-123/values/Sheet%201!A1:C1:append"
    assert calls[0][2] == {"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"}
    assert calls[0][3] == {"values": [["ready", 7, True]]}


def test_proxy_rejects_unlisted_nodes_and_arbitrary_request_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    config = slack_config()
    grant = grant_for(config)
    response = asyncio.run(post_operation({
        "node_id": str(uuid4()),
        "node_type": "action.slack.send_message",
        "config": config,
    }, grant))

    assert response.status_code == 403
    assert "https://attacker.example" not in response.text


def test_proxy_limits_request_size_before_provider_dispatch() -> None:
    async def post_large_body() -> httpx.Response:
        transport = httpx.ASGITransport(app=proxy.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://proxy.test") as client:
            return await client.post(
                "/v1/operations",
                content=b"x" * (proxy.MAX_PROXY_REQUEST_BYTES + 1),
                headers={"content-type": "application/json", "X-Sturdy-Execution-Grant": "x" * 32},
            )

    response = asyncio.run(post_large_body())

    assert response.status_code == 413


def test_proxy_fails_closed_when_redis_replay_protection_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", None)
    config = slack_config()

    response = asyncio.run(post_operation({
        "node_id": NODE_ID,
        "node_type": "action.slack.send_message",
        "config": config,
    }, grant_for(config)))

    assert response.status_code == 503
    assert "Replay protection is unavailable" in response.json()["detail"]