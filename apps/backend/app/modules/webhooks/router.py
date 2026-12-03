from __future__ import annotations

import hmac
import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import (
    BotInstance,
    ExchangeConnection,
    Position,
    RiskAuditLog,
    User,
    WebhookEndpoint,
)
from app.core.redis import distributed_lock, get_live_ticker, get_redis, publish_live_event
from app.modules.auth.deps import get_current_user
from app.modules.billing.service import get_user_entitlements
from app.modules.execution.adapters import LiveCCXTAdapter, PaperExecutionAdapter
from app.modules.execution.orchestrator import (
    _compute_bot_balances,
    _compute_drawdown_metrics,
    _load_market_filters,
)
from app.modules.execution.risk_guard import RiskGuardEngine, RiskInput
from app.modules.notifications.telegram import send_telegram_message

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

_risk_guard = RiskGuardEngine()
_paper_adapter = PaperExecutionAdapter()
_live_adapter = LiveCCXTAdapter()


class CreateWebhookRequest(BaseModel):
    bot_instance_id: uuid.UUID
    label: str = Field(min_length=2, max_length=80)


class TradingViewAlertPayload(BaseModel):
    secret: str
    action: Literal["buy", "sell", "BUY", "SELL"]
    symbol: str | None = None
    price: float | None = None
    allocation_fraction: float = Field(default=1.0, gt=0.05, le=1.0)
    comment: str = "TradingView Alert"


