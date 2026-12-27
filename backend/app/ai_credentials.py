import base64
import re
import secrets
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException

from app.config import get_settings
from app.service_store import admin_supabase_request

AI_PROVIDER_CONFIG: dict[str, dict[str, str]] = {
    "openai": {
        "display_name": "OpenAI",
        "host": "api.openai.com",
        "models_path": "/v1/models",
        "completion_path": "/v1/chat/completions",
    },
    "anthropic": {
        "display_name": "Anthropic",
        "host": "api.anthropic.com",
        "models_path": "/v1/models",
        "completion_path": "/v1/messages",
    },
    "openrouter": {
        "display_name": "OpenRouter",
        "host": "openrouter.ai",
        "models_path": "/api/v1/models",
        "completion_path": "/api/v1/chat/completions",
    },
    "mistral": {
        "display_name": "Mistral",
        "host": "api.mistral.ai",
        "models_path": "/v1/models",
        "completion_path": "/v1/chat/completions",
    },
    "deepseek": {
        "display_name": "DeepSeek",
        "host": "api.deepseek.com",
        "models_path": "/models",
        "completion_path": "/chat/completions",
    },
    "glm": {
        "display_name": "GLM (Zhipu AI)",
        "host": "open.bigmodel.cn",
        "models_path": "/api/paas/v4/models",
        "completion_path": "/api/paas/v4/chat/completions",
    },
}
AI_PROVIDER_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,200}$")
MAX_PROVIDER_MODELS = 500
MAX_MODEL_RESPONSE_BYTES = 1_000_000


def supported_ai_providers() -> list[dict[str, str]]:
    return [
        {"provider": provider, "display_name": details["display_name"]}
        for provider, details in AI_PROVIDER_CONFIG.items()
    ]


def _encryption_key(settings: Any | None = None) -> bytes:
    settings = settings or get_settings()
    encoded = getattr(settings, "ai_credential_encryption_key", "")
    try:
        key = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
    except (ValueError, TypeError) as error:
        raise HTTPException(status_code=503, detail="AI provider credential storage is not configured.") from error
    if len(key) != 32:
        raise HTTPException(status_code=503, detail="AI provider credential storage is not configured.")
    return key


def credential_encryption_ready(settings: Any | None = None) -> bool:
    try:
        _encryption_key(settings)
    except HTTPException:
        return False
    return True


def encrypt_provider_key(organization_id: UUID, provider: str, api_key: str) -> str:
    if provider not in AI_PROVIDER_CONFIG:
        raise HTTPException(status_code=404, detail="This AI provider is not supported.")
    normalized_key = api_key.strip()
    if len(normalized_key) < 8 or len(normalized_key) > 4096 or any(char in normalized_key for char in "\r\n\x00"):
        raise HTTPException(status_code=422, detail="Enter a valid provider API key.")
    nonce = secrets.token_bytes(12)
    associated_data = f"sturdy-ai-provider:{organization_id}:{provider}".encode("utf-8")
    ciphertext = AESGCM(_encryption_key()).encrypt(nonce, normalized_key.encode("utf-8"), associated_data)
    encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii").rstrip("=")
    return f"v1:{encoded}"


def decrypt_provider_key(organization_id: UUID, provider: str, encrypted_key: str) -> str:
    if provider not in AI_PROVIDER_CONFIG or not encrypted_key.startswith("v1:"):
        raise HTTPException(status_code=503, detail="Stored AI provider credentials are unavailable.")
    encoded = encrypted_key[3:]
    try:
        ciphertext = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
        if len(ciphertext) < 29:
            raise ValueError("Invalid encrypted credential.")
        nonce, encrypted = ciphertext[:12], ciphertext[12:]
        associated_data = f"sturdy-ai-provider:{organization_id}:{provider}".encode("utf-8")
        return AESGCM(_encryption_key()).decrypt(nonce, encrypted, associated_data).decode("utf-8")
    except (ValueError, InvalidTag, UnicodeDecodeError) as error:
        raise HTTPException(status_code=503, detail="Stored AI provider credentials are unavailable.") from error


async def list_ai_provider_credentials(organization_id: UUID) -> dict[str, Any]:
    rows = await admin_supabase_request(
        "rest/v1/ai_provider_credentials",
        params={
            "select": "provider,created_at,updated_at",
            "organization_id": f"eq.{organization_id}",
            "order": "provider.asc",
        },
    )
    configured = {
        row["provider"]: row
        for row in rows
        if isinstance(row, dict) and row.get("provider") in AI_PROVIDER_CONFIG
    }
    return {
        "providers": [
            {
                **provider,
                "configured": provider["provider"] in configured,
                "created_at": configured.get(provider["provider"], {}).get("created_at"),
                "updated_at": configured.get(provider["provider"], {}).get("updated_at"),
            }
            for provider in supported_ai_providers()
        ]
    }


