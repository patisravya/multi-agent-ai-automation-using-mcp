"""Security utilities: password hashing, JWT auth, Fernet encryption, and secret redaction."""

import base64
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings

SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|secret|token|api_?key|authorization|credential|private_?key|cookie)",
    re.IGNORECASE,
)
SENSITIVE_VALUE_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{12,}|nvapi-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._-]{12,})"
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    user_id: str,
    email: str,
    full_name: str,
    settings: Settings | None = None,
) -> str:
    """Create a signed HS256 JWT access token for local authentication mode."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "full_name": full_name,
        "iat": now,
        "exp": now + timedelta(minutes=cfg.JWT_ACCESS_TOKEN_EXPIRE_MINUTES),
        "iss": "agentflow-local",
    }
    return jwt.encode(payload, cfg.JWT_SECRET_KEY, algorithm=cfg.JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Verify and decode a JWT token from either Supabase Auth or local auth."""
    cfg = settings or get_settings()

    if cfg.AUTH_MODE == "supabase" and cfg.SUPABASE_JWT_SECRET:
        try:
            return jwt.decode(
                token,
                cfg.SUPABASE_JWT_SECRET,
                algorithms=["HS256"],
                audience="authenticated",
            )
        except jwt.PyJWTError:
            # Allow fallback to local key only in non-production environments
            if cfg.APP_ENV == "production":
                raise

    return jwt.decode(
        token,
        cfg.JWT_SECRET_KEY,
        algorithms=[cfg.JWT_ALGORITHM],
    )


def _resolve_fernet_key(settings: Settings) -> bytes:
    if settings.ENCRYPTION_KEY:
        return settings.ENCRYPTION_KEY.encode("utf-8")
    if settings.APP_ENV == "production":
        raise RuntimeError("ENCRYPTION_KEY must be set in production")
    digest = hashlib.sha256(settings.JWT_SECRET_KEY.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class CredentialCipher:
    """Encrypts and decrypts structured credential dictionaries at rest using Fernet."""

    def __init__(self, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        self._fernet = Fernet(_resolve_fernet_key(cfg))

    def encrypt_dict(self, data: dict[str, Any] | None) -> str | None:
        if not data:
            return None
        serialized = json.dumps(data, sort_keys=True).encode("utf-8")
        return self._fernet.encrypt(serialized).decode("utf-8")

    def decrypt_dict(self, token: str | None) -> dict[str, Any]:
        if not token:
            return {}
        try:
            raw = self._fernet.decrypt(token.encode("utf-8"))
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}
        except (InvalidToken, json.JSONDecodeError) as exc:
            raise ValueError("Failed to decrypt stored credentials") from exc


def redact_secrets(value: Any, _seen: set[int] | None = None) -> Any:
    """Recursively mask sensitive keys and secret-like token values for safe logging."""
    seen = _seen if _seen is not None else set()
    if isinstance(value, dict):
        obj_id = id(value)
        if obj_id in seen:
            return "[CIRCULAR_REF]"
        seen.add(obj_id)
        try:
            sanitized: dict[str, Any] = {}
            for k, v in value.items():
                if SENSITIVE_KEY_PATTERN.search(str(k)):
                    sanitized[k] = "[REDACTED]"
                else:
                    sanitized[k] = redact_secrets(v, seen)
            return sanitized
        finally:
            seen.discard(obj_id)
    if isinstance(value, list):
        obj_id = id(value)
        if obj_id in seen:
            return ["[CIRCULAR_REF]"]
        seen.add(obj_id)
        try:
            return [redact_secrets(item, seen) for item in value]
        finally:
            seen.discard(obj_id)
    if isinstance(value, str):
        return SENSITIVE_VALUE_PATTERN.sub("[REDACTED]", value)
    return value
