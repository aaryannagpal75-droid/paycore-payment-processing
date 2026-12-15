import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_bearer_scheme = HTTPBearer(auto_error=False, scheme_name="PayCoreAPIKey")


@dataclass(frozen=True)
class MerchantPrincipal:
    """Merchant identity established by a validated API key."""

    merchant_id: str


def load_api_key_registry(raw_config: str | None = None) -> dict[str, str]:
    """Load SHA-256 API-key hashes mapped to merchant IDs.

    PAYCORE_API_KEYS is a JSON array of objects with merchant_id and key_hash.
    Raw API keys are never stored in this configuration.
    """
    configured = raw_config if raw_config is not None else os.getenv("PAYCORE_API_KEYS", "[]")
    try:
        entries = json.loads(configured)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("PAYCORE_API_KEYS must contain a valid JSON array") from exc

    if not isinstance(entries, list):
        raise RuntimeError("PAYCORE_API_KEYS must contain a JSON array")

    registry: dict[str, str] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise RuntimeError(f"PAYCORE_API_KEYS entry {index} must be an object")

        merchant_id = entry.get("merchant_id")
        key_hash = entry.get("key_hash")
        if not isinstance(merchant_id, str) or not merchant_id.strip():
            raise RuntimeError(f"PAYCORE_API_KEYS entry {index} has an invalid merchant_id")
        if len(merchant_id) > 100:
            raise RuntimeError(f"PAYCORE_API_KEYS entry {index} merchant_id is too long")
        if not isinstance(key_hash, str) or not _HASH_PATTERN.fullmatch(key_hash):
            raise RuntimeError(f"PAYCORE_API_KEYS entry {index} has an invalid key_hash")
        if key_hash in registry:
            raise RuntimeError("PAYCORE_API_KEYS contains a duplicate key_hash")

        registry[key_hash] = merchant_id

    return registry


async def require_merchant(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> MerchantPrincipal:
    """Authenticate a bearer API key and return its configured merchant."""
    registry: dict[str, str] = request.app.state.api_key_registry
    if not registry:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API authentication is not configured",
        )

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer API key is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    supplied_hash = hashlib.sha256(credentials.credentials.encode("utf-8")).hexdigest()
    for expected_hash, merchant_id in registry.items():
        if hmac.compare_digest(supplied_hash, expected_hash):
            return MerchantPrincipal(merchant_id=merchant_id)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid bearer API key is required",
        headers={"WWW-Authenticate": "Bearer"},
    )
