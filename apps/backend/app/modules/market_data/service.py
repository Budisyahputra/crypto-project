from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import MarketPair, OHLCVCandle
from app.modules.exchanges.ccxt_client import create_ccxt_exchange

logger = logging.getLogger(__name__)

TIMEFRAME_SECONDS = {
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}

PANDAS_RESAMPLE_MAP = {
    "15m": "15min",
    "1h": "1h",
    "4h": "4h",
    "1d": "1D",
}


async def sync_market_pairs(
    db: AsyncSession,
    exchange_id: str,
    symbols: list[str],
    client: object | None = None,
) -> int:
    """Sync exchange lot/step/tick size and fees for tracked Spot pairs."""
    owns_client = client is None
    ex_client = client or create_ccxt_exchange(exchange_id, public_only=True)
    synced = 0
    try:
        markets = await ex_client.load_markets()  # type: ignore[attr-defined]
        for symbol in symbols:
            m = markets.get(symbol)
            if not m or not m.get("spot", True):
                continue
            limits = m.get("limits", {}) or {}
            precision = m.get("precision", {}) or {}
            cost_min = (limits.get("cost") or {}).get("min") or 10
            amt_min = (limits.get("amount") or {}).get("min") or 0.00001
            step = precision.get("amount") or amt_min or 0.00001
            tick = precision.get("price") or 0.01
            if isinstance(step, int) and step > 0:
                step = 10 ** (-step)
            if isinstance(tick, int) and tick > 0:
                tick = 10 ** (-tick)

            stmt = (
                pg_insert(MarketPair)
                .values(
                    exchange_id=exchange_id.lower(),
                    symbol=symbol.upper(),
                    base_asset=str(m.get("base", symbol.split("/")[0])),
                    quote_asset=str(m.get("quote", symbol.split("/")[1])),
                    min_notional_quote=Decimal(str(cost_min)),
                    min_qty=Decimal(str(amt_min)),
                    step_size=Decimal(str(step)),
                    tick_size=Decimal(str(tick)),
                    maker_fee_rate=Decimal(str(m.get("maker") or 0.001)),
                    taker_fee_rate=Decimal(str(m.get("taker") or 0.001)),
                    is_active=bool(m.get("active", True)),
                )
                .on_conflict_do_update(
                    constraint="uq_market_pair",
                    set_={
                        "min_notional_quote": Decimal(str(cost_min)),
                        "min_qty": Decimal(str(amt_min)),
                        "step_size": Decimal(str(step)),
                        "tick_size": Decimal(str(tick)),
                        "maker_fee_rate": Decimal(str(m.get("maker") or 0.001)),
                        "taker_fee_rate": Decimal(str(m.get("taker") or 0.001)),
                        "is_active": bool(m.get("active", True)),
                    },
                )
            )
            await db.execute(stmt)
            synced += 1
        await db.commit()
    except Exception as exc:
        logger.warning("Failed to sync market_pairs for %s: %s", exchange_id, exc)
        await db.rollback()
    finally:
        if owns_client:
            await ex_client.close()  # type: ignore[attr-defined]
    return synced


async def backfill_ohlcv(
    db: AsyncSession,
    exchange_id: str,
    symbol: str,
    timeframe: str = "4h",
    limit: int = 500,
    client: object | None = None,
) -> int:
    """Fetch historical OHLCV candles from CEX via CCXT and upsert into TimescaleDB."""
    owns_client = client is None
    ex_client = client or create_ccxt_exchange(exchange_id, public_only=True)
    tf_sec = TIMEFRAME_SECONDS.get(timeframe, 3600)
    now_ts = datetime.now(timezone.utc).timestamp()

    try:
        raw_candles = await ex_client.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)  # type: ignore[attr-defined]
        if not raw_candles:
            return 0

        rows: list[dict[str, object]] = []
        for candle in raw_candles:
            ts_ms, o, h, low, c, vol = candle[:6]
            open_dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
            is_closed = (ts_ms / 1000.0 + tf_sec) <= now_ts
            close_dec = Decimal(str(c))
            vol_dec = Decimal(str(vol))
            rows.append(
                {
                    "open_time": open_dt,
                    "exchange_id": exchange_id.lower(),
                    "symbol": symbol.upper(),
                    "timeframe": timeframe,
                    "open": Decimal(str(o)),
                    "high": Decimal(str(h)),
                    "low": Decimal(str(low)),
                    "close": close_dec,
                    "volume": vol_dec,
                    "quote_volume": close_dec * vol_dec,
                    "is_closed": is_closed,
                }
            )

        stmt = pg_insert(OHLCVCandle).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["exchange_id", "symbol", "timeframe", "open_time"],
            set_={
                "open": stmt.excluded.open,
                "high": stmt.excluded.high,
                "low": stmt.excluded.low,
                "close": stmt.excluded.close,
                "volume": stmt.excluded.volume,
                "quote_volume": stmt.excluded.quote_volume,
                "is_closed": stmt.excluded.is_closed,
            },
        )
        await db.execute(stmt)
        await db.commit()
        return len(rows)
    except Exception as exc:
        logger.warning(
            "OHLCV backfill failed for %s %s %s: %s",
            exchange_id,
            symbol,
            timeframe,
            exc,
        )
        await db.rollback()
        return 0
    finally:
        if owns_client:
            await ex_client.close()  # type: ignore[attr-defined]


async def load_candles_df(
    db: AsyncSession,
    exchange_id: str,
    symbol: str,
    timeframe: str = "4h",
    limit: int = 350,
    closed_only: bool = True,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> pd.DataFrame:
    """Load OHLCV candles from TimescaleDB as a chronologically sorted DataFrame."""
    query = select(OHLCVCandle).where(
        OHLCVCandle.exchange_id == exchange_id.lower(),
        OHLCVCandle.symbol == symbol.upper(),
        OHLCVCandle.timeframe == timeframe,
    )
    if closed_only:
        query = query.where(OHLCVCandle.is_closed.is_(True))
    if start_time is not None:
        query = query.where(OHLCVCandle.open_time >= start_time)
    if end_time is not None:
        query = query.where(OHLCVCandle.open_time <= end_time)

    query = query.order_by(OHLCVCandle.open_time.desc()).limit(limit)
    rows = (await db.execute(query)).scalars().all()
    if not rows:
        return pd.DataFrame(
            columns=["open_time", "open", "high", "low", "close", "volume", "quote_volume"]
        )

    rows = list(reversed(rows))
    data = [
        {
            "open_time": r.open_time,
            "open": float(r.open),
            "high": float(r.high),
            "low": float(r.low),
            "close": float(r.close),
            "volume": float(r.volume),
            "quote_volume": float(r.quote_volume),
        }
        for r in rows
    ]
    df = pd.DataFrame(data)
    df["open_time"] = pd.to_datetime(df["open_time"], utc=True)
    df = df.set_index("open_time").sort_index()
    return df
