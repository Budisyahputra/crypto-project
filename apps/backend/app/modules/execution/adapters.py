from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.models import (
    BotInstance,
    ExchangeConnection,
    Order,
    PaperBalance,
    Position,
    RiskAuditLog,
)
from app.core.security import EnvelopeEncryptor
from app.modules.exchanges.ccxt_client import build_broker_order_tag, create_ccxt_exchange

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExecutionOutcome:
    success: bool
    order_id: str | None
    client_order_id: str
    fill_price: Decimal
    filled_qty: Decimal
    fee_usd: Decimal
    realized_pnl_usd: Decimal = Decimal("0")
    error: str | None = None


def _split_symbol(symbol: str) -> tuple[str, str]:
    base, quote = symbol.upper().split("/")
    return base, quote


async def _get_or_create_paper_balance(
    db: AsyncSession, bot: BotInstance, asset: str
) -> PaperBalance:
    bal = (
        await db.execute(
            select(PaperBalance).where(
                PaperBalance.bot_instance_id == bot.id,
                PaperBalance.asset == asset.upper(),
            )
        )
    ).scalar_one_or_none()
    if bal is None:
        bal = PaperBalance(
            user_id=bot.user_id,
            bot_instance_id=bot.id,
            asset=asset.upper(),
            free_amount=Decimal("0"),
            locked_amount=Decimal("0"),
        )
        db.add(bal)
        await db.flush()
    return bal


