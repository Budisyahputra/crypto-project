from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pandas as pd
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import (
    BotInstance,
    EquitySnapshot,
    ExchangeConnection,
    MarketPair,
    Order,
    PaperBalance,
    Position,
    RiskAuditLog,
    StrategyDefinition,
    User,
)
from app.core.redis import distributed_lock, get_live_ticker, publish_live_event
from app.core.security import EnvelopeEncryptor
from app.modules.billing.service import get_user_entitlements
from app.modules.exchanges.ccxt_client import create_ccxt_exchange
from app.modules.execution.adapters import LiveCCXTAdapter, PaperExecutionAdapter
from app.modules.execution.risk_guard import RiskGuardEngine, RiskInput
from app.modules.market_data.service import TIMEFRAME_SECONDS
from app.modules.notifications.telegram import send_telegram_message
from app.modules.strategies.base import OpenPositionView, StrategyContext
from app.modules.strategies.registry import get_strategy_instance

logger = logging.getLogger(__name__)

_risk_guard = RiskGuardEngine()
_paper_adapter = PaperExecutionAdapter()
_live_adapter = LiveCCXTAdapter()


async def _load_market_filters(
    db: AsyncSession, exchange_id: str, symbol: str
) -> tuple[Decimal, Decimal]:
    pair = (
        await db.execute(
            select(MarketPair).where(
                MarketPair.exchange_id == exchange_id.lower(),
                MarketPair.symbol == symbol.upper(),
            )
        )
    ).scalar_one_or_none()
    if pair is None:
        return Decimal("10"), Decimal("0.00001")
    return pair.min_notional_quote, pair.step_size


async def _compute_bot_balances(
    db: AsyncSession, bot: BotInstance, conn: ExchangeConnection | None
) -> tuple[Decimal, Decimal]:
    """Return (available_quote_usd, available_base_qty) for Paper or Live Spot bot."""
    base_asset, quote_asset = bot.symbol.upper().split("/")
    if bot.execution_mode == "paper":
        rows = (
            await db.execute(
                select(PaperBalance).where(PaperBalance.bot_instance_id == bot.id)
            )
        ).scalars().all()
        bal_map = {r.asset.upper(): r.free_amount for r in rows}
        return bal_map.get(quote_asset, Decimal("0")), bal_map.get(base_asset, Decimal("0"))

    if conn is None:
        return Decimal("0"), Decimal("0")

    encryptor = EnvelopeEncryptor()
    creds = encryptor.decrypt_exchange_credentials(
        user_id=str(bot.user_id),
        exchange_id=conn.exchange_id,
        api_key_enc=conn.api_key_enc,
        api_secret_enc=conn.api_secret_enc,
        data_key_enc=conn.data_key_enc,
        passphrase_enc=conn.passphrase_enc,
    )
    client = create_ccxt_exchange(
        conn.exchange_id,
        api_key=creds.api_key,
        api_secret=creds.api_secret,
        passphrase=creds.passphrase,
        testnet=(conn.mode == "testnet"),
    )
    try:
        raw = await client.fetch_balance()
        free = raw.get("free", {}) or {}
        quote_free = Decimal(str(free.get(quote_asset, 0) or 0))
        base_free = Decimal(str(free.get(base_asset, 0) or 0))
        return min(quote_free, bot.allocated_quote_usd), base_free
    finally:
        await client.close()


async def _compute_drawdown_metrics(
    db: AsyncSession, bot: BotInstance, current_equity: Decimal
) -> tuple[Decimal, Decimal]:
    """Return (daily_loss_pct, total_drawdown_pct) using realized daily PnL and HWM."""
    day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    daily_pnl = (
        await db.execute(
            select(func.coalesce(func.sum(Position.realized_pnl_usd), Decimal("0"))).where(
                Position.bot_instance_id == bot.id,
                Position.status == "closed",
                Position.closed_at >= day_start,
            )
        )
    ).scalar_one()
    daily_loss_pct = (
        max(Decimal("0"), (-daily_pnl / bot.allocated_quote_usd) * Decimal("100"))
        if bot.allocated_quote_usd > 0
        else Decimal("0")
    )

    state = dict(bot.runtime_state or {})
    hwm = Decimal(str(state.get("high_water_mark_usd") or bot.allocated_quote_usd))
    if current_equity > hwm:
        hwm = current_equity
        state["high_water_mark_usd"] = str(hwm)
        bot.runtime_state = state

    total_dd_pct = (
        max(Decimal("0"), ((hwm - current_equity) / hwm) * Decimal("100"))
        if hwm > 0
        else Decimal("0")
    )
    return daily_loss_pct, total_dd_pct


