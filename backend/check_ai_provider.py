import sys

import httpx

from app.ai_provider import build_ai_request, extract_ai_response_content
from app.config import get_settings


def main() -> int:
    settings = get_settings()
    if not settings.support_ai_api_key:
        print("SUPPORT_AI_API_KEY is missing from backend/.env or the environment.", file=sys.stderr)
        return 2

    try:
        url, payload = build_ai_request(
            api_url=settings.support_ai_api_url,
            api_format=settings.support_ai_api_format,
            model=settings.support_ai_model,
            messages=[
                {"role": "user", "content": "Reply exactly: API connection successful."},
            ],
            max_tokens=32,
        )
    except ValueError as error:
        print(f"Invalid AI provider configuration: {error}", file=sys.stderr)
        return 2

    try:
        with httpx.Client(timeout=45.0) as client:
            response = client.post(
                url,
                headers={
                    "Authorization": f"Bearer {settings.support_ai_api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except httpx.TimeoutException:
        print("The AI provider request timed out.", file=sys.stderr)
        return 1
    except httpx.RequestError:
        print("Could not reach the AI provider. Check the URL and network connection.", file=sys.stderr)
        return 1

    if not 200 <= response.status_code < 300:
        print(f"The AI provider returned HTTP {response.status_code}.", file=sys.stderr)
        return 1

    try:
        answer = extract_ai_response_content(response.json(), settings.support_ai_api_format).strip()
    except (ValueError, KeyError, IndexError, TypeError):
        print("The provider responded, but its response did not contain readable text.", file=sys.stderr)
        return 1

    if not answer:
        print("The provider responded with an empty answer.", file=sys.stderr)
        return 1

    print(f"AI provider responded successfully (HTTP {response.status_code}).")
    print(f"Answer: {answer}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())