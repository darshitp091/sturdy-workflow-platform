import asyncio
from types import SimpleNamespace

from app import config, execution_worker, service_store, supabase_client


class _Response:
    status_code = 200
    content = b"[]"

    @staticmethod
    def json() -> list[object]:
        return []


class _AsyncClient:
    requests: list[dict[str, str]] = []

    def __init__(self, **_: object) -> None:
        pass

    async def __aenter__(self) -> "_AsyncClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        pass

    async def request(self, *_: object, headers: dict[str, str], **__: object) -> _Response:
        self.requests.append(headers)
        return _Response()


class _SyncClient:
    requests: list[dict[str, str]] = []

    def __init__(self, **_: object) -> None:
        pass

    def __enter__(self) -> "_SyncClient":
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def request(self, *_: object, headers: dict[str, str], **__: object) -> _Response:
        self.requests.append(headers)
        return _Response()


def _settings(service_key: str) -> SimpleNamespace:
    return SimpleNamespace(
        supabase_url="https://project.supabase.co",
        supabase_anon_key="publishable-test-key",
        supabase_service_role_key=service_key,
    )


def test_new_supabase_environment_variables_take_precedence(monkeypatch) -> None:
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sb_secret_test")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "legacy-anon-test")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "legacy-service-role-test")

    settings = config.get_settings()

    assert settings.supabase_anon_key == "sb_publishable_test"
    assert settings.supabase_service_role_key == "sb_secret_test"


def test_legacy_supabase_environment_variables_remain_supported(monkeypatch) -> None:
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "legacy-anon-test")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "legacy-service-role-test")

    settings = config.get_settings()

    assert settings.supabase_anon_key == "legacy-anon-test"
    assert settings.supabase_service_role_key == "legacy-service-role-test"


def test_admin_supabase_request_uses_secret_key_without_bearer(monkeypatch) -> None:
    _AsyncClient.requests = []
    monkeypatch.setattr(service_store, "get_settings", lambda: _settings("sb_secret_test"))
    monkeypatch.setattr(service_store.httpx, "AsyncClient", _AsyncClient)

    asyncio.run(service_store.admin_supabase_request("rest/v1/workflows"))

    assert _AsyncClient.requests == [{"apikey": "sb_secret_test"}]


def test_admin_supabase_request_keeps_legacy_bearer_header(monkeypatch) -> None:
    _AsyncClient.requests = []
    monkeypatch.setattr(service_store, "get_settings", lambda: _settings("legacy-service-role-test"))
    monkeypatch.setattr(service_store.httpx, "AsyncClient", _AsyncClient)

    asyncio.run(service_store.admin_supabase_request("rest/v1/workflows"))

    assert _AsyncClient.requests == [
        {
            "apikey": "legacy-service-role-test",
            "Authorization": "Bearer legacy-service-role-test",
        }
    ]


def test_worker_uses_secret_key_without_bearer(monkeypatch) -> None:
    _SyncClient.requests = []
    monkeypatch.setattr(execution_worker, "get_settings", lambda: _settings("sb_secret_test"))
    monkeypatch.setattr(execution_worker.httpx, "Client", _SyncClient)

    execution_worker.WorkerStore().request("GET", "rest/v1/workflows")

    assert _SyncClient.requests == [{"apikey": "sb_secret_test"}]


def test_worker_keeps_legacy_bearer_header(monkeypatch) -> None:
    _SyncClient.requests = []
    monkeypatch.setattr(execution_worker, "get_settings", lambda: _settings("legacy-service-role-test"))
    monkeypatch.setattr(execution_worker.httpx, "Client", _SyncClient)

    execution_worker.WorkerStore().request("GET", "rest/v1/workflows")

    assert _SyncClient.requests == [
        {
            "apikey": "legacy-service-role-test",
            "Authorization": "Bearer legacy-service-role-test",
        }
    ]


def test_user_scoped_request_keeps_authenticated_jwt(monkeypatch) -> None:
    _AsyncClient.requests = []
    monkeypatch.setattr(
        supabase_client,
        "get_settings",
        lambda: SimpleNamespace(
            supabase_configured=True,
            supabase_url="https://project.supabase.co",
            supabase_anon_key="sb_publishable_test",
        ),
    )
    monkeypatch.setattr(supabase_client.httpx, "AsyncClient", _AsyncClient)

    asyncio.run(supabase_client.supabase_request("rest/v1/workflows", "user-jwt-test"))

    assert _AsyncClient.requests == [
        {
            "apikey": "sb_publishable_test",
            "Authorization": "Bearer user-jwt-test",
        }
    ]