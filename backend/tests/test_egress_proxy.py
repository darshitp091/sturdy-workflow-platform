import asyncio
import base64
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

import app.egress_proxy as proxy
from app.egress_security import config_digest, create_execution_grant
from worker.runner import validate_provider_config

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


def gmail_config() -> dict[str, object]:
    return {
        "label": "Send email",
        "connection_record_id": CONNECTION_RECORD_ID,
        "to": "person@example.com",
        "subject": "Workflow update",
        "body": "The weekly report is ready.",
    }


def calendar_config() -> dict[str, object]:
    return {
        "label": "Create event",
        "connection_record_id": CONNECTION_RECORD_ID,
        "calendar_id": "primary",
        "summary": "Project review",
        "start": "2026-12-26T09:00:00-05:00",
        "end": "2026-12-26T10:00:00-05:00",
        "description": "Review the weekly report.",
    }


def notion_config() -> dict[str, object]:
    return {
        "label": "Create page",
        "connection_record_id": CONNECTION_RECORD_ID,
        "parent_page_id": "8b1a9953-c461-4aeb-8e17-4cae5d6e9a23",
        "title": "Weekly report",
        "content": "The weekly report is ready.",
    }


def airtable_config() -> dict[str, object]:
    return {
        "label": "Create record",
        "connection_record_id": CONNECTION_RECORD_ID,
        "base_id": "app12345678901234",
        "table": "Tasks",
        "fields_json": '{"Name":"Weekly report","Count":2}',
    }


def telegram_config() -> dict[str, object]:
    return {
        "label": "Send message",
        "connection_record_id": CONNECTION_RECORD_ID,
        "chat_id": "@sturdy_updates",
        "text": "The weekly report is ready.",
    }


def discord_config() -> dict[str, object]:
    return {
        "label": "Send channel message",
        "connection_record_id": CONNECTION_RECORD_ID,
        "channel_id": "123456789012345678",
        "content": "The weekly report is ready.",
    }


def stripe_customer_config() -> dict[str, object]:
    return {
        "label": "Create customer",
        "connection_record_id": CONNECTION_RECORD_ID,
        "email": "buyer@example.com",
        "name": "Buyer",
        "description": "Created by an approved workflow.",
    }


def stripe_payment_link_config() -> dict[str, object]:
    return {
        "label": "Create payment link",
        "connection_record_id": CONNECTION_RECORD_ID,
        "price_id": "price_1234567890",
        "quantity": 1,
    }


def supabase_insert_config() -> dict[str, object]:
    return {
        "label": "Insert row",
        "connection_record_id": CONNECTION_RECORD_ID,
        "table": "work_items",
        "values_json": '{"name":"Weekly report","status":"ready"}',
    }


def supabase_read_config() -> dict[str, object]:
    return {
        "label": "Read rows",
        "connection_record_id": CONNECTION_RECORD_ID,
        "table": "work_items",
        "select_columns": "id,name,status",
        "limit": 50,
        "filter_column": "status",
        "filter_operator": "eq",
        "filter_value": "ready",
    }


def ai_model_config(provider: str = "openai") -> dict[str, object]:
    model = "claude-sonnet-latest" if provider == "anthropic" else "gpt-4.1-mini"
    return {"provider": provider, "model": model, "prompt": "Summarize the input.", "max_tokens": 256}


def grant_for(config: dict[str, object], *, node_id: str = NODE_ID, node_type: str = "action.slack.send_message") -> str:
    provider = {
        "action.google_sheets.append_row": "google-sheet",
        "action.google_sheets.read_rows": "google-sheet",
        "action.gmail.send_email": "google-mail",
        "action.google_calendar.create_event": "google-calendar",
        "action.notion.create_page": "notion",
        "action.airtable.create_record": "airtable",
        "action.telegram.send_message": "telegram",
        "action.discord.send_message": "discord",
        "action.stripe.create_customer": "stripe",
        "action.stripe.create_payment_link": "stripe",
        "action.supabase.insert_row": "supabase",
        "action.supabase.read_rows": "supabase",
    }.get(node_type, "slack")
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


