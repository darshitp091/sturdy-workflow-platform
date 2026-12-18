import asyncio
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.email_delivery as email_delivery

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_supabase_auth_templates_exist_and_match_config() -> None:
    config = tomllib.loads((REPOSITORY_ROOT / "supabase/config.toml").read_text(encoding="utf-8"))
    templates = config["auth"]["email"]["template"]
    notifications = config["auth"]["email"]["notification"]

    assert set(templates) == {"confirmation", "recovery", "magic_link", "invite", "email_change", "reauthentication"}
    assert set(notifications) == {"password_changed", "email_changed"}
    for template in (*templates.values(), *notifications.values()):
        path = REPOSITORY_ROOT / template["content_path"].removeprefix("./")
        assert path.is_file()
        content = path.read_text(encoding="utf-8").lower()
        assert 'name="viewport"' in content
        assert "email-preheader" in content
        assert "email-brand" in content
        assert "#1b48e8" in content
        assert "#c5ee68" in content
        assert "https://www.usesturdy.online" in content
        assert content.count('role="presentation"') >= 3

    expected_action_variables = {
        "confirmation": "{{ .confirmationurl }}",
        "recovery": "{{ .confirmationurl }}",
        "magic_link": "{{ .confirmationurl }}",
        "invite": "{{ .confirmationurl }}",
        "email_change": "{{ .confirmationurl }}",
        "reauthentication": "{{ .token }}",
        "password_changed": "https://www.usesturdy.online/reset-password",
        "email_changed": "https://www.usesturdy.online/reset-password",
    }
    for template_name, template in templates.items():
        content = (REPOSITORY_ROOT / template["content_path"].removeprefix("./")).read_text(encoding="utf-8").lower()
        assert expected_action_variables[template_name] in content
    for template_name, template in notifications.items():
        content = (REPOSITORY_ROOT / template["content_path"].removeprefix("./")).read_text(encoding="utf-8").lower()
        assert expected_action_variables[template_name] in content

    email_change = (REPOSITORY_ROOT / templates["email_change"]["content_path"].removeprefix("./")).read_text(encoding="utf-8")
    email_changed = (REPOSITORY_ROOT / notifications["email_changed"]["content_path"].removeprefix("./")).read_text(encoding="utf-8")
    assert "{{ .NewEmail }}" in email_change
    assert "{{ .OldEmail }}" in email_changed
    assert "{{ .Email }}" in email_changed


def test_email_is_not_sent_without_server_side_resend_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(email_delivery, "get_settings", lambda: SimpleNamespace(resend_api_key="", resend_from=""))

    with pytest.raises(email_delivery.EmailNotConfigured):
        asyncio.run(email_delivery.send_resend_email(
            to="person@example.com",
            subject="A Sturdy update",
            html="<p>Test</p>",
            text="Test",
            idempotency_key="support-message-1",
        ))


def test_resend_email_uses_idempotency_and_server_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, str]:
            return {"id": "email_123"}

    class FakeClient:
        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, *, headers: dict[str, str], json: dict[str, object]) -> FakeResponse:
            observed.update({"url": url, "headers": headers, "payload": json})
            return FakeResponse()

    monkeypatch.setattr(email_delivery, "get_settings", lambda: SimpleNamespace(
        resend_api_key="server-only-test-key",
        resend_from="Sturdy <notifications@send.usesturdy.online>",
    ))
    monkeypatch.setattr(email_delivery.httpx, "AsyncClient", lambda **kwargs: FakeClient())

    email_id = asyncio.run(email_delivery.send_resend_email(
        to="person@example.com",
        subject="A Sturdy update",
        html="<p>Test</p>",
        text="Test",
        idempotency_key="support-message-1",
        reply_to="support@usesturdy.online",
    ))

    assert email_id == "email_123"
    assert observed["url"] == "https://api.resend.com/emails"
    assert observed["headers"] == {
        "Authorization": "Bearer server-only-test-key",
        "Content-Type": "application/json",
        "Idempotency-Key": "support-message-1",
    }
    assert observed["payload"] == {
        "from": "Sturdy <notifications@send.usesturdy.online>",
        "to": ["person@example.com"],
        "subject": "A Sturdy update",
        "html": "<p>Test</p>",
        "text": "Test",
        "reply_to": "support@usesturdy.online",
    }


def test_resend_failure_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResponse:
        status_code = 401

        def json(self) -> dict[str, str]:
            return {"message": "server-only-test-key is invalid"}

    class FakeClient:
        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, *args: object, **kwargs: object) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr(email_delivery, "get_settings", lambda: SimpleNamespace(
        resend_api_key="server-only-test-key",
        resend_from="Sturdy <notifications@send.usesturdy.online>",
    ))
    monkeypatch.setattr(email_delivery.httpx, "AsyncClient", lambda **kwargs: FakeClient())

    with pytest.raises(email_delivery.EmailDeliveryError) as error:
        asyncio.run(email_delivery.send_resend_email(
            to="person@example.com",
            subject="A Sturdy update",
            html="<p>Test</p>",
            text="Test",
            idempotency_key="support-message-2",
        ))

    assert "server-only-test-key" not in str(error.value)


def test_support_email_template_escapes_customer_content() -> None:
    html, text = email_delivery.render_support_email(
        heading="We received your request",
        intro="Hello from Sturdy",
        subject="<script>alert(1)</script>",
        message="<img src=x onerror=alert(1)>",
        action_url="https://www.usesturdy.online/support",
        action_label="Open support",
    )

    assert "<script>alert(1)</script>" not in html
    assert "<img src=x" not in html
    assert "&lt;script&gt;" in html
    assert "&lt;img" in html
    assert "https://www.usesturdy.online/support" in text