from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit

CHAT_COMPLETIONS = "chat_completions"
RESPONSES = "responses"
SUPPORTED_AI_API_FORMATS = {CHAT_COMPLETIONS, RESPONSES}


def is_valid_ai_api_base_url(api_url: str) -> bool:
    try:
        parsed_url = urlsplit(api_url)
        hostname = parsed_url.hostname
        parsed_url.port
    except ValueError:
        return False
    if (
        parsed_url.scheme != "https"
        or not hostname
        or parsed_url.username
        or parsed_url.password
        or parsed_url.query
        or parsed_url.fragment
        or hostname.lower() == "localhost"
        or hostname.lower().endswith(".localhost")
    ):
        return False
    try:
        return ip_address(hostname).is_global
    except ValueError:
        return True


def is_ai_provider_configured(api_url: str, api_format: str) -> bool:
    return api_format in SUPPORTED_AI_API_FORMATS and is_valid_ai_api_base_url(api_url)


def build_ai_request(
    *,
    api_url: str,
    api_format: str,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    temperature: float | None = None,
    response_format: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    if not is_ai_provider_configured(api_url, api_format):
        raise ValueError("The configured AI provider endpoint or API format is invalid.")

    base_url = api_url.rstrip("/")
    if api_format == CHAT_COMPLETIONS:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if response_format is not None:
            payload["response_format"] = response_format
        return f"{base_url}/chat/completions", payload

    system_messages = [message["content"] for message in messages if message.get("role") == "system"]
    input_messages = [message for message in messages if message.get("role") != "system"]
    payload = {
        "model": model,
        "instructions": "\n\n".join(str(message) for message in system_messages),
        "input": input_messages,
        "max_output_tokens": max_tokens,
    }
    if response_format is not None:
        payload["text"] = {"format": response_format}
    return f"{base_url}/responses", payload


def _text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts = [
            item["text"]
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ]
        if text_parts:
            return "".join(text_parts)
    raise ValueError("The AI provider returned no text content.")


def extract_ai_response_content(response: Any, api_format: str) -> str:
    if not isinstance(response, dict):
        raise ValueError("The AI provider returned an invalid response.")
    if api_format == CHAT_COMPLETIONS:
        return _text_from_content(response["choices"][0]["message"]["content"])
    if api_format == RESPONSES:
        output_text = response.get("output_text")
        if isinstance(output_text, str):
            return output_text
        output = response.get("output")
        if isinstance(output, list):
            text_parts = [
                content["text"]
                for item in output
                if isinstance(item, dict) and isinstance(item.get("content"), list)
                for content in item["content"]
                if isinstance(content, dict) and isinstance(content.get("text"), str)
            ]
            if text_parts:
                return "".join(text_parts)
    raise ValueError("The AI provider returned an invalid response.")