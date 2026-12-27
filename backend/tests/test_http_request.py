import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

import app.egress_proxy as proxy
from app.egress_security import config_digest, create_execution_grant
from worker.runner import validate_http_request_config

SIGNING_KEY = "http-test-signing-key-that-is-at-least-32-bytes"
ORGANIZATION_ID = str(uuid4())
NODE_ID = str(uuid4())


def http_config() -> dict[str, object]:
    return {
        "host": "api.example.com",
        "method": "GET",
        "path": "/v1/status",
        "query_params_json": '{"limit":1}',
        "accept": "application/json",
    }


def http_grant(config: dict[str, object], *, allowed_host: str = "api.example.com") -> str:
    return create_execution_grant(
        execution_id=str(uuid4()),
        organization_id=ORGANIZATION_ID,
        operations=[{
            "node_id": NODE_ID,
            "node_type": "action.http",
            "provider": "http-allowlist",
            "allowed_host": allowed_host,
            "config_sha256": config_digest(config),
        }],
        signing_key=SIGNING_KEY,
        expires_in=60,
    )


class FakeRedis:
    def __init__(self) -> None:
        self.keys: set[str] = set()

    async def set(self, key: str, value: str, *, nx: bool, ex: int) -> bool:
        if key in self.keys:
            return False
        self.keys.add(key)
        return True


class FakeResponse:
    def __init__(self, value: dict[str, object], *, status_code: int = 200, content_type: str = "application/json") -> None:
        self.status_code = status_code
        self.headers = {"content-type": content_type}
        self.extensions: dict[str, object] = {}
        self.body = json.dumps(value).encode("utf-8")

    async def __aenter__(self) -> "FakeResponse":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def aiter_bytes(self):
        yield self.body


class FakeClient:
    def __init__(self, observed: dict[str, object], response: FakeResponse, options: dict[str, object] | None = None) -> None:
        self.observed = observed
        self.response = response
        self.observed["client_options"] = options or {}

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def stream(self, method: str, url: str, **kwargs: object) -> FakeResponse:
        self.observed.update({"method": method, "url": url, **kwargs})
        return self.response


def test_http_config_requires_allowlisted_hostname_and_restricted_shape() -> None:
    validated = validate_http_request_config(http_config(), ["api.example.com"])
    assert validated["host"] == "api.example.com"
    assert validated["method"] == "GET"
    assert validated["query_params"] == {"limit": 1}

    for config in (
        {**http_config(), "host": "127.0.0.1"},
        {**http_config(), "host": "other.example.com"},
        {**http_config(), "path": "//other.example.com/v1"},
        {**http_config(), "path": "/v1/../admin"},
        {**http_config(), "method": "DELETE"},
        {**http_config(), "Authorization": "Bearer token"},
    ):
        with pytest.raises(ValueError):
            validate_http_request_config(config, ["api.example.com"])


def test_http_proxy_uses_signed_allowlisted_host_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}
    response = FakeResponse({"status": "ready"})
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        http_request_allowed_hosts=["api.example.com"],
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    monkeypatch.setattr(proxy, "_resolve_public_http_host", lambda host: asyncio.sleep(0, result={"93.184.216.34"}))
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kwargs: FakeClient(observed, response, kwargs))
    config = http_config()
    grant = http_grant(config)

    result = asyncio.run(proxy.execute_provider_operation(proxy.OperationRequest(
        node_id=NODE_ID,
        node_type="action.http",
        config=config,
    ), grant))

    assert result["output"] == {"status_code": 200, "content_type": "application/json", "body": {"status": "ready"}}
    assert observed["method"] == "GET"
    assert observed["url"] == "https://api.example.com/v1/status"
    assert observed["params"] == {"limit": 1}
    assert observed["client_options"]["follow_redirects"] is False
    assert "Authorization" not in observed["headers"]


def test_http_proxy_rejects_host_not_bound_to_signed_grant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        http_request_allowed_hosts=["api.example.com"],
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    request_payload = proxy.OperationRequest(node_id=NODE_ID, node_type="action.http", config=http_config())

    with pytest.raises(HTTPException) as error:
        asyncio.run(proxy.execute_provider_operation(request_payload, http_grant(http_config(), allowed_host="other.example.com")))

    assert error.value.status_code == 403


def test_http_request_rejects_credentials_in_query_or_fixed_body() -> None:
    for config in (
        {**http_config(), "query_params_json": '{"api_key":"value"}'},
        {**http_config(), "method": "POST", "body_json": '{"Authorization":"value"}'},
    ):
        with pytest.raises(ValueError, match="credential"):
            validate_http_request_config(config, ["api.example.com"])


def test_http_dns_resolution_rejects_private_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy.socket, "getaddrinfo", lambda *args, **kwargs: [(0, 0, 0, "", ("127.0.0.1", 443))])

    with pytest.raises(HTTPException) as error:
        asyncio.run(proxy._resolve_public_http_host("api.example.com"))
    assert error.value.status_code == 403


def test_http_request_rejects_redirect_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        http_request_allowed_hosts=["api.example.com"],
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    monkeypatch.setattr(proxy, "_resolve_public_http_host", lambda host: asyncio.sleep(0, result={"93.184.216.34"}))
    observed: dict[str, object] = {}
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kwargs: FakeClient(observed, FakeResponse({}, status_code=302), kwargs))

    with pytest.raises(HTTPException) as error:
        asyncio.run(proxy.execute_provider_operation(proxy.OperationRequest(
            node_id=NODE_ID,
            node_type="action.http",
            config=http_config(),
        ), http_grant(http_config())))
    assert error.value.status_code == 502