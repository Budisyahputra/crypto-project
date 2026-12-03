from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any

import ccxt.async_support as ccxt_async

from app.config import get_settings

logger = logging.getLogger(__name__)

SUPPORTED_EXCHANGES = ("binance", "bybit", "okx")


@dataclass(frozen=True)
class ExchangePermissionReport:
    valid: bool
    can_read: bool
    can_spot_trade: bool
    withdraw_disabled: bool
    ip_restricted: bool
    message: str


@dataclass(frozen=True)
class BrokerOrderTag:
    client_order_id: str
    extra_params: dict[str, Any]
    broker_id_used: str | None
    is_broker_tagged: bool


def create_ccxt_exchange(
    exchange_id: str,
    api_key: str | None = None,
    api_secret: str | None = None,
    passphrase: str | None = None,
    testnet: bool = False,
    public_only: bool = False,
) -> ccxt_async.Exchange:
    """Create a Spot-only async CCXT client for Binance, Bybit, or OKX."""
    ex_id = exchange_id.lower().strip()
    if ex_id not in SUPPORTED_EXCHANGES:
        raise ValueError(f"Unsupported exchange: {exchange_id}")

    settings = get_settings()
    broker_id = settings.broker_id_for(ex_id)

    config: dict[str, Any] = {
        "enableRateLimit": True,
        "timeout": 15000,
        "options": {
            "defaultType": "spot",
            "fetchMarkets": ["spot"],
        },
    }
    if settings.exchange_http_proxy.strip():
        config["aiohttp_proxy"] = settings.exchange_http_proxy.strip()

    if api_key and api_secret:
        config["apiKey"] = api_key
        config["secret"] = api_secret
    if passphrase and ex_id == "okx":
        config["password"] = passphrase

    # Attach exchange-native broker attribution options when configured
    if broker_id:
        if ex_id == "bybit":
            config["headers"] = {"X-BAPI-REFERER": broker_id}
            config["options"]["brokerId"] = broker_id
        elif ex_id == "okx":
            config["options"]["brokerId"] = broker_id
        elif ex_id == "binance":
            config["options"]["broker"] = {"spot": broker_id}

    exchange_cls = getattr(ccxt_async, ex_id)
    client: ccxt_async.Exchange = exchange_cls(config)
    if testnet:
        client.set_sandbox_mode(True)
    elif public_only and ex_id == "binance" and settings.binance_public_api_url.strip():
        # Official Binance Market-Data-Only public host (https://data-api.binance.vision)
        base_url = settings.binance_public_api_url.strip().rstrip("/")
        client.urls["api"]["public"] = f"{base_url}/api/v3"
        client.urls["api"]["v1"] = f"{base_url}/api/v1"
        client.urls["api"]["v3"] = f"{base_url}/api/v3"
        client.options["fetchCurrencies"] = False
    return client


def build_broker_order_tag(
    exchange_id: str,
    bot_id: str,
    candle_ts_int: int,
    seq: int = 1,
) -> BrokerOrderTag:
    """
    Build a deterministic, idempotent clientOrderId AND attach exchange-specific
    Broker Rebate attribution tags (Binance Link / Bybit Broker / OKX Broker).
    """
    ex_id = exchange_id.lower()
    settings = get_settings()
    broker_id = settings.broker_id_for(ex_id)

    bot_short = re.sub(r"[^a-zA-Z0-9]", "", bot_id)[:8]
    nonce = uuid.uuid4().hex[:4]
    base_suffix = f"{bot_short}{candle_ts_int % 1000000}{seq}{nonce}"

    extra_params: dict[str, Any] = {}
    is_tagged = False

    if ex_id == "binance":
        if broker_id:
            # Binance Link Spot prefix: x-<BROKER_ID><unique> (max 36 chars)
            client_order_id = f"x-{broker_id}{base_suffix}"[:36]
            is_tagged = True
        else:
            client_order_id = f"sp{base_suffix}"[:36]
        extra_params["newClientOrderId"] = client_order_id

    elif ex_id == "bybit":
        client_order_id = f"sp{base_suffix}"[:36]
        extra_params["orderLinkId"] = client_order_id
        if broker_id:
            is_tagged = True

    elif ex_id == "okx":
        # OKX requires strictly alphanumeric clOrdId (<= 32 chars) and optional `tag`
        client_order_id = re.sub(r"[^a-zA-Z0-9]", "", f"sp{base_suffix}")[:32]
        extra_params["clOrdId"] = client_order_id
        if broker_id:
            extra_params["tag"] = broker_id[:16]
            is_tagged = True
    else:
        client_order_id = f"sp{base_suffix}"[:32]

    return BrokerOrderTag(
        client_order_id=client_order_id,
        extra_params=extra_params,
        broker_id_used=broker_id if is_tagged else None,
        is_broker_tagged=is_tagged,
    )


