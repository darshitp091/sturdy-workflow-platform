import base64
import hashlib
import hmac
import json
import time
from typing import Any

MAX_GRANT_BYTES = 12 * 1024
MAX_GRANT_TTL_SECONDS = 360
MAX_GRANT_OPERATIONS = 10


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def config_digest(config: dict[str, Any]) -> str:
    serialized = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def create_execution_grant(
    *,
    execution_id: str,
    organization_id: str,
    operations: list[dict[str, Any]],
    signing_key: str,
    expires_in: int,
) -> str:
    key = signing_key.encode("utf-8")
    if len(key) < 32:
        raise ValueError("EGRESS_PROXY_SIGNING_KEY must contain at least 32 characters.")
    if not operations or len(operations) > MAX_GRANT_OPERATIONS:
        raise ValueError(f"An execution grant must contain between 1 and {MAX_GRANT_OPERATIONS} allowed operations.")
    ttl = max(1, min(int(expires_in), MAX_GRANT_TTL_SECONDS))
    payload = {
        "aud": "sturdy-egress",
        "execution_id": execution_id,
        "organization_id": organization_id,
        "exp": int(time.time()) + ttl,
        "operations": operations,
    }
    encoded_payload = _encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = _encode(hmac.new(key, encoded_payload.encode("ascii"), hashlib.sha256).digest())
    token = f"{encoded_payload}.{signature}"
    if len(token) > MAX_GRANT_BYTES:
        raise ValueError("The execution grant exceeds its size limit.")
    return token


def verify_execution_grant(token: str, signing_key: str, *, now: int | None = None) -> dict[str, Any]:
    if len(token) > MAX_GRANT_BYTES or token.count(".") != 1:
        raise ValueError("Invalid execution grant.")
    key = signing_key.encode("utf-8")
    if len(key) < 32:
        raise ValueError("Execution grant verification is not configured.")
    encoded_payload, encoded_signature = token.split(".", 1)
    expected_signature = hmac.new(key, encoded_payload.encode("ascii"), hashlib.sha256).digest()
    try:
        supplied_signature = _decode(encoded_signature)
        payload = json.loads(_decode(encoded_payload))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid execution grant.") from error
    if not hmac.compare_digest(supplied_signature, expected_signature) or not isinstance(payload, dict):
        raise ValueError("Invalid execution grant.")

    current_time = int(time.time()) if now is None else now
    expires_at = payload.get("exp")
    operations = payload.get("operations")
    if (
        payload.get("aud") != "sturdy-egress"
        or not isinstance(payload.get("execution_id"), str)
        or not isinstance(payload.get("organization_id"), str)
        or not isinstance(expires_at, int)
        or expires_at <= current_time
        or expires_at > current_time + MAX_GRANT_TTL_SECONDS
        or not isinstance(operations, list)
        or not operations
        or len(operations) > MAX_GRANT_OPERATIONS
    ):
        raise ValueError("Invalid or expired execution grant.")
    return payload