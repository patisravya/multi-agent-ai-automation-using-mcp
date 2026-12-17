"""Unit tests for password hashing, JWT verification, credential encryption, and secret redaction."""

import jwt

from app.core.config import Settings
from app.core.security import (
    CredentialCipher,
    create_access_token,
    decode_access_token,
    hash_password,
    redact_secrets,
    verify_password,
)


def test_password_hash_and_verify() -> None:
    hashed = hash_password("StrongPass!123")
    assert hashed != "StrongPass!123"
    assert verify_password("StrongPass!123", hashed) is True
    assert verify_password("WrongPass!123", hashed) is False


def test_local_and_supabase_jwt_decoding() -> None:
    cfg = Settings(
        AUTH_MODE="supabase",
        SUPABASE_JWT_SECRET="supabase-test-secret-32-bytes-minimum",
        JWT_SECRET_KEY="local-test-secret-32-bytes-minimum",
    )
    local_token = create_access_token("11111111-1111-1111-1111-111111111111", "a@example.com", "Alice", settings=cfg)
    decoded_local = decode_access_token(local_token, settings=cfg)
    assert decoded_local["email"] == "a@example.com"

    supa_token = jwt.encode(
        {"sub": "supa-uid-1", "email": "supa@example.com", "aud": "authenticated"},
        cfg.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )
    decoded_supa = decode_access_token(supa_token, settings=cfg)
    assert decoded_supa["sub"] == "supa-uid-1"


def test_credential_cipher_roundtrip() -> None:
    cipher = CredentialCipher(Settings(JWT_SECRET_KEY="cipher-test-secret-32-bytes-minimum"))
    secret_payload = {"github_token": "ghp_1234567890abcdef", "org": "agentflow"}
    encrypted = cipher.encrypt_dict(secret_payload)
    assert encrypted is not None
    assert "ghp_1234567890abcdef" not in encrypted
    assert cipher.decrypt_dict(encrypted) == secret_payload


def test_secret_redaction() -> None:
    raw = {
        "api_key": "nvapi-secret123456789",
        "nested": {"authorization": "Bearer abcdefghijklmnop", "note": "token ghp_abcdefghijklmnop leaked"},
        "safe": "hello",
    }
    redacted = redact_secrets(raw)
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["nested"]["authorization"] == "[REDACTED]"
    assert "[REDACTED]" in redacted["nested"]["note"]
    assert redacted["safe"] == "hello"