class PaperExecutionAdapter:
    """
    Realistic Spot Paper Broker:
    - Uses live orderbook Bid (for SELL) / Ask (for BUY)
    - Applies configurable slippage_bps and taker fee_bps
    - Atomically updates paper_balances, positions, orders, and audit log
    """

    async def execute_order(
        self,
        db: AsyncSession,
        bot: BotInstance,
        side: Literal["buy", "sell"],
        qty: Decimal,
        reference_price: Decimal,
        bid: Decimal | None,
        ask: Decimal | None,
        candle_ts_int: int,
        stop_loss_price: Decimal | None = None,
        take_profit_price: Decimal | None = None,
        close_reason: str = "signal",
    ) -> ExecutionOutcome:
        settings = get_settings()
        base_asset, quote_asset = _split_symbol(bot.symbol)
        tag = build_broker_order_tag(bot.exchange_id, str(bot.id), candle_ts_int)

        slip_rate = Decimal(str(settings.default_paper_slippage_bps)) / Decimal("10000")
        fee_rate = Decimal(str(settings.default_paper_fee_bps)) / Decimal("10000")

        if side == "buy":
            base_px = ask if (ask and ask > 0) else reference_price
            fill_price = (base_px * (Decimal("1") + slip_rate)).quantize(Decimal("0.00000001"))
        else:
            base_px = bid if (bid and bid > 0) else reference_price
            fill_price = (base_px * (Decimal("1") - slip_rate)).quantize(Decimal("0.00000001"))

        notional = (qty * fill_price).quantize(Decimal("0.00000001"))
        fee_usd = (notional * fee_rate).quantize(Decimal("0.00000001"))

        quote_bal = await _get_or_create_paper_balance(db, bot, quote_asset)
        base_bal = await _get_or_create_paper_balance(db, bot, base_asset)

        open_pos = (
            await db.execute(
                select(Position).where(
                    Position.bot_instance_id == bot.id,
                    Position.status == "open",
                )
            )
        ).scalar_one_or_none()

        realized_pnl = Decimal("0")
        if side == "buy":
            total_debit = notional + fee_usd
            if quote_bal.free_amount < total_debit:
                # Adjust qty down slightly to include fee inside available cash
                affordable_notional = quote_bal.free_amount / (Decimal("1") + fee_rate)
                qty = (affordable_notional / fill_price).quantize(Decimal("0.00000001"))
                notional = (qty * fill_price).quantize(Decimal("0.00000001"))
                fee_usd = (notional * fee_rate).quantize(Decimal("0.00000001"))
                total_debit = notional + fee_usd
            if quote_bal.free_amount < total_debit or qty <= 0:
                return ExecutionOutcome(
                    False, None, tag.client_order_id, fill_price, Decimal("0"), Decimal("0"),
                    error="Insufficient paper quote balance",
                )

            quote_bal.free_amount -= total_debit
            base_bal.free_amount += qty

            if open_pos is None:
                open_pos = Position(
                    user_id=bot.user_id,
                    bot_instance_id=bot.id,
                    execution_mode="paper",
                    exchange_id=bot.exchange_id,
                    symbol=bot.symbol,
                    status="open",
                    entry_price_avg=fill_price,
                    quantity=qty,
                    cost_quote_usd=total_debit,
                    stop_loss_price=stop_loss_price,
                    take_profit_price=take_profit_price,
                    highest_price_seen=fill_price,
                    total_fees_usd=fee_usd,
                )
                db.add(open_pos)
                await db.flush()
            else:
                new_qty = open_pos.quantity + qty
                open_pos.entry_price_avg = (
                    (open_pos.entry_price_avg * open_pos.quantity + fill_price * qty) / new_qty
                ).quantize(Decimal("0.00000001"))
                open_pos.quantity = new_qty
                open_pos.cost_quote_usd += total_debit
                open_pos.total_fees_usd += fee_usd
                if stop_loss_price is not None:
                    open_pos.stop_loss_price = stop_loss_price
                if take_profit_price is not None:
                    open_pos.take_profit_price = take_profit_price

        else:  # SELL
            sell_qty = min(qty, base_bal.free_amount)
            if sell_qty <= 0:
                return ExecutionOutcome(
                    False, None, tag.client_order_id, fill_price, Decimal("0"), Decimal("0"),
                    error="Insufficient paper base balance",
                )
            notional = (sell_qty * fill_price).quantize(Decimal("0.00000001"))
            fee_usd = (notional * fee_rate).quantize(Decimal("0.00000001"))
            net_credit = notional - fee_usd

            base_bal.free_amount -= sell_qty
            quote_bal.free_amount += net_credit
            qty = sell_qty

            if open_pos is not None:
                realized_pnl = (net_credit - open_pos.cost_quote_usd).quantize(Decimal("0.00000001"))
                pnl_pct = (
                    (realized_pnl / open_pos.cost_quote_usd * Decimal("100")).quantize(Decimal("0.0001"))
                    if open_pos.cost_quote_usd > 0
                    else Decimal("0")
                )
                open_pos.exit_price_avg = fill_price
                open_pos.realized_pnl_usd = realized_pnl
                open_pos.realized_pnl_pct = pnl_pct
                open_pos.total_fees_usd += fee_usd
                open_pos.status = "closed"
                open_pos.close_reason = close_reason
                open_pos.closed_at = datetime.now(timezone.utc)

        order = Order(
            user_id=bot.user_id,
            bot_instance_id=bot.id,
            position_id=open_pos.id if open_pos else None,
            execution_mode="paper",
            exchange_id=bot.exchange_id,
            symbol=bot.symbol,
            client_order_id=tag.client_order_id,
            exchange_order_id=f"PAPER-{tag.client_order_id}",
            broker_id_used=None,
            is_broker_tagged=False,
            side=side,
            order_type="market",
            requested_qty=qty,
            filled_qty=qty,
            requested_price=reference_price,
            avg_fill_price=fill_price,
            notional_quote_usd=notional,
            fee_asset=quote_asset,
            fee_amount=fee_usd,
            fee_usd=fee_usd,
            estimated_rebate_usd=Decimal("0"),
            slippage_bps=Decimal(str(settings.default_paper_slippage_bps)),
            status="filled",
        )
        db.add(order)
        db.add(
            RiskAuditLog(
                user_id=bot.user_id,
                bot_instance_id=bot.id,
                event_type="order_filled",
                severity="info",
                summary=f"[PAPER] {side.upper()} {qty:.6f} {bot.symbol} @ {fill_price:.4f} (reason={close_reason})",
                payload_json={
                    "client_order_id": tag.client_order_id,
                    "notional_usd": float(notional),
                    "fee_usd": float(fee_usd),
                    "realized_pnl_usd": float(realized_pnl),
                },
            )
        )
        await db.commit()
        return ExecutionOutcome(
            success=True,
            order_id=str(order.id),
            client_order_id=tag.client_order_id,
            fill_price=fill_price,
            filled_qty=qty,
            fee_usd=fee_usd,
            realized_pnl_usd=realized_pnl,
        )


