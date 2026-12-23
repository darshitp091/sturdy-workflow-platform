import pytest

from app.ai_provider import (
    CHAT_COMPLETIONS,
    RESPONSES,
    build_ai_request,
    extract_ai_response_content,
    is_ai_provider_configured,
)


MESSAGES = [
    {"role": "system", "content": "Return a JSON object."},
    {"role": "user", "content": "Draft a workflow."},
]


def test_chat_completions_request_uses_openai_compatible_fields() -> None:
    url, payload = build_ai_request(
        api_url="https://bansos.gratis/v1/",
        api_format=CHAT_COMPLETIONS,
        model="gpt-6.2-sol",
        messages=MESSAGES,
        max_tokens=500,
        temperature=0.2,
        response_format={"type": "json_object"},
    )

    assert url == "https://bansos.gratis/v1/chat/completions"
    assert payload == {
        "model": "gpt-6.2-sol",
        "messages": MESSAGES,
        "max_tokens": 500,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    assert extract_ai_response_content(
        {"choices": [{"message": {"content": "{\"ok\": true}"}}]}, CHAT_COMPLETIONS
    ) == '{"ok": true}'


def test_responses_request_and_output_support_openai_responses_shape() -> None:
    url, payload = build_ai_request(
        api_url="https://bansos.gratis/v1",
        api_format=RESPONSES,
        model="gpt-6.2-sol",
        messages=MESSAGES,
        max_tokens=500,
        temperature=0.2,
        response_format={"type": "json_object"},
    )

    assert url == "https://bansos.gratis/v1/responses"
    assert payload == {
        "model": "gpt-6.2-sol",
        "instructions": "Return a JSON object.",
        "input": [{"role": "user", "content": "Draft a workflow."}],
        "max_output_tokens": 500,
        "text": {"format": {"type": "json_object"}},
    }
    assert extract_ai_response_content(
        {"output": [{"type": "message", "content": [{"type": "output_text", "text": "{\"ok\": true}"}]}]},
        RESPONSES,
    ) == '{"ok": true}'
    assert extract_ai_response_content({"output_text": "plain response"}, RESPONSES) == "plain response"


@pytest.mark.parametrize(
    "api_url,api_format",
    [
        ("http://provider.test/v1", CHAT_COMPLETIONS),
        ("https://localhost/v1", CHAT_COMPLETIONS),
        ("https://127.0.0.1/v1", CHAT_COMPLETIONS),
        ("https://user:password@provider.test/v1", CHAT_COMPLETIONS),
        ("https://provider.test/v1?token=secret", RESPONSES),
        ("https://provider.test/v1", "unsupported"),
    ],
)
def test_ai_provider_rejects_unsafe_urls_and_unsupported_formats(api_url: str, api_format: str) -> None:
    assert not is_ai_provider_configured(api_url, api_format)