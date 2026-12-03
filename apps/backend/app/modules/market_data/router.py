from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.db import get_db
from app.core.models import OHLCVCandle, User
from app.core.redis import get_live_ticker, get_redis
from app.modules.analytics.indicators import enrich_indicators
from app.modules.auth.deps import get_current_user
from app.modules.market_data.service import backfill_ohlcv, load_candles_df

router = APIRouter(prefix="/api/v1/market", tags=["market"])


@router.get("/meta")
async def market_meta() -> dict[str, object]:
    settings = get_settings()
    return {
        "exchanges": settings.exchange_list,
        "symbols": settings.symbol_list,
        "timeframes": ["15m", "1h", "4h", "1d"],
    }


@router.get("/tickers")
async def get_tickers(
    exchange_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    settings = get_settings()
    redis = get_redis()
    exchanges = [exchange_id.lower()] if exchange_id else settings.exchange_list
    tickers: list[dict[str, object]] = []

    for ex in exchanges:
        for sym in settings.symbol_list:
            cached = await get_live_ticker(redis, ex, sym)
            if cached:
                tickers.append(cached)
            else:
                # Fallback to most recent DB candle if ingestor hasn't warmed Redis yet
                row = (
                    await db.execute(
                        select(OHLCVCandle)
                        .where(
                            OHLCVCandle.exchange_id == ex,
                            OHLCVCandle.symbol == sym,
                        )
                        .order_by(desc(OHLCVCandle.open_time))
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if row:
                    tickers.append(
                        {
                            "exchange_id": ex,
                            "symbol": sym,
                            "last": float(row.close),
                            "bid": float(row.close),
                            "ask": float(row.close),
                            "volume_24h": float(row.quote_volume),
                            "change_24h_pct": 0.0,
                            "updated_at": row.open_time.isoformat(),
                        }
                    )
    return tickers


@router.get("/candles")
async def get_candles(
    exchange_id: Literal["binance", "bybit", "okx"] = Query(default="binance"),
    symbol: str = Query(default="BTC/USDT"),
    timeframe: Literal["15m", "1h", "4h", "1d"] = Query(default="4h"),
    limit: int = Query(default=200, ge=30, le=1000),
    include_indicators: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    df = await load_candles_df(
        db,
        exchange_id=exchange_id,
        symbol=symbol.upper(),
        timeframe=timeframe,
        limit=limit,
        closed_only=False,
    )
    if df.empty:
        # On-demand live backfill if pair isn't in DB yet
        await backfill_ohlcv(db, exchange_id, symbol.upper(), timeframe, limit=max(limit, 250))
        df = await load_candles_df(
            db,
            exchange_id=exchange_id,
            symbol=symbol.upper(),
            timeframe=timeframe,
            limit=limit,
            closed_only=False,
        )

    if df.empty:
        return {"exchange_id": exchange_id, "symbol": symbol.upper(), "timeframe": timeframe, "candles": []}

    enriched = enrich_indicators(df) if include_indicators else df
    candles = []
    for ts, row in enriched.iterrows():
        item: dict[str, object] = {
            "time": int(ts.timestamp()),
            "open": round(float(row["open"]), 6),
            "high": round(float(row["high"]), 6),
            "low": round(float(row["low"]), 6),
            "close": round(float(row["close"]), 6),
            "volume": round(float(row["volume"]), 4),
        }
        if include_indicators:
            for col in ("ema_20", "ema_50", "ema_200", "rsi_14", "macd_hist", "atr_14"):
                val = row.get(col)
                item[col] = None if val is None or val != val else round(float(val), 6)
        candles.append(item)

    return {
        "exchange_id": exchange_id,
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "candles": candles,
    }


@router.post("/backfill")
async def trigger_backfill(
    exchange_id: Literal["binance", "bybit", "okx"] = Query(default="binance"),
    symbol: str = Query(default="BTC/USDT"),
    timeframe: Literal["15m", "1h", "4h", "1d"] = Query(default="4h"),
    limit: int = Query(default=500, ge=50, le=1000),
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    inserted = await backfill_ohlcv(db, exchange_id, symbol.upper(), timeframe, limit=limit)
    return {
        "exchange_id": exchange_id,
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "candles_upserted": inserted,
    }