async def verify_exchange_api_permissions(
    exchange_id: str,
    api_key: str,
    api_secret: str,
    passphrase: str | None = None,
    testnet: bool = False,
) -> ExchangePermissionReport:
    """
    Verify API key validity and enforce NON-CUSTODIAL rule:
    Withdraw permissions MUST be disabled before Trade-Only keys are accepted.
    """
    ex_id = exchange_id.lower()
    client = create_ccxt_exchange(
        ex_id,
        api_key=api_key,
        api_secret=api_secret,
        passphrase=passphrase,
        testnet=testnet,
    )
    try:
        # Step 1: Confirm basic read access via spot balance
        await client.fetch_balance()

        if ex_id == "binance":
            if testnet:
                # Binance Spot Testnet does not expose sapi/apiRestrictions
                return ExchangePermissionReport(
                    valid=True,
                    can_read=True,
                    can_spot_trade=True,
                    withdraw_disabled=True,
                    ip_restricted=False,
                    message="Binance Spot Testnet key verified",
                )
            info = await client.sapi_get_account_apirestrictions()
            withdraw_enabled = bool(info.get("enableWithdrawals", True))
            can_spot = bool(info.get("enableSpotAndMarginTrading", False))
            ip_restricted = bool(info.get("ipRestrict", False))
            return ExchangePermissionReport(
                valid=True,
                can_read=True,
                can_spot_trade=can_spot,
                withdraw_disabled=not withdraw_enabled,
                ip_restricted=ip_restricted,
                message=(
                    "Binance API verified (Withdrawals disabled)"
                    if not withdraw_enabled
                    else "REJECTED: API key has withdrawal permission enabled"
                ),
            )

        if ex_id == "bybit":
            resp = await client.private_get_v5_user_query_api()
            res = resp.get("result", {}) if isinstance(resp, dict) else {}
            perms = res.get("permissions", {}) or {}
            wallet_perms = [str(p).lower() for p in (perms.get("Wallet", []) or [])]
            spot_perms = [str(p).lower() for p in (perms.get("Spot", []) or [])]
            has_withdraw = any("withdraw" in p for p in wallet_perms)
            can_spot = len(spot_perms) > 0 or int(res.get("readOnly", 1)) == 0
            ips = res.get("ips", []) or []
            ip_restricted = len(ips) > 0 and "*" not in ips
            return ExchangePermissionReport(
                valid=True,
                can_read=True,
                can_spot_trade=can_spot,
                withdraw_disabled=not has_withdraw,
                ip_restricted=ip_restricted,
                message=(
                    "Bybit API verified (Withdrawals disabled)"
                    if not has_withdraw
                    else "REJECTED: Bybit API key has withdrawal permission enabled"
                ),
            )

        if ex_id == "okx":
            resp = await client.private_get_account_config()
            data_list = resp.get("data", []) if isinstance(resp, dict) else []
            item = data_list[0] if data_list else {}
            perm_str = str(item.get("perm", "")).lower()
            has_withdraw = "withdraw" in perm_str
            can_spot = "trade" in perm_str
            ip_str = str(item.get("ip", "")).strip()
            ip_restricted = bool(ip_str)
            return ExchangePermissionReport(
                valid=True,
                can_read=True,
                can_spot_trade=can_spot,
                withdraw_disabled=not has_withdraw,
                ip_restricted=ip_restricted,
                message=(
                    "OKX API verified (Withdrawals disabled)"
                    if not has_withdraw
                    else "REJECTED: OKX API key has withdrawal permission enabled"
                ),
            )

        return ExchangePermissionReport(
            valid=False,
            can_read=False,
            can_spot_trade=False,
            withdraw_disabled=False,
            ip_restricted=False,
            message=f"Unsupported exchange: {exchange_id}",
        )
    except Exception as exc:
        logger.warning("Exchange API verification failed for %s: %s", ex_id, exc)
        return ExchangePermissionReport(
            valid=False,
            can_read=False,
            can_spot_trade=False,
            withdraw_disabled=False,
            ip_restricted=False,
            message=f"Exchange verification error: {exc}",
        )
    finally:
        await client.close()