async def save_ai_provider_credential(
    organization_id: UUID,
    provider: str,
    api_key: str,
    user_id: UUID,
) -> dict[str, str]:
    encrypted_key = encrypt_provider_key(organization_id, provider, api_key)
    rows = await admin_supabase_request(
        "rest/v1/ai_provider_credentials",
        method="POST",
        params={
            "on_conflict": "organization_id,provider",
            "select": "provider,created_at,updated_at",
        },
        payload=[{
            "organization_id": str(organization_id),
            "provider": provider,
            "encrypted_api_key": encrypted_key,
            "updated_by": str(user_id),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }],
        prefer="resolution=merge-duplicates,return=representation",
    )
    if not rows or rows[0].get("provider") != provider:
        raise HTTPException(status_code=502, detail="The AI provider credential could not be saved.")
    return {"provider": provider, "updated_at": str(rows[0].get("updated_at", ""))}


async def delete_ai_provider_credential(organization_id: UUID, provider: str) -> None:
    if provider not in AI_PROVIDER_CONFIG:
        raise HTTPException(status_code=404, detail="This AI provider is not supported.")
    await admin_supabase_request(
        "rest/v1/ai_provider_credentials",
        method="DELETE",
        params={"organization_id": f"eq.{organization_id}", "provider": f"eq.{provider}"},
    )


async def get_ai_provider_key(organization_id: UUID, provider: str) -> str:
    if provider not in AI_PROVIDER_CONFIG:
        raise HTTPException(status_code=404, detail="This AI provider is not supported.")
    rows = await admin_supabase_request(
        "rest/v1/ai_provider_credentials",
        params={
            "select": "encrypted_api_key",
            "organization_id": f"eq.{organization_id}",
            "provider": f"eq.{provider}",
            "limit": "1",
        },
    )
    if not rows or not isinstance(rows[0].get("encrypted_api_key"), str):
        raise HTTPException(status_code=409, detail="Add an API key for this provider in organization settings before running the AI node.")
    return decrypt_provider_key(organization_id, provider, rows[0]["encrypted_api_key"])


def _provider_auth_headers(provider: str, api_key: str) -> dict[str, str]:
    if provider == "anthropic":
        return {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {api_key}"}


async def list_provider_models(provider: str, api_key: str) -> list[dict[str, str]]:
    details = AI_PROVIDER_CONFIG.get(provider)
    if details is None:
        raise HTTPException(status_code=404, detail="This AI provider is not supported.")
    headers = {**_provider_auth_headers(provider, api_key), "Accept": "application/json"}
    if provider == "openrouter":
        headers["HTTP-Referer"] = get_settings().public_app_url
        headers["X-Title"] = "Sturdy"
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False, trust_env=False) as client:
            response = await client.get(f"https://{details['host']}{details['models_path']}", headers=headers)
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="The AI provider model list timed out.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="The AI provider model list is unavailable.") from error
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=422, detail="The provider key could not list models; check the key and its permissions.")
    if response.status_code >= 400 or len(response.content) > MAX_MODEL_RESPONSE_BYTES:
        raise HTTPException(status_code=502, detail="The AI provider returned an unavailable model list.")
    try:
        response_data = response.json()
    except ValueError as error:
        raise HTTPException(status_code=502, detail="The AI provider returned an invalid model list.") from error
    model_rows = response_data.get("data") if isinstance(response_data, dict) else None
    if not isinstance(model_rows, list):
        raise HTTPException(status_code=502, detail="The AI provider returned an invalid model list.")
    models = []
    seen = set()
    for row in model_rows:
        model_id = row.get("id") if isinstance(row, dict) else None
        if not isinstance(model_id, str) or not AI_PROVIDER_KEY_PATTERN.fullmatch(model_id) or model_id in seen:
            continue
        if provider == "openrouter":
            architecture = row.get("architecture")
            outputs = architecture.get("output_modalities") if isinstance(architecture, dict) else None
            if isinstance(outputs, list) and "text" not in outputs:
                continue
        if any(part in model_id.lower() for part in ("embedding", "moderation", "whisper", "transcription", "text-to-speech")):
            continue
        seen.add(model_id)
        models.append({"id": model_id, "name": model_id})
        if len(models) >= MAX_PROVIDER_MODELS:
            break
    return models