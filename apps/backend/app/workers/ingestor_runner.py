from __future__ import annotations

import asyncio
import logging
from datetime import datetime

import ccxt.async_support as ccxt_async

from app.config import get_settings
from app.core.db import get_session_factory
from app.core.redis import close_redis, get_redis, publish_candle_closed, set_live_ticker
from app.modules.analytics.screener import compute_and_store_screener_snapshot
from app.modules.exchanges.ccxt_client import create_ccxt_exchange
from app.modules.intelligence.service import refresh_market_intelligence
from app.modules.market_data.service import backfill_ohlcv, load_candles_df, sync_market_pairs

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [INGESTOR] %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

SWING_TIMEFRAMES = ("15m", "1h", "4h", "1d")


async def bootstrap_market_data(
    clients: dict[str, ccxt_async.Exchange],
) -> list[str]:
    """Sync Spot pair rules & backfill initial OHLCV; returns list of reachable exchanges."""
    settings = get_settings()
    session_factory = get_session_factory()
    reachable: list[str] = []

    for exchange_id, client in clients.items():
        logger.info("Bootstrapping Spot pairs & OHLCV for %s...", exchange_id)
        async with session_factory() as db:
            synced = await sync_market_pairs(db, exchange_id, settings.symbol_list, client=client)
            if synced == 0:
                logger.warning(
                    "Exchange '%s' unreachable from current network (0 pairs synced). "
                    "Will skip until network/VPS allows access.",
                    exchange_id,
                )
                continue

            reachable.append(exchange_id)
            logger.info("Synced %d Spot pairs for %s — backfilling candles...", synced, exchange_id)
            total_candles = 0
            for symbol in settings.symbol_list:
                for tf in SWING_TIMEFRAMES:
                    limit = 500 if tf in ("4h", "1d") else 250
                    count = await backfill_ohlcv(
                        db, exchange_id, symbol, tf, limit=limit, client=client
                    )
                    total_candles += count
                    if tf in ("15m", "1h", "4h", "1d") and count > 0:
                        df = await load_candles_df(db, exchange_id, symbol, tf, limit=250)
                        await compute_and_store_screener_snapshot(db, exchange_id, symbol, tf, df)
                    await asyncio.sleep(0.1)
            logger.info(
                "Bootstrap complete for %s: %d candles stored & screener ready.",
                exchange_id,
                total_candles,
            )
    return reachable


async def poll_live_tickers_loop(
    clients: dict[str, ccxt_async.Exchange],
    reachable: list[str],
) -> None:
    """Continuously fetch live Bid/Ask/Last tickers for Fast Loop SL/TP & UI updates."""
    settings = get_settings()
    redis = get_redis()

    while True:
        for exchange_id in reachable:
            client = clients[exchange_id]
            try:
                tickers = await client.fetch_tickers(settings.symbol_list)
                for sym, t in tickers.items():
                    last = float(t.get("last") or t.get("close") or 0)
                    if last <= 0:
                        continue
                    bid = float(t.get("bid") or last)
                    ask = float(t.get("ask") or last)
                    vol_24h = float(t.get("quoteVolume") or 0)
                    chg = float(t.get("percentage") or 0)
                    await set_live_ticker(
                        redis,
                        exchange_id=exchange_id,
                        symbol=sym,
                        last=last,
                        bid=bid,
                        ask=ask,
                        volume_24h=vol_24h,
                        change_24h_pct=chg,
                    )
            except Exception as exc:
                logger.warning("Ticker poll error on %s: %s", exchange_id, exc)
        await asyncio.sleep(settings.ticker_poll_interval_seconds)


async def poll_candle_closes_loop(
    clients: dict[str, ccxt_async.Exchange],
    reachable: list[str],
) -> None:
    """Check for newly closed swing candles, update Screener, and publish to Engine."""
    settings = get_settings()
    redis = get_redis()
    session_factory = get_session_factory()
    last_published: dict[tuple[str, str, str], datetime] = {}

    while True:
        await asyncio.sleep(45)
        for exchange_id in reachable:
            client = clients[exchange_id]
            async with session_factory() as db:
                for symbol in settings.symbol_list:
                    for tf in SWING_TIMEFRAMES:
                        await backfill_ohlcv(
                            db, exchange_id, symbol, tf, limit=5, client=client
                        )
                        df = await load_candles_df(
                            db, exchange_id, symbol, tf, limit=250, closed_only=True
                        )
                        if df.empty:
                            continue
                        latest_ts = df.index[-1].to_pydatetime()
                        key = (exchange_id, symbol, tf)
                        if last_published.get(key) != latest_ts:
                            last_published[key] = latest_ts
                            await compute_and_store_screener_snapshot(
                                db, exchange_id, symbol, tf, df
                            )
                            await publish_candle_closed(
                                redis,
                                exchange_id=exchange_id,
                                symbol=symbol,
                                timeframe=tf,
                                open_time_iso=latest_ts.isoformat(),
                                close_price=float(df["close"].iloc[-1]),
                            )
                            logger.info(
                                "Candle closed & published: %s %s %s @ %s",
                                exchange_id,
                                symbol,
                                tf,
                                latest_ts.isoformat(),
                            )


async def poll_market_intelligence_loop() -> None:
    """Periodically refresh Fear & Greed, Global Macro, On-Chain TVL, Fundamentals & News Sentiment."""
    settings = get_settings()
    session_factory = get_session_factory()
    while True:
        try:
            async with session_factory() as db:
                await refresh_market_intelligence(db)
        except Exception as exc:
            logger.warning("Market intelligence refresh error: %s", exc)
        await asyncio.sleep(settings.intelligence_poll_interval_seconds)


async def main() -> None:
    settings = get_settings()
    logger.info("Starting Multi-Exchange Market Data Ingestor (%s)...", settings.exchange_list)
    clients = {
        ex: create_ccxt_exchange(ex, public_only=True)
        for ex in settings.exchange_list
    }
    try:
        reachable = await bootstrap_market_data(clients)
        tasks = [poll_market_intelligence_loop()]
        if reachable:
            logger.info("Active live ingestion exchanges: %s", reachable)
            tasks.extend(
                [
                    poll_live_tickers_loop(clients, reachable),
                    poll_candle_closes_loop(clients, reachable),
                ]
            )
        else:
            logger.warning("No CEX reachable right now; running Market Intelligence loop only.")
        await asyncio.gather(*tasks)
    finally:
        for client in clients.values():
            await client.close()
        await close_redis()


if __name__ == "__main__":
    asyncio.run(main())
