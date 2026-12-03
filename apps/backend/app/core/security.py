from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings

_password_hasher = PasswordHasher()


# ============================================================================
# Password Hashing (Argon2id)
# ============================================================================


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


# ============================================================================
# JWT Tokens
# ============================================================================


def create_access_token(
    subject: str,
    extra_claims: dict[str, Any] | None = None,
    expires_minutes: int | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    ttl = expires_minutes or settings.jwt_access_token_expire_minutes
    payload: dict[str, Any] = {
        "sub": subject,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def decode_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )


# ============================================================================
# TOTP 2FA (pyotp)
# ============================================================================


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def build_totp_uri(secret: str, email: str, issuer: str | None = None) -> str:
    settings = get_settings()
    return pyotp.totp.TOTP(secret).provisioning_uri(
        name=email,
        issuer_name=issuer or settings.app_name,
    )


def verify_totp_code(secret: str, code: str) -> bool:
    cleaned = code.strip().replace(" ", "")
    if not cleaned:
        return False
    return pyotp.TOTP(secret).verify(cleaned, valid_window=1)


# ============================================================================
# AES-256-GCM Envelope Encryption (For Exchange API Keys & 2FA Secrets)
# ============================================================================


def _aesgcm_encrypt(key: bytes, plaintext: bytes, aad: bytes | None = None) -> bytes:
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return nonce + ciphertext


def _aesgcm_decrypt(key: bytes, blob: bytes, aad: bytes | None = None) -> bytes:
    if len(blob) < 28:
        raise ValueError("Invalid encrypted payload length")
    nonce, ciphertext = blob[:12], blob[12:]
    return AESGCM(key).decrypt(nonce, ciphertext, aad)


@dataclass(frozen=True)
class EncryptedExchangeSecrets:
    api_key_enc: bytes
    api_secret_enc: bytes
    passphrase_enc: bytes | None
    data_key_enc: bytes
    api_key_last4: str
    key_version: int = 1


@dataclass(frozen=True)
class DecryptedExchangeSecrets:
    api_key: str
    api_secret: str
    passphrase: str | None = None


class EnvelopeEncryptor:
    """Per-record Data Encryption Key (DEK) wrapped by Master Key (AES-256-GCM)."""

    def __init__(self, master_key: bytes | None = None, key_version: int = 1) -> None:
        self._master_key = master_key or get_settings().resolved_master_key_bytes()
        if len(self._master_key) != 32:
            raise ValueError("Master key must be exactly 32 bytes for AES-256-GCM")
        self.key_version = key_version

    def encrypt_text(self, plaintext: str, context: str = "generic") -> bytes:
        return _aesgcm_encrypt(
            self._master_key,
            plaintext.encode("utf-8"),
            aad=context.encode("utf-8"),
        )

    def decrypt_text(self, blob: bytes, context: str = "generic") -> str:
        raw = _aesgcm_decrypt(
            self._master_key,
            blob,
            aad=context.encode("utf-8"),
        )
        return raw.decode("utf-8")

    def encrypt_exchange_credentials(
        self,
        user_id: str,
        exchange_id: str,
        api_key: str,
        api_secret: str,
        passphrase: str | None = None,
    ) -> EncryptedExchangeSecrets:
        aad = f"{user_id}:{exchange_id.lower()}".encode("utf-8")
        dek = os.urandom(32)
        data_key_enc = _aesgcm_encrypt(self._master_key, dek, aad=aad)
        api_key_enc = _aesgcm_encrypt(dek, api_key.encode("utf-8"), aad=aad)
        api_secret_enc = _aesgcm_encrypt(dek, api_secret.encode("utf-8"), aad=aad)
        passphrase_enc = (
            _aesgcm_encrypt(dek, passphrase.encode("utf-8"), aad=aad)
            if passphrase
            else None
        )
        last4 = api_key[-4:] if len(api_key) >= 4 else api_key
        return EncryptedExchangeSecrets(
            api_key_enc=api_key_enc,
            api_secret_enc=api_secret_enc,
            passphrase_enc=passphrase_enc,
            data_key_enc=data_key_enc,
            api_key_last4=last4,
            key_version=self.key_version,
        )

    def decrypt_exchange_credentials(
        self,
        user_id: str,
        exchange_id: str,
        api_key_enc: bytes,
        api_secret_enc: bytes,
        data_key_enc: bytes,
        passphrase_enc: bytes | None = None,
    ) -> DecryptedExchangeSecrets:
        aad = f"{user_id}:{exchange_id.lower()}".encode("utf-8")
        dek = _aesgcm_decrypt(self._master_key, data_key_enc, aad=aad)
        api_key = _aesgcm_decrypt(dek, api_key_enc, aad=aad).decode("utf-8")
        api_secret = _aesgcm_decrypt(dek, api_secret_enc, aad=aad).decode("utf-8")
        passphrase = (
            _aesgcm_decrypt(dek, passphrase_enc, aad=aad).decode("utf-8")
            if passphrase_enc
            else None
        )
        return DecryptedExchangeSecrets(
            api_key=api_key,
            api_secret=api_secret,
            passphrase=passphrase,
        )