async def evaluate_bot_on_candle(
    db: AsyncSession,
    redis: Redis,
    bot: BotInstance,
    candles_df: pd.DataFrame,
) -> None:
    """Slow Loop: Evaluate bot strategy on confirmed closed swing candle."""
    if candles_df.empty:
        return

    latest_ts = candles_df.index[-1].to_pydatetime()
    candle_ts_int = int(latest_ts.timestamp())
    lock_key = f"lock:bot:{bot.id}:{candle_ts_int}"

    async with distributed_lock(redis, lock_key, ttl_seconds=60) as acquired:
        if not acquired:
            return

        state = dict(bot.runtime_state or {})
        if state.get("last_processed_candle_ts") == candle_ts_int:
            return

        user = (await db.execute(select(User).where(User.id == bot.user_id))).scalar_one()
        strat_def = (
            await db.execute(
                select(StrategyDefinition).where(StrategyDefinition.id == bot.strategy_id)
            )
        ).scalar_one()
        open_pos = (
            await db.execute(
                select(Position).where(
                    Position.bot_instance_id == bot.id,
                    Position.status == "open",
                )
            )
        ).scalar_one_or_none()
        conn = (
            (
                await db.execute(
                    select(ExchangeConnection).where(
                        ExchangeConnection.id == bot.exchange_connection_id
                    )
                )
            ).scalar_one_or_none()
            if bot.exchange_connection_id
            else None
        )

        quote_avail, base_avail = await _compute_bot_balances(db, bot, conn)
        ref_close = Decimal(str(round(float(candles_df["close"].iloc[-1]), 8)))

        ticker = await get_live_ticker(redis, bot.exchange_id, bot.symbol)
        cur_price = Decimal(str(ticker["last"])) if ticker else ref_close
        bid = Decimal(str(ticker["bid"])) if ticker else ref_close
        ask = Decimal(str(ticker["ask"])) if ticker else ref_close
        price_ts = (
            datetime.fromisoformat(ticker["updated_at"])
            if ticker and ticker.get("updated_at")
            else datetime.now(timezone.utc)
        )

        # Record Equity Snapshot for dashboard equity curve
        pos_val = (open_pos.quantity * cur_price) if open_pos else Decimal("0")
        total_equity = quote_avail + pos_val
        unrealized = (pos_val - open_pos.cost_quote_usd) if open_pos else Decimal("0")
        daily_loss_pct, total_dd_pct = await _compute_drawdown_metrics(db, bot, total_equity)

        db.add(
            EquitySnapshot(
                snapshot_time=datetime.now(timezone.utc),
                bot_instance_id=bot.id,
                user_id=bot.user_id,
                execution_mode=bot.execution_mode,
                total_equity_usd=total_equity,
                cash_quote_usd=quote_avail,
                position_value_usd=pos_val,
                unrealized_pnl_usd=unrealized,
                realized_pnl_usd=Decimal("0"),
                drawdown_pct=total_dd_pct,
            )
        )

        # Count filled buy tranches if position is open
        tranches = 1
        if open_pos is not None:
            tranches = int(
                (
                    await db.execute(
                        select(func.count(Order.id)).where(
                            Order.position_id == open_pos.id,
                            Order.side == "buy",
                            Order.status == "filled",
                        )
                    )
                ).scalar_one()
                or 1
            )

        pos_view = (
            OpenPositionView(
                entry_price_avg=open_pos.entry_price_avg,
                quantity=open_pos.quantity,
                cost_quote_usd=open_pos.cost_quote_usd,
                stop_loss_price=open_pos.stop_loss_price,
                take_profit_price=open_pos.take_profit_price,
                highest_price_seen=open_pos.highest_price_seen,
                tranches_filled=tranches,
            )
            if open_pos
            else None
        )

        strategy = get_strategy_instance(strat_def.strategy_type)
        signal = strategy.evaluate(
            StrategyContext(
                symbol=bot.symbol,
                timeframe=bot.timeframe,
                candles=candles_df,
                position=pos_view,
                available_quote_usd=quote_avail,
                params=bot.strategy_params or strat_def.default_params_json,
            )
        )

        state["last_processed_candle_ts"] = candle_ts_int
        bot.runtime_state = state

        if signal.action == "HOLD":
            await db.commit()
            return

        db.add(
            RiskAuditLog(
                user_id=bot.user_id,
                bot_instance_id=bot.id,
                event_type="signal_generated",
                severity="info",
                summary=f"{signal.action} signal on {bot.symbol} ({bot.timeframe}): {signal.reason}",
                payload_json={"confidence": signal.confidence},
            )
        )

        ent = await get_user_entitlements(db, bot.user_id)
        min_notional, step_size = await _load_market_filters(db, bot.exchange_id, bot.symbol)
        cooldown_until = (
            datetime.fromisoformat(state["cooldown_until"])
            if state.get("cooldown_until")
            else None
        )

        decision = _risk_guard.evaluate(
            RiskInput(
                action=signal.action,
                execution_mode=bot.execution_mode,  # type: ignore[arg-type]
                lifecycle_status=bot.lifecycle_status,
                global_kill_switch=user.global_kill_switch,
                plan_allow_live=ent.allow_live_trading,
                active_live_bots=ent.active_live_bots,
                max_live_bots=ent.max_live_bots,
                entitlements_enforced=ent.enforced,
                cooldown_until=cooldown_until,
                daily_loss_pct=daily_loss_pct,
                max_daily_loss_pct=bot.max_daily_loss_pct,
                total_drawdown_pct=total_dd_pct,
                max_drawdown_pct=bot.max_drawdown_pct,
                allocated_quote_usd=bot.allocated_quote_usd,
                available_quote_usd=quote_avail,
                available_base_qty=open_pos.quantity if open_pos else base_avail,
                max_position_pct=bot.max_position_pct,
                allocation_fraction=signal.allocation_fraction,
                min_notional_quote=min_notional,
                step_size=step_size,
                stop_loss_pct=bot.stop_loss_pct,
                take_profit_pct=bot.take_profit_pct,
                suggested_sl_price=signal.suggested_sl_price,
                suggested_tp_price=signal.suggested_tp_price,
                current_price=cur_price,
                reference_close=ref_close,
                price_timestamp=price_ts,
                bid=bid,
                ask=ask,
            )
        )

        if not decision.approved:
            db.add(
                RiskAuditLog(
                    user_id=bot.user_id,
                    bot_instance_id=bot.id,
                    event_type="risk_rejected",
                    severity="critical" if decision.should_pause_bot else "warn",
                    summary=f"Order blocked by {decision.failed_gate}: {decision.reason}",
                    payload_json={"action": signal.action, "gate": decision.failed_gate},
                )
            )
            if decision.should_pause_bot:
                bot.lifecycle_status = "paused"
                bot.pause_reason = decision.reason
            await db.commit()
            if decision.should_pause_bot:
                await send_telegram_message(
                    f"<b>CIRCUIT BREAKER PAUSED BOT</b>\nBot: <code>{bot.name}</code> ({bot.symbol})\nReason: {decision.reason}",
                    chat_id=user.telegram_chat_id,
                )
            return

        side = "buy" if signal.action == "BUY" else "sell"
        if bot.execution_mode == "paper":
            outcome = await _paper_adapter.execute_order(
                db=db,
                bot=bot,
                side=side,
                qty=decision.order_qty,
                reference_price=cur_price,
                bid=bid,
                ask=ask,
                candle_ts_int=candle_ts_int,
                stop_loss_price=decision.stop_loss_price,
                take_profit_price=decision.take_profit_price,
                close_reason="signal",
            )
        else:
            if conn is None:
                return
            outcome = await _live_adapter.execute_order(
                db=db,
                bot=bot,
                conn=conn,
                side=side,
                qty=decision.order_qty,
                reference_price=cur_price,
                candle_ts_int=candle_ts_int,
                stop_loss_price=decision.stop_loss_price,
                take_profit_price=decision.take_profit_price,
                close_reason="signal",
            )

        if outcome.success:
            await publish_live_event(
                redis,
                "order_filled",
                {
                    "bot_id": str(bot.id),
                    "mode": bot.execution_mode,
                    "symbol": bot.symbol,
                    "side": side,
                    "fill_price": float(outcome.fill_price),
                    "qty": float(outcome.filled_qty),
                    "pnl_usd": float(outcome.realized_pnl_usd),
                },
            )
            await send_telegram_message(
                f"<b>[{bot.execution_mode.upper()}] {side.upper()} FILLED</b>\n"
                f"Bot: <code>{bot.name}</code> | {bot.symbol} ({bot.exchange_id.upper()})\n"
                f"Qty: {outcome.filled_qty:.6f} @ <b>{outcome.fill_price:.4f}</b>\n"
                f"Reason: {signal.reason}",
                chat_id=user.telegram_chat_id,
            )


