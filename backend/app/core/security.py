from __future__ import annotations

import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _derive_fernet_key(raw_key: str) -> bytes:
    """Return a valid 32-byte urlsafe base64 Fernet key.

    In production, ENCRYPTION_KEY should be a real Fernet key.
    In local development without ENCRYPTION_KEY set, derive a deterministic
    fallback key and log a warning so dev setup stays functional without crashing.
    """
    cleaned = raw_key.strip()
    if cleaned:
        try:
            Fernet(cleaned.encode("utf-8"))
            return cleaned.encode("utf-8")
        except Exception:
            digest = hashlib.sha256(cleaned.encode("utf-8")).digest()
            return base64.urlsafe_b64encode(digest)

    logger.warning(
        "ENCRYPTION_KEY is not set. Using a development fallback key; "
        "set ENCRYPTION_KEY in .env before deploying."
    )
    dev_digest = hashlib.sha256(b"subtitle-ai-studio-dev-fallback-key").digest()
    return base64.urlsafe_b64encode(dev_digest)


def get_fernet() -> Fernet:
    settings = get_settings()
    return Fernet(_derive_fernet_key(settings.encryption_key))


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    token = get_fernet().encrypt(plaintext.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored API key with current ENCRYPTION_KEY.") from exc


def mask_api_key(plaintext: str) -> str:
    """Produce a safe UI preview without revealing the actual secret."""
    key = plaintext.strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "•" * len(key)
    return f"{key[:4]}••••••••{key[-4:]}"