class LiveCCXTAdapter:
    """
    Non-Custodial Global CEX Spot Execution Adapter (Binance, Bybit, OKX):
    - Decrypts user API credentials in-memory ONLY for the duration of the request
    - Attaches Exchange Broker ID tags for Broker Rebate attribution
    - Places a Native Exchange Stop-Loss failsafe order after Spot BUY fills
    """

    async def execute_order(
        self,
        db: AsyncSession,
        bot: BotInstance,
        conn: ExchangeConnection,
        side: Literal["buy", "sell"],
        qty: Decimal,
        reference_price: Decimal,
        candle_ts_int: int,
        stop_loss_price: Decimal | None = None,
        take_profit_price: Decimal | None = None,
        close_reason: str = "signal",
    ) -> ExecutionOutcome:
        if conn.mode == "trade_only" and not conn.withdraw_disabled_verified:
            return ExecutionOutcome(
                False, None, "", reference_price, Decimal("0"), Decimal("0"),
                error="Blocked: exchange connection missing withdraw_disabled_verified flag",
            )

        settings = get_settings()
        _, quote_asset = _split_symbol(bot.symbol)
        tag = build_broker_order_tag(bot.exchange_id, str(bot.id), candle_ts_int)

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

        open_pos = (
            await db.execute(
                select(Position).where(
                    Position.bot_instance_id == bot.id,
                    Position.status == "open",
                )
            )
        ).scalar_one_or_none()

        order_record = Order(
            user_id=bot.user_id,
            bot_instance_id=bot.id,
            position_id=open_pos.id if open_pos else None,
            execution_mode="live",
            exchange_id=bot.exchange_id,
            symbol=bot.symbol,
            client_order_id=tag.client_order_id,
            broker_id_used=tag.broker_id_used,
            is_broker_tagged=tag.is_broker_tagged,
            side=side,
            order_type="market",
            requested_qty=qty,
            requested_price=reference_price,
            status="submitted",
        )
        db.add(order_record)
        await db.flush()

        try:
            # Cancel existing exchange native SL order before selling to unlock Spot balance
            if side == "sell" and open_pos and open_pos.exchange_sl_order_id:
                try:
                    await client.cancel_order(open_pos.exchange_sl_order_id, bot.symbol)
                except Exception as cancel_exc:
                    logger.warning("Could not cancel prior native SL order: %s", cancel_exc)

            raw = await client.create_order(
                symbol=bot.symbol,
                type="market",
                side=side,
                amount=float(qty),
                params=tag.extra_params,
            )

            filled_qty = Decimal(str(raw.get("filled") or raw.get("amount") or qty))
            avg_price = Decimal(str(raw.get("average") or raw.get("price") or reference_price))
            notional = Decimal(str(raw.get("cost") or (filled_qty * avg_price)))
            fee_info = raw.get("fee") or {}
            fee_cost = Decimal(str(fee_info.get("cost") or (notional * Decimal("0.001"))))
            fee_ccy = str(fee_info.get("currency") or quote_asset)
            fee_usd = fee_cost if fee_ccy.upper() in ("USDT", "USDC", "USD") else (fee_cost * avg_price)
            est_rebate = (
                (fee_usd * Decimal(str(settings.estimated_rebate_share))).quantize(Decimal("0.00000001"))
                if tag.is_broker_tagged
                else Decimal("0")
            )

            order_record.exchange_order_id = str(raw.get("id") or "")
            order_record.filled_qty = filled_qty
            order_record.avg_fill_price = avg_price
            order_record.notional_quote_usd = notional
            order_record.fee_asset = fee_ccy
            order_record.fee_amount = fee_cost
            order_record.fee_usd = fee_usd
            order_record.estimated_rebate_usd = est_rebate
            order_record.status = "filled"
            order_record.raw_exchange_response = raw

            realized_pnl = Decimal("0")
            if side == "buy":
                if open_pos is None:
                    open_pos = Position(
                        user_id=bot.user_id,
                        bot_instance_id=bot.id,
                        execution_mode="live",
                        exchange_id=bot.exchange_id,
                        symbol=bot.symbol,
                        status="open",
                        entry_price_avg=avg_price,
                        quantity=filled_qty,
                        cost_quote_usd=notional + fee_usd,
                        stop_loss_price=stop_loss_price,
                        take_profit_price=take_profit_price,
                        highest_price_seen=avg_price,
                        total_fees_usd=fee_usd,
                    )
                    db.add(open_pos)
                    await db.flush()
                    order_record.position_id = open_pos.id
                else:
                    new_qty = open_pos.quantity + filled_qty
                    open_pos.entry_price_avg = (
                        (open_pos.entry_price_avg * open_pos.quantity + avg_price * filled_qty) / new_qty
                    )
                    open_pos.quantity = new_qty
                    open_pos.cost_quote_usd += notional + fee_usd
                    open_pos.total_fees_usd += fee_usd
                    if stop_loss_price:
                        open_pos.stop_loss_price = stop_loss_price

                # Layer-1 Native Exchange Stop-Loss Failsafe (protects capital even if VPS reboots)
                if stop_loss_price is not None and open_pos is not None:
                    try:
                        sl_limit = (stop_loss_price * Decimal("0.995")).quantize(Decimal("0.000001"))
                        sl_resp = await client.create_order(
                            symbol=bot.symbol,
                            type="limit",
                            side="sell",
                            amount=float(open_pos.quantity),
                            price=float(sl_limit),
                            params={"stopPrice": float(stop_loss_price)},
                        )
                        open_pos.exchange_sl_order_id = str(sl_resp.get("id") or "")
                    except Exception as sl_exc:
                        logger.warning(
                            "Native SL failsafe placement skipped on %s (software SL active): %s",
                            bot.exchange_id,
                            sl_exc,
                        )
            else:
                if open_pos is not None:
                    net_proceeds = notional - fee_usd
                    realized_pnl = net_proceeds - open_pos.cost_quote_usd
                    pnl_pct = (
                        (realized_pnl / open_pos.cost_quote_usd * Decimal("100"))
                        if open_pos.cost_quote_usd > 0
                        else Decimal("0")
                    )
                    open_pos.exit_price_avg = avg_price
                    open_pos.realized_pnl_usd = realized_pnl
                    open_pos.realized_pnl_pct = pnl_pct
                    open_pos.total_fees_usd += fee_usd
                    open_pos.status = "closed"
                    open_pos.close_reason = close_reason
                    open_pos.closed_at = datetime.now(timezone.utc)

            db.add(
                RiskAuditLog(
                    user_id=bot.user_id,
                    bot_instance_id=bot.id,
                    event_type="order_filled",
                    severity="info",
                    summary=f"[LIVE {bot.exchange_id.upper()}] {side.upper()} {filled_qty:.6f} {bot.symbol} @ {avg_price:.4f}",
                    payload_json={
                        "exchange_order_id": order_record.exchange_order_id,
                        "client_order_id": tag.client_order_id,
                        "broker_tagged": tag.is_broker_tagged,
                        "estimated_rebate_usd": float(est_rebate),
                        "realized_pnl_usd": float(realized_pnl),
                    },
                )
            )
            await db.commit()
            return ExecutionOutcome(
                success=True,
                order_id=str(order_record.id),
                client_order_id=tag.client_order_id,
                fill_price=avg_price,
                filled_qty=filled_qty,
                fee_usd=fee_usd,
                realized_pnl_usd=realized_pnl,
            )
        except Exception as exc:
            order_record.status = "rejected"
            order_record.reject_reason = str(exc)
            db.add(
                RiskAuditLog(
                    user_id=bot.user_id,
                    bot_instance_id=bot.id,
                    event_type="order_failed",
                    severity="critical",
                    summary=f"[LIVE] Order failed on {bot.exchange_id}: {exc}",
                    payload_json={"client_order_id": tag.client_order_id, "error": str(exc)},
                )
            )
            await db.commit()
            return ExecutionOutcome(
                False,
                str(order_record.id),
                tag.client_order_id,
                reference_price,
                Decimal("0"),
                Decimal("0"),
                error=str(exc),
            )
        finally:
            await client.close()