async def monitor_open_positions_fast_loop(db: AsyncSession, redis: Redis) -> int:
    """
    Fast Loop (every 5s):
    Protects open Spot swing positions against flash crashes without waiting for 4h/1d candle close.
    Updates highest_price_seen -> ratchets Trailing Stop -> executes SL/TP immediately.
    """
    rows = (
        await db.execute(
            select(Position, BotInstance, User)
            .join(BotInstance, BotInstance.id == Position.bot_instance_id)
            .join(User, User.id == Position.user_id)
            .where(
                Position.status == "open",
                BotInstance.lifecycle_status.in_(["paper_running", "live_running"]),
            )
        )
    ).all()

    exits_triggered = 0
    for pos, bot, user in rows:
        ticker = await get_live_ticker(redis, bot.exchange_id, bot.symbol)
        if not ticker:
            continue

        last_px = Decimal(str(ticker["last"]))
        bid_px = Decimal(str(ticker["bid"]))
        ask_px = Decimal(str(ticker["ask"]))

        # Ratchet Trailing Stop upward when price prints new high
        if pos.highest_price_seen is None or last_px > pos.highest_price_seen:
            pos.highest_price_seen = last_px
            if bot.trailing_stop_pct and bot.trailing_stop_pct > 0:
                new_trail = (
                    last_px * (Decimal("1") - bot.trailing_stop_pct / Decimal("100"))
                ).quantize(Decimal("0.00000001"))
                if pos.stop_loss_price is None or new_trail > pos.stop_loss_price:
                    pos.stop_loss_price = new_trail

        trigger_reason: str | None = None
        if pos.stop_loss_price is not None and last_px <= pos.stop_loss_price:
            trigger_reason = (
                "trailing_stop" if pos.stop_loss_price > pos.entry_price_avg else "stop_loss"
            )
        elif pos.take_profit_price is not None and last_px >= pos.take_profit_price:
            trigger_reason = "take_profit"

        if trigger_reason is None:
            continue

        lock_key = f"lock:exit:{pos.id}"
        async with distributed_lock(redis, lock_key, ttl_seconds=30) as acquired:
            if not acquired:
                continue

            ts_int = int(datetime.now(timezone.utc).timestamp())
            if bot.execution_mode == "paper":
                outcome = await _paper_adapter.execute_order(
                    db=db,
                    bot=bot,
                    side="sell",
                    qty=pos.quantity,
                    reference_price=last_px,
                    bid=bid_px,
                    ask=ask_px,
                    candle_ts_int=ts_int,
                    close_reason=trigger_reason,
                )
            else:
                conn = (
                    await db.execute(
                        select(ExchangeConnection).where(
                            ExchangeConnection.id == bot.exchange_connection_id
                        )
                    )
                ).scalar_one_or_none()
                if conn is None:
                    continue
                outcome = await _live_adapter.execute_order(
                    db=db,
                    bot=bot,
                    conn=conn,
                    side="sell",
                    qty=pos.quantity,
                    reference_price=last_px,
                    candle_ts_int=ts_int,
                    close_reason=trigger_reason,
                )

            if outcome.success:
                exits_triggered += 1
                # Apply post-SL cooldown to prevent revenge re-entry in choppy whipsaws
                if trigger_reason == "stop_loss" and bot.cooldown_candles > 0:
                    tf_sec = TIMEFRAME_SECONDS.get(bot.timeframe, 14400)
                    cd_until = datetime.now(timezone.utc) + timedelta(
                        seconds=tf_sec * bot.cooldown_candles
                    )
                    state = dict(bot.runtime_state or {})
                    state["cooldown_until"] = cd_until.isoformat()
                    bot.runtime_state = state
                    await db.commit()

                await send_telegram_message(
                    f"<b>[{bot.execution_mode.upper()}] {trigger_reason.upper()} TRIGGERED</b>\n"
                    f"Bot: <code>{bot.name}</code> | {bot.symbol}\n"
                    f"Exit: <b>{outcome.fill_price:.4f}</b> | Realized PnL: <b>{outcome.realized_pnl_usd:+.2f} USDT</b>",
                    chat_id=user.telegram_chat_id,
                )

    await db.commit()
    return exits_triggered


