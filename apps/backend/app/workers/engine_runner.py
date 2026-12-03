from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.config import get_settings
from app.core.db import get_session_factory
from app.core.models import BotInstance
from app.core.redis import STREAM_CANDLE_CLOSED, close_redis, get_redis
from app.modules.execution.orchestrator import (
    evaluate_bot_on_candle,
    monitor_open_positions_fast_loop,
    reconcile_live_positions,
)
from app.modules.market_data.service import load_candles_df

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [ENGINE] %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def slow_loop_candle_consumer() -> None:
    """Listen to Redis Stream `stream:candle_closed` and dispatch matching Spot Swing bots."""
    redis = get_redis()
    session_factory = get_session_factory()
    last_id = "$"

    logger.info("Slow Loop listening on Redis stream '%s'...", STREAM_CANDLE_CLOSED)
    while True:
        try:
            events = await redis.xread({STREAM_CANDLE_CLOSED: last_id}, count=20, block=5000)
            if not events:
                continue
            for _stream_name, entries in events:
                for entry_id, data in entries:
                    last_id = entry_id
                    ex_id = data.get("exchange_id", "")
                    symbol = data.get("symbol", "")
                    tf = data.get("timeframe", "")

                    async with session_factory() as db:
                        bots = (
                            await db.execute(
                                select(BotInstance).where(
                                    BotInstance.exchange_id == ex_id,
                                    BotInstance.symbol == symbol,
                                    BotInstance.timeframe == tf,
                                    BotInstance.lifecycle_status.in_(
                                        ["paper_running", "live_running"]
                                    ),
                                )
                            )
                        ).scalars().all()
                        if not bots:
                            continue

                        df = await load_candles_df(
                            db, ex_id, symbol, tf, limit=250, closed_only=True
                        )
                        for bot in bots:
                            try:
                                await evaluate_bot_on_candle(db, redis, bot, df)
                            except Exception as exc:
                                logger.exception("Error evaluating bot %s: %s", bot.id, exc)
        except Exception as exc:
            logger.warning("Slow loop Redis read error: %s", exc)
            await asyncio.sleep(3)


async def fast_loop_sl_tp_monitor() -> None:
    """Monitor open positions every 5s for Stop-Loss, Take-Profit, and Trailing Stop."""
    redis = get_redis()
    session_factory = get_session_factory()
    logger.info("Fast Loop SL/TP/Trailing monitor started (5s interval)...")

    while True:
        try:
            async with session_factory() as db:
                exits = await monitor_open_positions_fast_loop(db, redis)
                if exits:
                    logger.info("Fast Loop executed %d SL/TP/Trailing exit(s)", exits)
        except Exception as exc:
            logger.warning("Fast loop error: %s", exc)
        await asyncio.sleep(5)


async def live_reconciliation_loop() -> None:
    """Periodically reconcile Live Spot positions against real exchange balances."""
    settings = get_settings()
    session_factory = get_session_factory()
    logger.info(
        "Live Exchange Reconciler started (%ds interval)...",
        settings.reconcile_interval_seconds,
    )

    while True:
        await asyncio.sleep(settings.reconcile_interval_seconds)
        try:
            async with session_factory() as db:
                count = await reconcile_live_positions(db)
                if count:
                    logger.warning("Reconciled %d external live position change(s)", count)
        except Exception as exc:
            logger.warning("Reconciler loop error: %s", exc)


async def main() -> None:
    logger.info("Starting Spot Swing Execution Engine (Slow + Fast + Reconciler)...")
    try:
        await asyncio.gather(
            slow_loop_candle_consumer(),
            fast_loop_sl_tp_monitor(),
            live_reconciliation_loop(),
        )
    finally:
        await close_redis()


if __name__ == "__main__":
    asyncio.run(main())