def ai_grant_for(config: dict[str, object], *, provider: str | None = None, node_id: str = NODE_ID) -> str:
    credential_provider = provider or str(config["provider"])
    return create_execution_grant(
        execution_id=str(uuid4()),
        organization_id=str(uuid4()),
        operations=[{
            "node_id": node_id,
            "node_type": "ai.model",
            "provider": "byok-ai",
            "credential_provider": credential_provider,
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


def test_gmail_send_email_builds_a_validated_gmail_api_message() -> None:
    config = gmail_config()
    validate_provider_config("action.gmail.send_email", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.gmail.send_email", config, "gmail-integration", "gmail-connection",
    )

    assert method == "POST"

    assert endpoint == "/proxy/gmail/v1/users/me/messages/send"
    assert headers["Provider-Config-Key"] == "gmail-integration"
    assert headers["Connection-Id"] == "gmail-connection"
    assert params == {}
    raw_message = base64.urlsafe_b64decode(str(payload["raw"]) + "==")
    assert b"To: person@example.com" in raw_message
    assert b"Subject: Workflow update" in raw_message
    assert b"The weekly report is ready." in raw_message


def test_gmail_send_email_rejects_header_injection() -> None:
    config = {**gmail_config(), "subject": "Report\r\nBcc: other@example.com"}

    with pytest.raises(ValueError, match="subject"):
        validate_provider_config("action.gmail.send_email", config)


def test_google_calendar_event_requires_zoned_ordered_times() -> None:
    validate_provider_config("action.google_calendar.create_event", calendar_config())

    with pytest.raises(ValueError, match="time zone"):
        validate_provider_config(
            "action.google_calendar.create_event",
            {**calendar_config(), "start": "2026-12-26T09:00:00"},
        )
    with pytest.raises(ValueError, match="after"):
        validate_provider_config(
            "action.google_calendar.create_event",
            {**calendar_config(), "end": "2026-12-26T08:00:00-05:00"},
        )


def test_google_calendar_event_uses_fixed_calendar_api_route() -> None:
    config = calendar_config()
    validate_provider_config("action.google_calendar.create_event", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.google_calendar.create_event", config, "calendar-integration", "calendar-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/calendar/v3/calendars/primary/events"
    assert headers["Provider-Config-Key"] == "calendar-integration"
    assert headers["Connection-Id"] == "calendar-connection"
    assert params == {}
    assert payload == {
        "summary": "Project review",
        "description": "Review the weekly report.",
        "start": {"dateTime": "2026-12-26T09:00:00-05:00"},
        "end": {"dateTime": "2026-12-26T10:00:00-05:00"},
    }


def test_proxy_authorizes_calendar_event_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    calls: list[tuple[str, dict[str, str], dict[str, str], dict[str, object]]] = []

    async def fake_nango(endpoint: str, headers: dict[str, str], params: dict[str, str], payload: dict[str, object]) -> dict[str, object]:
        calls.append((endpoint, headers, params, payload))
        return {"id": "calendar-event-id"}

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = calendar_config()
    grant = grant_for(config, node_type="action.google_calendar.create_event")
    response = asyncio.run(post_operation({
        "node_id": NODE_ID,
        "node_type": "action.google_calendar.create_event",
        "config": config,
    }, grant))

    assert response.status_code == 200
    assert response.json()["output"]["id"] == "calendar-event-id"
    assert calls[0][0] == "/proxy/calendar/v3/calendars/primary/events"
    assert "server-only-nango-key" not in response.text


def test_notion_create_page_uses_fixed_api_version_and_parent() -> None:
    config = notion_config()
    validate_provider_config("action.notion.create_page", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.notion.create_page", config, "notion-integration", "notion-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/v1/pages"
    assert headers["Notion-Version"] == "2022-06-28"
    assert headers["Provider-Config-Key"] == "notion-integration"
    assert headers["Connection-Id"] == "notion-connection"
    assert params == {}
    assert payload == {
        "parent": {"page_id": "8b1a9953-c461-4aeb-8e17-4cae5d6e9a23"},
        "properties": {"title": {"title": [{"text": {"content": "Weekly report"}}]}},
        "children": [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": "The weekly report is ready."}}]}}],
    }


def test_airtable_create_record_uses_a_bounded_scalar_fields_payload() -> None:
    config = airtable_config()
    validate_provider_config("action.airtable.create_record", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.airtable.create_record", config, "airtable-integration", "airtable-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/v0/app12345678901234/Tasks"
    assert headers["Provider-Config-Key"] == "airtable-integration"
    assert headers["Connection-Id"] == "airtable-connection"
    assert params == {}
    assert payload == {"records": [{"fields": {"Name": "Weekly report", "Count": 2}}]}


def test_airtable_create_record_rejects_complex_field_values() -> None:
    config = {**airtable_config(), "fields_json": '{"Lookup": {"nested": true}}'}

    with pytest.raises(ValueError, match="scalar"):
        validate_provider_config("action.airtable.create_record", config)


def test_telegram_send_message_uses_fixed_bot_api_method() -> None:
    config = telegram_config()
    validate_provider_config("action.telegram.send_message", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.telegram.send_message", config, "telegram-integration", "telegram-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/sendMessage"
    assert headers["Provider-Config-Key"] == "telegram-integration"
    assert headers["Connection-Id"] == "telegram-connection"
    assert params == {}
    assert payload == {"chat_id": "@sturdy_updates", "text": "The weekly report is ready."}


def test_telegram_send_message_rejects_invalid_chat_and_blank_text() -> None:
    with pytest.raises(ValueError, match="chat"):
        validate_provider_config("action.telegram.send_message", {**telegram_config(), "chat_id": "not a chat"})
    with pytest.raises(ValueError, match="message"):
        validate_provider_config("action.telegram.send_message", {**telegram_config(), "text": " "})


def test_proxy_telegram_requires_a_confirmed_message_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())

    async def fake_nango(endpoint: str, headers: dict[str, str], params: dict[str, str], payload: dict[str, object]) -> dict[str, object]:
        return {"ok": True, "result": {"message_id": 481}}

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = telegram_config()
    grant = grant_for(config, node_type="action.telegram.send_message")
    response = asyncio.run(post_operation({
        "node_id": NODE_ID,
        "node_type": "action.telegram.send_message",
        "config": config,
    }, grant))

    assert response.status_code == 200
    assert response.json()["output"]["result"]["message_id"] == 481
    assert "server-only-nango-key" not in response.text


def test_discord_send_message_uses_fixed_route_and_suppresses_mentions() -> None:
    config = discord_config()
    validate_provider_config("action.discord.send_message", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.discord.send_message", config, "discord-integration", "discord-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/channels/123456789012345678/messages"
    assert headers["Provider-Config-Key"] == "discord-integration"
    assert headers["Connection-Id"] == "discord-connection"
    assert params == {}
    assert payload == {
        "content": "The weekly report is ready.",
        "allowed_mentions": {"parse": []},
    }


def test_discord_send_message_rejects_invalid_channel_or_content() -> None:
    with pytest.raises(ValueError, match="channel"):
        validate_provider_config("action.discord.send_message", {**discord_config(), "channel_id": "not-a-channel"})
    with pytest.raises(ValueError, match="message"):
        validate_provider_config("action.discord.send_message", {**discord_config(), "content": " "})


def test_stripe_create_customer_uses_form_encoding_and_fixed_endpoint() -> None:
    config = stripe_customer_config()
    validate_provider_config("action.stripe.create_customer", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.stripe.create_customer", config, "stripe-integration", "stripe-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/v1/customers"
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert headers["Provider-Config-Key"] == "stripe-integration"
    assert headers["Connection-Id"] == "stripe-connection"
    assert params == {}
    assert payload == {
        "email": "buyer@example.com",
        "name": "Buyer",
        "description": "Created by an approved workflow.",
    }


def test_stripe_create_payment_link_uses_a_single_validated_price() -> None:
    config = stripe_payment_link_config()
    validate_provider_config("action.stripe.create_payment_link", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.stripe.create_payment_link", config, "stripe-integration", "stripe-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/v1/payment_links"
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"
    assert params == {}
    assert payload == {"line_items[0][price]": "price_1234567890", "line_items[0][quantity]": "1"}


def test_stripe_payment_link_rejects_non_price_ids_and_bad_quantities() -> None:
    with pytest.raises(ValueError, match="price"):
        validate_provider_config("action.stripe.create_payment_link", {**stripe_payment_link_config(), "price_id": "prod_123"})
    with pytest.raises(ValueError, match="quantity"):
        validate_provider_config("action.stripe.create_payment_link", {**stripe_payment_link_config(), "quantity": 0})


def test_proxy_stripe_payment_link_uses_idempotent_form_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    calls: list[tuple[str, dict[str, str], dict[str, str], dict[str, object], str, str]] = []

    async def fake_nango(
        endpoint: str,
        headers: dict[str, str],
        params: dict[str, str],
        payload: dict[str, object],
        *,
        method: str = "POST",
        body_format: str = "json",
    ) -> dict[str, object]:
        calls.append((endpoint, headers, params, payload, method, body_format))
        return {"id": "plink_123456", "url": "https://pay.example/link"}

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = stripe_payment_link_config()
    grant = grant_for(config, node_type="action.stripe.create_payment_link")
    response = asyncio.run(post_operation({
        "node_id": NODE_ID,
        "node_type": "action.stripe.create_payment_link",
        "config": config,
    }, grant))

    assert response.status_code == 200
    assert response.json()["output"]["id"] == "plink_123456"
    assert calls[0][0] == "/proxy/v1/payment_links"
    assert calls[0][1]["Content-Type"] == "application/x-www-form-urlencoded"
    assert len(calls[0][1]["Idempotency-Key"]) == 64
    assert calls[0][4:] == ("POST", "form")
    assert "server-only-nango-key" not in response.text


def test_supabase_insert_row_uses_fixed_rest_endpoint_and_scalar_values() -> None:
    config = supabase_insert_config()
    validate_provider_config("action.supabase.insert_row", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.supabase.insert_row", config, "supabase-integration", "supabase-connection",
    )

    assert method == "POST"
    assert endpoint == "/proxy/rest/v1/work_items"
    assert headers["Prefer"] == "return=representation"
    assert headers["Provider-Config-Key"] == "supabase-integration"
    assert headers["Connection-Id"] == "supabase-connection"
    assert params == {}
    assert payload == {"name": "Weekly report", "status": "ready"}


def test_supabase_read_uses_bounded_select_and_filter() -> None:
    config = supabase_read_config()
    validate_provider_config("action.supabase.read_rows", config)

    method, endpoint, headers, params, payload = proxy._nango_request_details(
        "action.supabase.read_rows", config, "supabase-integration", "supabase-connection",
    )

    assert method == "GET"
    assert endpoint == "/proxy/rest/v1/work_items"
    assert params == {"select": "id,name,status", "limit": "50", "status": "eq.ready"}
    assert payload == {}


def test_supabase_read_rejects_filter_expression_injection() -> None:
    config = {**supabase_read_config(), "filter_value": "ready&role=admin"}

    with pytest.raises(ValueError, match="filter value"):
        validate_provider_config("action.supabase.read_rows", config)


def test_proxy_supabase_read_returns_bounded_row_arrays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())

    async def fake_nango(endpoint: str, headers: dict[str, str], params: dict[str, str], payload: dict[str, object], *, method: str = "POST") -> list[dict[str, object]]:
        return [{"id": 7, "name": "Weekly report"}]

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = supabase_read_config()
    node_id = str(uuid4())
    grant = grant_for(config, node_id=node_id, node_type="action.supabase.read_rows")
    response = asyncio.run(post_operation({
        "node_id": node_id,
        "node_type": "action.supabase.read_rows",
        "config": config,
    }, grant))

    assert response.status_code == 200
    assert response.json()["output"] == {"rows": [{"id": 7, "name": "Weekly report"}], "count": 1}


def test_proxy_ai_model_requires_signed_provider_grant_and_rejects_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(egress_proxy_signing_key=SIGNING_KEY))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    calls: list[tuple[object, object, object]] = []

    async def fake_ai(organization_id: object, config: dict[str, object], input_data: object) -> dict[str, str]:
        calls.append((organization_id, config, input_data))
        return {"text": "Summary ready", "provider": "openai", "model": "gpt-4.1-mini"}

    monkeypatch.setattr(proxy, "_execute_ai_model", fake_ai)
    config = ai_model_config()
    node_id = str(uuid4())
    grant = ai_grant_for(config, node_id=node_id)
    request_payload = {
        "node_id": node_id,
        "node_type": "ai.model",
        "config": config,
        "input_data": {"status": "ready"},
    }

    response = asyncio.run(post_operation(request_payload, grant))
    replay = asyncio.run(post_operation(request_payload, grant))

    assert response.status_code == 200
    assert response.json()["output"]["text"] == "Summary ready"
    assert replay.status_code == 409
    assert len(calls) == 1
    assert calls[0][1] == config
    assert calls[0][2] == {"status": "ready"}


class FakeCompletionResponse:
    status_code = 200

    def __init__(self, value: dict[str, object]) -> None:
        self.body = json.dumps(value).encode("utf-8")

    async def __aenter__(self) -> "FakeCompletionResponse":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def aiter_bytes(self):
        yield self.body


class FakeCompletionClient:
    def __init__(self, observed: dict[str, object], response: FakeCompletionResponse) -> None:
        self.observed = observed
        self.response = response

    async def __aenter__(self) -> "FakeCompletionClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def stream(self, method: str, url: str, *, headers: dict[str, str], json: dict[str, object]) -> FakeCompletionResponse:
        self.observed.update({"method": method, "url": url, "headers": headers, "json": json})
        return self.response


@pytest.mark.parametrize(
    ("provider", "expected_url", "response_data"),
    [
        ("openai", "https://api.openai.com/v1/chat/completions", {"choices": [{"message": {"content": "OpenAI response"}}]}),
        ("anthropic", "https://api.anthropic.com/v1/messages", {"content": [{"type": "text", "text": "Anthropic response"}]}),
    ],
)
def test_ai_node_uses_fixed_vendor_host_and_extracts_text(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    expected_url: str,
    response_data: dict[str, object],
) -> None:
    observed: dict[str, object] = {}
    completion_response = FakeCompletionResponse(response_data)
    monkeypatch.setattr(proxy, "get_ai_provider_key", lambda organization_id, requested_provider: asyncio.sleep(0, result="synthetic-ai-key"))
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kwargs: FakeCompletionClient(observed, completion_response))
    config = ai_model_config(provider)

    output = asyncio.run(proxy._execute_ai_model(uuid4(), config, {"status": "ready"}))

    assert observed["method"] == "POST"
    assert observed["url"] == expected_url
    assert observed["headers"]["Authorization"] == "Bearer synthetic-ai-key" if provider == "openai" else "x-api-key" in observed["headers"]
    assert observed["json"]["model"] == config["model"]
    assert "status" in observed["json"]["messages"][0]["content"]
    assert output["text"] == response_data["choices"][0]["message"]["content"] if provider == "openai" else output["text"] == "Anthropic response"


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


def test_proxy_reads_google_sheets_with_fixed_get_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    calls: list[tuple[str, dict[str, str], dict[str, str], dict[str, object], str]] = []

    async def fake_nango(
        endpoint: str,
        headers: dict[str, str],
        params: dict[str, str],
        payload: dict[str, object],
        *,
        method: str = "POST",
    ) -> dict[str, object]:
        calls.append((endpoint, headers, params, payload, method))
        return {"range": "Sheet1!A1:B2", "values": [["Name", "Status"], ["Sturdy", "Ready"]]}

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = {
        "connection_record_id": CONNECTION_RECORD_ID,
        "spreadsheet_id": "sheet_ID-123",
        "range": "Sheet1!A1:B20",
        "value_render_option": "FORMATTED_VALUE",
    }
    node_id = str(uuid4())
    grant = grant_for(config, node_id=node_id, node_type="action.google_sheets.read_rows")
    response = asyncio.run(post_operation({
        "node_id": node_id,
        "node_type": "action.google_sheets.read_rows",
        "config": config,
    }, grant))

    assert response.status_code == 200
    assert response.json()["output"]["values"][1] == ["Sturdy", "Ready"]
    assert calls[0][0] == "/proxy/v4/spreadsheets/sheet_ID-123/values/Sheet1!A1:B20"
    assert calls[0][2] == {"valueRenderOption": "FORMATTED_VALUE"}
    assert calls[0][3] == {}
    assert calls[0][4] == "GET"


def test_proxy_authorizes_gmail_send_and_requires_a_message_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proxy, "get_settings", lambda: SimpleNamespace(
        egress_proxy_signing_key=SIGNING_KEY,
        nango_api_key="server-only-nango-key",
        nango_api_url="https://api.nango.dev",
    ))
    monkeypatch.setattr(proxy, "egress_redis", FakeRedis())
    calls: list[tuple[str, dict[str, str], dict[str, str], dict[str, object]]] = []

    async def fake_nango(endpoint: str, headers: dict[str, str], params: dict[str, str], payload: dict[str, object]) -> dict[str, object]:
        calls.append((endpoint, headers, params, payload))
        return {"id": "gmail-message-id", "threadId": "gmail-thread-id"}

    monkeypatch.setattr(proxy, "_call_nango_proxy", fake_nango)
    config = gmail_config()
    grant = grant_for(config, node_type="action.gmail.send_email")
    response = asyncio.run(post_operation({
        "node_id": NODE_ID,
        "node_type": "action.gmail.send_email",
        "config": config,
    }, grant))

    assert response.status_code == 200
    assert response.json()["output"]["id"] == "gmail-message-id"
    assert calls[0][0] == "/proxy/gmail/v1/users/me/messages/send"
    assert calls[0][1]["Provider-Config-Key"] == "sturdy-provider-config"
    assert calls[0][1]["Connection-Id"] == "nango-connection-id"
    assert "server-only-nango-key" not in response.text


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