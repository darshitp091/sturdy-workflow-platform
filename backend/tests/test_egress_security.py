import json
import urllib.request
from uuid import uuid4

import pytest

import worker.runner as runner
from app.egress_security import config_digest, create_execution_grant, verify_execution_grant

SIGNING_KEY = "local-test-signing-key-that-is-at-least-32-bytes"
CONNECTION_RECORD_ID = str(uuid4())


def test_execution_grant_binds_tenant_node_provider_and_configuration() -> None:
    config = {
        "label": "Send message",
        "connection_record_id": CONNECTION_RECORD_ID,
        "channel": "C0123456789",
        "text": "Run finished",
    }
    token = create_execution_grant(
        execution_id=str(uuid4()),
        organization_id=str(uuid4()),
        operations=[{
            "node_id": str(uuid4()),
            "node_type": "action.slack.send_message",
            "provider": "slack",
            "integration_id": "sturdy-slack",
            "connection_id": "nango-connection",
            "config_sha256": config_digest(config),
        }],
        signing_key=SIGNING_KEY,
        expires_in=60,
    )

    claims = verify_execution_grant(token, SIGNING_KEY)

    assert claims["aud"] == "sturdy-egress"
    assert claims["operations"][0]["provider"] == "slack"
    assert claims["operations"][0]["config_sha256"] == config_digest(config)
    assert "nango-connection" not in token


def test_execution_grant_rejects_tampering_expiry_and_weak_keys() -> None:
    token = create_execution_grant(
        execution_id=str(uuid4()),
        organization_id=str(uuid4()),
        operations=[{"node_id": str(uuid4())}],
        signing_key=SIGNING_KEY,
        expires_in=30,
    )

    encoded_payload, encoded_signature = token.split(".", 1)
    changed_first_character = "A" if encoded_signature[0] != "A" else "B"
    tampered_token = f"{encoded_payload}.{changed_first_character}{encoded_signature[1:]}"
    with pytest.raises(ValueError, match="Invalid execution grant"):
        verify_execution_grant(tampered_token, SIGNING_KEY)
    with pytest.raises(ValueError, match="expired"):
        verify_execution_grant(token, SIGNING_KEY, now=2**31)
    with pytest.raises(ValueError, match="at least 32"):
        create_execution_grant(
            execution_id=str(uuid4()),
            organization_id=str(uuid4()),
            operations=[{"node_id": str(uuid4())}],
            signing_key="short",
            expires_in=30,
        )
    with pytest.raises(ValueError, match="between 1 and 10"):
        create_execution_grant(
            execution_id=str(uuid4()),
            organization_id=str(uuid4()),
            operations=[{"node_id": str(uuid4())} for _ in range(11)],
            signing_key=SIGNING_KEY,
            expires_in=30,
        )


def test_runner_rejects_provider_configuration_with_arbitrary_urls() -> None:
    config = {
        "connection_record_id": CONNECTION_RECORD_ID,
        "channel": "C0123456789",
        "text": "Hello",
        "url": "https://example.com/collect",
    }

    with pytest.raises(ValueError, match="unsupported fields"):
        runner.validate_provider_config("action.slack.send_message", config)


@pytest.mark.parametrize("config", [
    {"connection_record_id": "not-a-uuid", "channel": "C123", "text": "Hi"},
    {"connection_record_id": CONNECTION_RECORD_ID, "channel": "channel-name", "text": "Hi"},
    {"connection_record_id": CONNECTION_RECORD_ID, "channel": "C123", "text": "  "},
])
def test_runner_validates_slack_connection_channel_and_message(config: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        runner.validate_provider_config("action.slack.send_message", config)


def test_google_sheets_config_accepts_bounded_row_values() -> None:
    operation = runner.validate_provider_config("action.google_sheets.append_row", {
        "connection_record_id": CONNECTION_RECORD_ID,
        "spreadsheet_id": "sheet_ID-123",
        "range": "Sheet 1!A1:C1",
        "values": ["ready", 7, True],
    })

    assert operation["provider"] == "google-sheet"
    with pytest.raises(ValueError, match="spreadsheet ID"):
        runner.validate_provider_config("action.google_sheets.append_row", {
            "connection_record_id": CONNECTION_RECORD_ID,
            "spreadsheet_id": "https://docs.google.com/spreadsheets/d/id",
            "range": "Sheet1!A1",
            "values": ["ready"],
        })


def test_runner_proxy_call_uses_only_the_configured_internal_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}

    class FakeResponse:
        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, limit: int) -> bytes:
            observed["response_limit"] = limit
            return b'{"output":{"ok":true}}'

    class FakeOpener:
        def open(self, request: urllib.request.Request, timeout: int) -> FakeResponse:
            observed["url"] = request.full_url
            observed["grant"] = request.get_header("X-sturdy-execution-grant")
            observed["body"] = json.loads(request.data or b"{}")
            observed["timeout"] = timeout
            return FakeResponse()

    monkeypatch.setenv("STURDY_EGRESS_PROXY_URL", "http://sturdy-egress-proxy:8080")
    monkeypatch.setenv("STURDY_EGRESS_GRANT", "short-lived-signed-grant")
    monkeypatch.setattr(runner.urllib.request, "build_opener", lambda *handlers: FakeOpener())
    result = runner._call_egress_proxy(
        str(uuid4()),
        "action.slack.send_message",
        {"connection_record_id": CONNECTION_RECORD_ID, "channel": "C0123456789", "text": "Hello"},
    )

    assert result == {"ok": True}
    assert observed["url"] == "http://sturdy-egress-proxy:8080/v1/operations"
    assert observed["grant"] == "short-lived-signed-grant"
    assert observed["timeout"] == 20
    assert "input" not in observed["body"]


def test_runner_refuses_arbitrary_proxy_hosts_and_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STURDY_EGRESS_PROXY_URL", "http://attacker.example:8080")
    monkeypatch.setenv("STURDY_EGRESS_GRANT", "some-grant")
    with pytest.raises(ValueError, match="not configured"):
        runner._call_egress_proxy(str(uuid4()), "action.slack.send_message", {})

    handler = runner._NoRedirectHandler()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://example.com") is None