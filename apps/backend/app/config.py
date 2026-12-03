from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "staging", "production"] = "development"
    app_name: str = "SwingPulse Crypto"

    # Database & Redis
    database_url: str = (
        "postgresql+asyncpg://cryptobot:cryptobot_dev_pass@db:5432/crypto_platform"
    )
    redis_url: str = "redis://redis:6379/0"

    # Security & Encryption
    jwt_secret_key: str = "dev-only-jwt-secret-change-me-immediately-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_refresh_token_expire_days: int = 14
    encryption_master_key: str = "dev-only-master-key-change-in-production"

    # Personal Owner Bootstrap (auto-created on API startup if absent)
    owner_email: str = "owner@localhost.dev"
    owner_password: str = "OwnerPass123!"
    owner_display_name: str = "Owner Trader"

    # Global CEX Ingestion (Binance, Bybit, OKX Spot)
    enabled_exchanges: str = "binance,bybit,okx"
    binance_public_api_url: str = "https://data-api.binance.vision"
    exchange_http_proxy: str = ""
    tracked_symbols: str = (
        "BTC/USDT,ETH/USDT,SOL/USDT,BNB/USDT,XRP/USDT,AVAX/USDT,LINK/USDT,SUI/USDT"
    )
    ingestion_base_timeframe: str = "15m"
    backfill_candle_limit: int = 500
    ticker_poll_interval_seconds: int = 5
    reconcile_interval_seconds: int = 60

    # Exchange Broker Rebate Program IDs
    binance_broker_id: str = ""
    bybit_broker_id: str = ""
    okx_broker_id: str = ""
    estimated_rebate_share: float = Field(default=0.25, ge=0.0, le=1.0)

    # Risk & Market Sanity Defaults
    max_price_staleness_seconds: int = 45
    max_single_tick_deviation_pct: float = 12.0
    default_paper_fee_bps: float = 10.0
    default_paper_slippage_bps: float = 5.0

    # Telegram Notifications
    telegram_bot_token: str = ""
    telegram_default_chat_id: str = ""

    # Optional AI Market Brief Upgrade (Gemini API via official google-genai SDK)
    gemini_api_key: str = ""
    gemini_brief_model: str = "gemini-4-hydrogen"
    gemini_sentiment_model: str = "gemini-3.5-flash-lite"
    intelligence_poll_interval_seconds: int = 600

    # SaaS Mode Flags (false in personal mode -> true when opening public SaaS)
    saas_enforce_entitlements: bool = False
    paddle_webhook_secret: str = ""
    lemonsqueezy_webhook_secret: str = ""

    # CORS
    cors_origins: str = "http://localhost:3000,http://localhost,http://127.0.0.1:3000"

    @property
    def exchange_list(self) -> list[str]:
        return [
            item.strip().lower()
            for item in self.enabled_exchanges.split(",")
            if item.strip()
        ]

    @property
    def symbol_list(self) -> list[str]:
        return [
            item.strip().upper()
            for item in self.tracked_symbols.split(",")
            if item.strip()
        ]

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def broker_id_for(self, exchange_id: str) -> str | None:
        mapping = {
            "binance": self.binance_broker_id.strip(),
            "bybit": self.bybit_broker_id.strip(),
            "okx": self.okx_broker_id.strip(),
        }
        value = mapping.get(exchange_id.lower(), "")
        return value or None

    def resolved_master_key_bytes(self) -> bytes:
        """Return a guaranteed 32-byte AES-256 master key from base64 or arbitrary string."""
        raw = self.encryption_master_key.strip()
        try:
            decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
            if len(decoded) == 32:
                return decoded
        except Exception:
            pass
        return hashlib.sha256(raw.encode("utf-8")).digest()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
