from types import SimpleNamespace

import sentry_sdk

import app.telemetry as telemetry


def test_sentry_initialization_uses_supported_pii_safe_options(monkeypatch) -> None:
    monkeypatch.setattr(telemetry, "_initialized", False)
    monkeypatch.setattr(
        telemetry,
        "get_settings",
        lambda: SimpleNamespace(
            sentry_dsn="https://public@example.com/1",
            sentry_environment="test",
            sentry_release="test-release",
        ),
    )
    clients = []
    captured_options = {}

    def validate_options(**options: object) -> None:
        captured_options.update(options)
        validation_options = dict(options)
        validation_options["dsn"] = None
        clients.append(sentry_sdk.Client(**validation_options))

    monkeypatch.setattr(telemetry.sentry_sdk, "init", validate_options)

    try:
        assert telemetry.init_sentry("api")
    finally:
        for client in clients:
            client.close(timeout=0)

    assert "send_default_pii" not in captured_options
    assert captured_options["max_request_body_size"] == "never"
    assert captured_options["data_collection"] == {
        "user_info": False,
        "http_bodies": [],
        "graphql": {"document": False, "variables": False},
        "gen_ai": {"inputs": False, "outputs": False},
        "mcp": {"inputs": False, "outputs": False},
        "database_query_data": False,
        "queues": False,
        "stack_frame_variables": False,
        "http_headers": {"request": {"mode": "off"}},
        "cookies": {"mode": "off"},
        "url_query_params": {"mode": "off"},
    }