async def reconcile_live_positions(db: AsyncSession) -> int:
    """
    60s Reconciliation Worker:
    Detects external/manual Spot sells or native exchange SL fills so DB never drifts from exchange reality.
    """
    rows = (
        await db.execute(
            select(Position, BotInstance, ExchangeConnection, User)
            .join(BotInstance, BotInstance.id == Position.bot_instance_id)
            .join(ExchangeConnection, ExchangeConnection.id == BotInstance.exchange_connection_id)
            .join(User, User.id == Position.user_id)
            .where(
                Position.status == "open",
                Position.execution_mode == "live",
            )
        )
    ).all()

    reconciled = 0
    for pos, bot, conn, user in rows:
        base_asset = bot.symbol.upper().split("/")[0]
        encryptor = EnvelopeEncryptor()
        creds = encryptor.decrypt_exchange_credentials(
            user_id=str(bot.user_id),
            exchange_id=conn.exchange_id,
            api_key_enc=conn.api_key_enc,
            api_secret_enc=conn.api_secret_enc,
            data_key_enc=conn.data_key_enc,
            passphrase_enc=conn.passphrase_enc,
        )
        client = create_ccxt_exchange(
            conn.exchange_id,
            api_key=creds.api_key,
            api_secret=creds.api_secret,
            passphrase=creds.passphrase,
            testnet=(conn.mode == "testnet"),
        )
        try:
            bal = await client.fetch_balance()
            actual_total = Decimal(str((bal.get("total") or {}).get(base_asset, 0) or 0))
            if actual_total < (pos.quantity * Decimal("0.20")):
                pos.status = "closed"
                pos.close_reason = "reconciled_external"
                pos.closed_at = datetime.now(timezone.utc)
                db.add(
                    RiskAuditLog(
                        user_id=bot.user_id,
                        bot_instance_id=bot.id,
                        event_type="reconcile_mismatch",
                        severity="warn",
                        summary=(
                            f"Reconciled external close on {bot.exchange_id} {bot.symbol}: "
                            f"DB expected {pos.quantity:.6f} {base_asset}, exchange holds {actual_total:.6f}"
                        ),
                        payload_json={"expected_qty": float(pos.quantity), "actual_qty": float(actual_total)},
                    )
                )
                reconciled += 1
                await send_telegram_message(
                    f"<b>RECONCILIATION NOTICE</b>\nBot <code>{bot.name}</code> ({bot.symbol}) position was closed externally on {bot.exchange_id.upper()} (native SL or manual sell). DB synced.",
                    chat_id=user.telegram_chat_id,
                )
        except Exception as exc:
            logger.warning("Reconciliation check error for bot %s: %s", bot.id, exc)
        finally:
            await client.close()

    if reconciled:
        await db.commit()
    return reconciled
