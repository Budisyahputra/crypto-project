from __future__ import annotations

import os
import pyotp
import pytest
from cryptography.exceptions import InvalidTag

from app.core.security import (
    EnvelopeEncryptor,
    generate_totp_secret,
    hash_password,
    verify_password,
    verify_totp_code,
)
from app.modules.exchanges.ccxt_client import build_broker_order_tag


def test_envelope_encryption_roundtrip_and_aad_isolation() -> None:
    enc = EnvelopeEncryptor(master_key=os.urandom(32))
    blob = enc.encrypt_exchange_credentials(
        user_id="user-123",
        exchange_id="okx",
        api_key="my-super-secret-key-9999",
        api_secret="ultra-secret-value",
        passphrase="okx-passphrase",
    )

    assert blob.api_key_last4 == "9999"
    assert blob.api_key_enc != b"my-super-secret-key-9999"

    decrypted = enc.decrypt_exchange_credentials(
        user_id="user-123",
        exchange_id="okx",
        api_key_enc=blob.api_key_enc,
        api_secret_enc=blob.api_secret_enc,
        data_key_enc=blob.data_key_enc,
        passphrase_enc=blob.passphrase_enc,
    )
    assert decrypted.api_key == "my-super-secret-key-9999"
    assert decrypted.api_secret == "ultra-secret-value"
    assert decrypted.passphrase == "okx-passphrase"

    # Cross-user or cross-exchange tampering MUST fail AES-GCM AAD check
    with pytest.raises(InvalidTag):
        enc.decrypt_exchange_credentials(
            user_id="attacker-user",
            exchange_id="okx",
            api_key_enc=blob.api_key_enc,
            api_secret_enc=blob.api_secret_enc,
            data_key_enc=blob.data_key_enc,
            passphrase_enc=blob.passphrase_enc,
        )


def test_argon2_password_and_totp_2fa() -> None:
    pw_hash = hash_password("StrongSpotPass!2026")
    assert verify_password("StrongSpotPass!2026", pw_hash) is True
    assert verify_password("WrongPass", pw_hash) is False

    secret = generate_totp_secret()
    valid_code = pyotp.TOTP(secret).now()
    assert verify_totp_code(secret, valid_code) is True
    assert verify_totp_code(secret, "000000") is False


def test_broker_order_tag_formatting_for_all_three_exchanges(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BINANCE_BROKER_ID", "BINLINK99")
    monkeypatch.setenv("BYBIT_BROKER_ID", "BYBIT88")
    monkeypatch.setenv("OKX_BROKER_ID", "OKX77")

    from app.config import get_settings

    get_settings.cache_clear()
    try:
        b_tag = build_broker_order_tag("binance", "12345678-abcd-ef00", 1733220000)
        assert b_tag.is_broker_tagged is True
        assert b_tag.client_order_id.startswith("x-BINLINK99")
        assert len(b_tag.client_order_id) <= 36

        by_tag = build_broker_order_tag("bybit", "12345678-abcd-ef00", 1733220000)
        assert by_tag.is_broker_tagged is True
        assert "orderLinkId" in by_tag.extra_params

        okx_tag = build_broker_order_tag("okx", "12345678-abcd-ef00", 1733220000)
        assert okx_tag.is_broker_tagged is True
        assert okx_tag.extra_params["tag"] == "OKX77"
        assert okx_tag.client_order_id.isalnum()
        assert len(okx_tag.client_order_id) <= 32
    finally:
        get_settings.cache_clear()