@router.get("")
async def list_webhooks(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    rows = (
        await db.execute(
            select(WebhookEndpoint, BotInstance)
            .join(BotInstance, BotInstance.id == WebhookEndpoint.bot_instance_id)
            .where(WebhookEndpoint.user_id == user.id)
            .order_by(desc(WebhookEndpoint.created_at))
        )
    ).all()
    return [
        {
            "id": str(w.id),
            "bot_instance_id": str(w.bot_instance_id),
            "bot_name": bot.name,
            "symbol": bot.symbol,
            "exchange_id": bot.exchange_id,
            "execution_mode": bot.execution_mode,
            "label": w.label,
            "webhook_key": w.webhook_key,
            "webhook_path": f"/api/v1/webhooks/tradingview/{w.webhook_key}",
            "secret_preview": f"{w.secret_token[:4]}...{w.secret_token[-4:]}",
            "is_active": w.is_active,
            "trigger_count": w.trigger_count,
            "last_triggered_at": w.last_triggered_at.isoformat() if w.last_triggered_at else None,
            "created_at": w.created_at.isoformat(),
        }
        for w, bot in rows
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_webhook(
    payload: CreateWebhookRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    bot = (
        await db.execute(
            select(BotInstance).where(
                BotInstance.id == payload.bot_instance_id,
                BotInstance.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if bot is None:
        raise HTTPException(status_code=404, detail="Target bot not found")

    webhook_key = secrets.token_urlsafe(18)
    secret_token = secrets.token_hex(16)
    endpoint = WebhookEndpoint(
        user_id=user.id,
        bot_instance_id=bot.id,
        label=payload.label.strip(),
        webhook_key=webhook_key,
        secret_token=secret_token,
        is_active=True,
    )
    db.add(endpoint)
    await db.commit()
    await db.refresh(endpoint)

    return {
        "id": str(endpoint.id),
        "label": endpoint.label,
        "webhook_key": webhook_key,
        "webhook_path": f"/api/v1/webhooks/tradingview/{webhook_key}",
        "secret_token": secret_token,
        "sample_tradingview_json": {
            "secret": secret_token,
            "action": "{{strategy.order.action}}",
            "symbol": bot.symbol,
            "price": "{{close}}",
            "comment": "TradingView Swing Signal",
        },
    }


@router.delete("/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(
    webhook_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    w = (
        await db.execute(
            select(WebhookEndpoint).where(
                WebhookEndpoint.id == webhook_id,
                WebhookEndpoint.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if w is None:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found")
    await db.delete(w)
    await db.commit()


@router.post("/tradingview/{webhook_key}")
async def receive_tradingview_webhook(
    webhook_key: str,
    payload: TradingViewAlertPayload,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """
    Public TradingView Alert Receiver:
    1. Constant-time secret verification
    2. Redis burst deduplication lock (15s window)
    3. Mandatory 7-Gate Risk Guard validation
    4. Executes via PaperExecutionAdapter or LiveCCXTAdapter + Audit Log + Telegram
    """
    endpoint = (
        await db.execute(
            select(WebhookEndpoint).where(
                WebhookEndpoint.webhook_key == webhook_key,
                WebhookEndpoint.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if endpoint is None or not hmac.compare_digest(endpoint.secret_token, payload.secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook key or secret")

    bot = (
        await db.execute(select(BotInstance).where(BotInstance.id == endpoint.bot_instance_id))
    ).scalar_one_or_none()
    if bot is None:
        raise HTTPException(status_code=404, detail="Linked bot no longer exists")

    action_upper = payload.action.upper()
    if payload.symbol and payload.symbol.upper().replace(":", "/") not in (
        bot.symbol.upper(),
        bot.symbol.replace("/", "").upper(),
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Symbol mismatch: webhook bot trades {bot.symbol}, received {payload.symbol}",
        )

    redis = get_redis()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    bucket = now_ts // 15
    lock_key = f"lock:tv:{endpoint.id}:{action_upper}:{bucket}"

    async with distributed_lock(redis, lock_key, ttl_seconds=15) as acquired:
        if not acquired:
            return {"status": "ignored_duplicate", "message": "Duplicate TradingView alert within 15s window"}

        user = (await db.execute(select(User).where(User.id == bot.user_id))).scalar_one()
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
        open_pos = (
            await db.execute(
                select(Position).where(Position.bot_instance_id == bot.id, Position.status == "open")
            )
        ).scalar_one_or_none()

        ticker = await get_live_ticker(redis, bot.exchange_id, bot.symbol)
        if ticker:
            cur_price = Decimal(str(ticker["last"]))
            bid = Decimal(str(ticker["bid"]))
            ask = Decimal(str(ticker["ask"]))
            price_ts = datetime.fromisoformat(ticker["updated_at"])
        elif payload.price and payload.price > 0:
            cur_price = Decimal(str(payload.price))
            bid = cur_price
            ask = cur_price
            price_ts = datetime.now(timezone.utc)
        else:
            raise HTTPException(status_code=503, detail="No live market price available for symbol")

        quote_avail, base_avail = await _compute_bot_balances(db, bot, conn)
        pos_val = (open_pos.quantity * cur_price) if open_pos else Decimal("0")
        daily_loss_pct, total_dd_pct = await _compute_drawdown_metrics(db, bot, quote_avail + pos_val)
        ent = await get_user_entitlements(db, bot.user_id)
        min_notional, step_size = await _load_market_filters(db, bot.exchange_id, bot.symbol)

        state = dict(bot.runtime_state or {})
        cooldown_until = (
            datetime.fromisoformat(state["cooldown_until"]) if state.get("cooldown_until") else None
        )

        decision = _risk_guard.evaluate(
            RiskInput(
                action="BUY" if action_upper == "BUY" else "SELL",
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
                allocation_fraction=Decimal(str(payload.allocation_fraction)),
                min_notional_quote=min_notional,
                step_size=step_size,
                stop_loss_pct=bot.stop_loss_pct,
                take_profit_pct=bot.take_profit_pct,
                suggested_sl_price=None,
                suggested_tp_price=None,
                current_price=cur_price,
                reference_close=Decimal(str(payload.price)) if payload.price else cur_price,
                price_timestamp=price_ts,
                bid=bid,
                ask=ask,
            )
        )

        endpoint.trigger_count += 1
        endpoint.last_triggered_at = datetime.now(timezone.utc)
        endpoint.last_payload_json = {
            "action": action_upper,
            "symbol": payload.symbol or bot.symbol,
            "comment": payload.comment,
            "approved": decision.approved,
            "reason": decision.reason,
        }

        if not decision.approved:
            db.add(
                RiskAuditLog(
                    user_id=bot.user_id,
                    bot_instance_id=bot.id,
                    event_type="risk_rejected",
                    severity="warn",
                    summary=f"[TradingView Webhook] Blocked by {decision.failed_gate}: {decision.reason}",
                    payload_json={"webhook_id": str(endpoint.id), "comment": payload.comment},
                )
            )
            await db.commit()
            return {
                "status": "rejected_by_risk_guard",
                "failed_gate": decision.failed_gate,
                "reason": decision.reason,
            }

        side: Literal["buy", "sell"] = "buy" if action_upper == "BUY" else "sell"
        if bot.execution_mode == "paper":
            outcome = await _paper_adapter.execute_order(
                db=db,
                bot=bot,
                side=side,
                qty=decision.order_qty,
                reference_price=cur_price,
                bid=bid,
                ask=ask,
                candle_ts_int=now_ts,
                stop_loss_price=decision.stop_loss_price,
                take_profit_price=decision.take_profit_price,
                close_reason="signal",
            )
        else:
            if conn is None:
                raise HTTPException(status_code=400, detail="Live bot missing exchange connection")
            outcome = await _live_adapter.execute_order(
                db=db,
                bot=bot,
                conn=conn,
                side=side,
                qty=decision.order_qty,
                reference_price=cur_price,
                candle_ts_int=now_ts,
                stop_loss_price=decision.stop_loss_price,
                take_profit_price=decision.take_profit_price,
                close_reason="signal",
            )

        if outcome.success:
            await publish_live_event(
                redis,
                "webhook_executed",
                {
                    "bot_id": str(bot.id),
                    "symbol": bot.symbol,
                    "side": side,
                    "fill_price": float(outcome.fill_price),
                    "comment": payload.comment,
                },
            )
            await send_telegram_message(
                f"<b>[TV WEBHOOK · {bot.execution_mode.upper()}] {side.upper()} FILLED</b>\n"
                f"Bot: <code>{bot.name}</code> | {bot.symbol}\n"
                f"Qty: {outcome.filled_qty:.6f} @ <b>{outcome.fill_price:.4f}</b>\n"
                f"Note: {payload.comment}",
                chat_id=user.telegram_chat_id,
            )

        return {
            "status": "executed" if outcome.success else "execution_failed",
            "order_id": outcome.order_id,
            "client_order_id": outcome.client_order_id,
            "fill_price": float(outcome.fill_price),
            "filled_qty": float(outcome.filled_qty),
            "error": outcome.error,
        }
