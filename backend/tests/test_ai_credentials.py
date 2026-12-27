import asyncio
import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.ai_credentials as ai_credentials
import app.router as api_router
from app.auth import AuthContext, require_auth
from app.main import app
from worker.runner import validate_ai_model_config

ORGANIZATION_ID = uuid4()
USER_ID = uuid4()
API_KEY = "synthetic-provider-key-never-for-real-use"
ENCRYPTION_KEY = base64.urlsafe_b64encode(bytes(range(32))).decode("ascii")


def configured_settings() -> SimpleNamespace:
    return SimpleNamespace(
        ai_credential_encryption_key=ENCRYPTION_KEY,
        public_app_url="https://www.usesturdy.online",
    )


def test_provider_keys_encrypt_and_bind_ciphertext_to_org_and_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_credentials, "get_settings", configured_settings)

    encrypted = ai_credentials.encrypt_provider_key(ORGANIZATION_ID, "openai", API_KEY)

    assert API_KEY not in encrypted
    assert ai_credentials.decrypt_provider_key(ORGANIZATION_ID, "openai", encrypted) == API_KEY
    with pytest.raises(HTTPException) as error:
        ai_credentials.decrypt_provider_key(uuid4(), "openai", encrypted)
    assert error.value.status_code == 503
    with pytest.raises(HTTPException):
        ai_credentials.decrypt_provider_key(ORGANIZATION_ID, "anthropic", encrypted)


def test_provider_key_storage_response_never_contains_plaintext(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_credentials, "get_settings", configured_settings)
    observed: dict[str, object] = {}

    async def fake_admin_request(path: str, **kwargs: object) -> list[dict[str, str]]:
        observed.update({"path": path, **kwargs})
        return [{"provider": "openai", "created_at": "2026-12-26T00:00:00Z", "updated_at": "2026-12-26T00:00:00Z"}]

    monkeypatch.setattr(ai_credentials, "admin_supabase_request", fake_admin_request)
    result = asyncio.run(ai_credentials.save_ai_provider_credential(ORGANIZATION_ID, "openai", API_KEY, USER_ID))

    payload = observed["payload"]
    assert isinstance(payload, list)
    assert API_KEY not in str(payload)
    assert result["provider"] == "openai"
    assert "api_key" not in result
    assert "encrypted_api_key" not in result


def test_provider_status_lists_configured_flags_without_secret_data(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_admin_request(path: str, **kwargs: object) -> list[dict[str, str]]:
        return [{"provider": "mistral", "created_at": "2026-12-26T00:00:00Z", "updated_at": "2026-12-26T00:00:00Z"}]

    monkeypatch.setattr(ai_credentials, "admin_supabase_request", fake_admin_request)
    result = asyncio.run(ai_credentials.list_ai_provider_credentials(ORGANIZATION_ID))

    configured = [provider for provider in result["providers"] if provider["configured"]]
    assert [provider["provider"] for provider in configured] == ["mistral"]
    assert all("api_key" not in provider and "encrypted_api_key" not in provider for provider in result["providers"])


class FakeModelResponse:
    status_code = 200

    def __init__(self, value: dict[str, object]) -> None:
        self._value = value
        self.content = json.dumps(value).encode("utf-8")

    def json(self) -> dict[str, object]:
        return self._value


class FakeModelClient:
    def __init__(self, observed: dict[str, object], response: FakeModelResponse) -> None:
        self.observed = observed
        self.response = response

    async def __aenter__(self) -> "FakeModelClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def get(self, url: str, *, headers: dict[str, str]) -> FakeModelResponse:
        self.observed.update({"url": url, "headers": headers})
        return self.response


def test_model_listing_uses_fixed_openai_host_and_auth_header(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}
    response = FakeModelResponse({"data": [
        {"id": "gpt-4.1-mini"},
        {"id": "text-embedding-3-small"},
        {"id": "gpt-4.1-mini"},
    ]})
    monkeypatch.setattr(ai_credentials, "get_settings", configured_settings)
    monkeypatch.setattr(ai_credentials.httpx, "AsyncClient", lambda **kwargs: FakeModelClient(observed, response))

    models = asyncio.run(ai_credentials.list_provider_models("openai", API_KEY))

    assert observed["url"] == "https://api.openai.com/v1/models"
    assert observed["headers"]["Authorization"] == f"Bearer {API_KEY}"
    assert [model["id"] for model in models] == ["gpt-4.1-mini"]


def test_anthropic_model_listing_uses_its_key_header_and_api_version(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}
    response = FakeModelResponse({"data": [{"id": "claude-sonnet-latest"}]})
    monkeypatch.setattr(ai_credentials, "get_settings", configured_settings)
    monkeypatch.setattr(ai_credentials.httpx, "AsyncClient", lambda **kwargs: FakeModelClient(observed, response))

    models = asyncio.run(ai_credentials.list_provider_models("anthropic", API_KEY))

    assert observed["url"] == "https://api.anthropic.com/v1/models"
    assert observed["headers"]["x-api-key"] == API_KEY
    assert observed["headers"]["anthropic-version"] == "2023-06-01"
    assert models == [{"id": "claude-sonnet-latest", "name": "claude-sonnet-latest"}]


def test_invalid_encryption_key_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_credentials, "get_settings", lambda: SimpleNamespace(ai_credential_encryption_key="not-a-key"))

    with pytest.raises(HTTPException) as error:
        ai_credentials.encrypt_provider_key(ORGANIZATION_ID, "openai", API_KEY)
    assert error.value.status_code == 503


def test_ai_model_config_requires_an_allowlisted_provider_and_model() -> None:
    config = {
        "provider": "openai",
        "model": "gpt-4.1-mini",
        "prompt": "Summarize the input.",
        "max_tokens": 512,
    }

    assert validate_ai_model_config(config) == config
    with pytest.raises(ValueError, match="provider"):
        validate_ai_model_config({**config, "provider": "https://attacker.example"})
    with pytest.raises(ValueError, match="model"):
        validate_ai_model_config({**config, "model": " "})
    with pytest.raises(ValueError, match="tokens"):
        validate_ai_model_config({**config, "max_tokens": True})


def test_workspace_member_can_fetch_model_names_but_cannot_manage_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    context = AuthContext(access_token="user-access-token", user={"id": str(USER_ID)})
    monkeypatch.setitem(app.dependency_overrides, require_auth, lambda: context)
    monkeypatch.setattr(api_router, "supabase_request", lambda *args, **kwargs: asyncio.sleep(0, result=[{"organization_id": str(ORGANIZATION_ID)}]))
    monkeypatch.setattr(api_router, "_organization_role", lambda *args, **kwargs: asyncio.sleep(0, result="member"))
    monkeypatch.setattr(api_router, "get_ai_provider_key", lambda *args, **kwargs: asyncio.sleep(0, result=API_KEY))
    monkeypatch.setattr(api_router, "list_provider_models", lambda *args, **kwargs: asyncio.sleep(0, result=[{"id": "gpt-4.1-mini", "name": "gpt-4.1-mini"}]))

    with TestClient(app) as client:
        models = client.get(f"/ai/models?workspace_id={uuid4()}&provider=openai")
        credentials = client.get(f"/organizations/{ORGANIZATION_ID}/ai-provider-credentials")

    assert models.status_code == 200
    assert models.json()["models"] == [{"id": "gpt-4.1-mini", "name": "gpt-4.1-mini"}]
    assert API_KEY not in models.text
    assert credentials.status_code == 403