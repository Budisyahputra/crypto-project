from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from redis.asyncio import Redis

from app.config import get_settings

STREAM_CANDLE_CLOSED = "stream:candle_closed"
STREAM_ALERTS = "stream:alerts"
CHANNEL_LIVE_UPDATES = "pubsub:live_updates"

_redis_client: Redis | None = None


def get_redis() -> Redis:
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


def ticker_cache_key(exchange_id: str, symbol: str) -> str:
    return f"ticker:{exchange_id.lower()}:{symbol.upper()}"


async def set_live_ticker(
    redis: Redis,
    exchange_id: str,
    symbol: str,
    last: float,
    bid: float,
    ask: float,
    volume_24h: float = 0.0,
    change_24h_pct: float = 0.0,
) -> dict[str, Any]:
    payload = {
        "exchange_id": exchange_id.lower(),
        "symbol": symbol.upper(),
        "last": last,
        "bid": bid,
        "ask": ask,
        "volume_24h": volume_24h,
        "change_24h_pct": change_24h_pct,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    encoded = json.dumps(payload)
    await redis.set(ticker_cache_key(exchange_id, symbol), encoded, ex=300)
    await redis.publish(
        CHANNEL_LIVE_UPDATES,
        json.dumps({"type": "ticker", "data": payload}),
    )
    return payload


async def get_live_ticker(
    redis: Redis, exchange_id: str, symbol: str
) -> dict[str, Any] | None:
    raw = await redis.get(ticker_cache_key(exchange_id, symbol))
    if not raw:
        return None
    return json.loads(raw)


async def publish_candle_closed(
    redis: Redis,
    exchange_id: str,
    symbol: str,
    timeframe: str,
    open_time_iso: str,
    close_price: float,
) -> str:
    return await redis.xadd(
        STREAM_CANDLE_CLOSED,
        {
            "exchange_id": exchange_id.lower(),
            "symbol": symbol.upper(),
            "timeframe": timeframe,
            "open_time": open_time_iso,
            "close": str(close_price),
        },
        maxlen=10_000,
        approximate=True,
    )


async def publish_live_event(redis: Redis, event_type: str, data: dict[str, Any]) -> None:
    await redis.publish(
        CHANNEL_LIVE_UPDATES,
        json.dumps({"type": event_type, "data": data}, default=str),
    )


@asynccontextmanager
async def distributed_lock(
    redis: Redis, lock_key: str, ttl_seconds: int = 30
) -> AsyncIterator[bool]:
    """Acquire an atomic Redis SET NX EX lock to prevent duplicate bot orders."""
    token = uuid.uuid4().hex
    acquired = bool(await redis.set(lock_key, token, nx=True, ex=ttl_seconds))
    try:
        yield acquired
    finally:
        if acquired:
            # Safe release: only delete if lock still belongs to this token
            lua = (
                "if redis.call('get', KEYS[1]) == ARGV[1] "
                "then return redis.call('del', KEYS[1]) else return 0 end"
            )
            try:
                await redis.eval(lua, 1, lock_key, token)
            except Exception:
                pass
