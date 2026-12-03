from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import (
    BotInstance,
    EquitySnapshot,
    ExchangeConnection,
    Order,
    PaperBalance,
    Position,
    RiskAuditLog,
    StrategyDefinition,
    User,
)
from app.core.security import EnvelopeEncryptor
from app.modules.auth.deps import get_current_user
from app.modules.billing.service import get_user_entitlements
from app.modules.exchanges.ccxt_client import verify_exchange_api_permissions
from app.modules.notifications.telegram import send_telegram_message

router = APIRouter(prefix="/api/v1/bots", tags=["bots"])


class CreatePaperBotRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    strategy_id: uuid.UUID
    exchange_id: Literal["binance", "bybit", "okx"] = "binance"
    symbol: str = "BTC/USDT"
    timeframe: Literal["15m", "1h", "4h", "1d"] = "4h"
    source_backtest_id: uuid.UUID | None = None
    allocated_quote_usd: float = Field(default=1000.0, ge=25.0, le=1_000_000.0)
    max_position_pct: float = Field(default=100.0, gt=0.0, le=100.0)
    stop_loss_pct: float = Field(default=5.0, gt=0.2, le=45.0)
    take_profit_pct: float | None = Field(default=12.0, gt=0.5, le=300.0)
    trailing_stop_pct: float | None = Field(default=4.0, gt=0.2, le=35.0)
    max_daily_loss_pct: float = Field(default=5.0, gt=0.5, le=30.0)
    max_drawdown_pct: float = Field(default=15.0, gt=1.0, le=60.0)
    cooldown_candles: int = Field(default=2, ge=0, le=20)
    strategy_params: dict[str, Any] | None = None
    auto_start: bool = True


class PromoteToLiveRequest(BaseModel):
    exchange_connection_id: uuid.UUID
    allocated_quote_usd: float = Field(gt=15.0, le=1_000_000.0)
    keep_paper_shadow: bool = True
    override_min_paper_days: bool = False
    accept_live_risk_disclaimer: bool = False


@router.get("")
async def list_bots(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    bots = (
        await db.execute(
            select(BotInstance)
            .where(
                BotInstance.user_id == user.id,
                BotInstance.lifecycle_status != "archived",
            )
            .order_by(desc(BotInstance.created_at))
        )
    ).scalars().all()

    results = []
    for bot in bots:
        realized = (
            await db.execute(
                select(func.coalesce(func.sum(Position.realized_pnl_usd), Decimal("0"))).where(
                    Position.bot_instance_id == bot.id,
                    Position.status == "closed",
                )
            )
        ).scalar_one()
        closed_trades = (
            await db.execute(
                select(func.count(Position.id)).where(
                    Position.bot_instance_id == bot.id,
                    Position.status == "closed",
                )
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

        results.append(
            {
                "id": str(bot.id),
                "name": bot.name,
                "strategy_id": str(bot.strategy_id),
                "exchange_id": bot.exchange_id,
                "symbol": bot.symbol,
                "timeframe": bot.timeframe,
                "execution_mode": bot.execution_mode,
                "lifecycle_status": bot.lifecycle_status,
                "promoted_from_bot_id": str(bot.promoted_from_bot_id) if bot.promoted_from_bot_id else None,
                "allocated_quote_usd": float(bot.allocated_quote_usd),
                "stop_loss_pct": float(bot.stop_loss_pct),
                "take_profit_pct": float(bot.take_profit_pct) if bot.take_profit_pct else None,
                "trailing_stop_pct": float(bot.trailing_stop_pct) if bot.trailing_stop_pct else None,
                "max_daily_loss_pct": float(bot.max_daily_loss_pct),
                "max_drawdown_pct": float(bot.max_drawdown_pct),
                "realized_pnl_usd": float(realized),
                "closed_trades": int(closed_trades),
                "has_open_position": open_pos is not None,
                "open_position": (
                    {
                        "entry_price_avg": float(open_pos.entry_price_avg),
                        "quantity": float(open_pos.quantity),
                        "stop_loss_price": float(open_pos.stop_loss_price) if open_pos.stop_loss_price else None,
                        "take_profit_price": float(open_pos.take_profit_price) if open_pos.take_profit_price else None,
                    }
                    if open_pos
                    else None
                ),
                "pause_reason": bot.pause_reason,
                "started_at": bot.started_at.isoformat() if bot.started_at else None,
                "created_at": bot.created_at.isoformat(),
            }
        )
    return results


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_paper_bot(
    payload: CreatePaperBotRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Always start new strategies in Paper Trading mode before promoting to Live."""
    ent = await get_user_entitlements(db, user.id)
    if ent.enforced and ent.active_paper_bots >= ent.max_paper_bots:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Paper bot limit reached ({ent.max_paper_bots})",
        )

    strat = (
        await db.execute(
            select(StrategyDefinition).where(StrategyDefinition.id == payload.strategy_id)
        )
    ).scalar_one_or_none()
    if strat is None:
        raise HTTPException(status_code=404, detail="Strategy template not found")

    symbol = payload.symbol.upper()
    _, quote_asset = symbol.split("/")
    merged_params = {**(strat.default_params_json or {}), **(payload.strategy_params or {})}

    now = datetime.now(timezone.utc)
    bot = BotInstance(
        user_id=user.id,
        name=payload.name.strip(),
        strategy_id=strat.id,
        exchange_id=payload.exchange_id,
        symbol=symbol,
        timeframe=payload.timeframe,
        execution_mode="paper",
        lifecycle_status="paper_running" if payload.auto_start else "draft",
        source_backtest_id=payload.source_backtest_id,
        allocated_quote_usd=Decimal(str(payload.allocated_quote_usd)),
        max_position_pct=Decimal(str(payload.max_position_pct)),
        stop_loss_pct=Decimal(str(payload.stop_loss_pct)),
        take_profit_pct=Decimal(str(payload.take_profit_pct)) if payload.take_profit_pct else None,
        trailing_stop_pct=Decimal(str(payload.trailing_stop_pct)) if payload.trailing_stop_pct else None,
        max_daily_loss_pct=Decimal(str(payload.max_daily_loss_pct)),
        max_drawdown_pct=Decimal(str(payload.max_drawdown_pct)),
        cooldown_candles=payload.cooldown_candles,
        strategy_params=merged_params,
        runtime_state={"high_water_mark_usd": str(payload.allocated_quote_usd)},
        started_at=now if payload.auto_start else None,
    )
    db.add(bot)
    await db.flush()

    # Seed isolated virtual wallet for Paper Trading
    db.add(
        PaperBalance(
            user_id=user.id,
            bot_instance_id=bot.id,
            asset=quote_asset,
            free_amount=Decimal(str(payload.allocated_quote_usd)),
            locked_amount=Decimal("0"),
        )
    )
    await db.commit()
    await db.refresh(bot)

    return {
        "id": str(bot.id),
        "name": bot.name,
        "execution_mode": bot.execution_mode,
        "lifecycle_status": bot.lifecycle_status,
        "allocated_quote_usd": float(bot.allocated_quote_usd),
    }


@router.get("/audit-logs")
async def list_audit_logs(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    logs = (
        await db.execute(
            select(RiskAuditLog)
            .where(RiskAuditLog.user_id == user.id)
            .order_by(desc(RiskAuditLog.created_at))
            .limit(100)
        )
    ).scalars().all()
    return [
        {
            "id": l.id,
            "bot_instance_id": str(l.bot_instance_id) if l.bot_instance_id else None,
            "event_type": l.event_type,
            "severity": l.severity,
            "summary": l.summary,
            "payload": l.payload_json,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@router.get("/{bot_id}")
async def get_bot_detail(
    bot_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    bot = (
        await db.execute(
            select(BotInstance).where(BotInstance.id == bot_id, BotInstance.user_id == user.id)
        )
    ).scalar_one_or_none()
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")

    positions = (
        await db.execute(
            select(Position)
            .where(Position.bot_instance_id == bot.id)
            .order_by(desc(Position.opened_at))
            .limit(30)
        )
    ).scalars().all()
    orders = (
        await db.execute(
            select(Order)
            .where(Order.bot_instance_id == bot.id)
            .order_by(desc(Order.created_at))
            .limit(50)
        )
    ).scalars().all()
    balances = (
        await db.execute(
            select(PaperBalance).where(PaperBalance.bot_instance_id == bot.id)
        )
    ).scalars().all()
    equity = (
        await db.execute(
            select(EquitySnapshot)
            .where(EquitySnapshot.bot_instance_id == bot.id)
            .order_by(EquitySnapshot.snapshot_time.asc())
            .limit(300)
        )
    ).scalars().all()

    return {
        "id": str(bot.id),
        "name": bot.name,
        "exchange_id": bot.exchange_id,
        "symbol": bot.symbol,
        "timeframe": bot.timeframe,
        "execution_mode": bot.execution_mode,
        "lifecycle_status": bot.lifecycle_status,
        "allocated_quote_usd": float(bot.allocated_quote_usd),
        "stop_loss_pct": float(bot.stop_loss_pct),
        "take_profit_pct": float(bot.take_profit_pct) if bot.take_profit_pct else None,
        "trailing_stop_pct": float(bot.trailing_stop_pct) if bot.trailing_stop_pct else None,
        "max_daily_loss_pct": float(bot.max_daily_loss_pct),
        "max_drawdown_pct": float(bot.max_drawdown_pct),
        "strategy_params": bot.strategy_params,
        "pause_reason": bot.pause_reason,
        "paper_balances": [
            {"asset": b.asset, "free": float(b.free_amount), "locked": float(b.locked_amount)}
            for b in balances
        ],
        "positions": [
            {
                "id": str(p.id),
                "status": p.status,
                "entry_price_avg": float(p.entry_price_avg),
                "exit_price_avg": float(p.exit_price_avg) if p.exit_price_avg else None,
                "quantity": float(p.quantity),
                "stop_loss_price": float(p.stop_loss_price) if p.stop_loss_price else None,
                "take_profit_price": float(p.take_profit_price) if p.take_profit_price else None,
                "realized_pnl_usd": float(p.realized_pnl_usd),
                "realized_pnl_pct": float(p.realized_pnl_pct),
                "close_reason": p.close_reason,
                "opened_at": p.opened_at.isoformat(),
                "closed_at": p.closed_at.isoformat() if p.closed_at else None,
            }
            for p in positions
        ],
        "orders": [
            {
                "id": str(o.id),
                "client_order_id": o.client_order_id,
                "side": o.side,
                "order_type": o.order_type,
                "filled_qty": float(o.filled_qty),
                "avg_fill_price": float(o.avg_fill_price) if o.avg_fill_price else None,
                "notional_quote_usd": float(o.notional_quote_usd),
                "fee_usd": float(o.fee_usd),
                "is_broker_tagged": o.is_broker_tagged,
                "status": o.status,
                "created_at": o.created_at.isoformat(),
            }
            for o in orders
        ],
        "equity_curve": [
            {
                "time": int(e.snapshot_time.timestamp()),
                "equity": float(e.total_equity_usd),
                "drawdown_pct": float(e.drawdown_pct),
            }
            for e in equity
        ],
    }


@router.post("/{bot_id}/start")
async def start_bot(
    bot_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    bot = (
        await db.execute(
            select(BotInstance).where(BotInstance.id == bot_id, BotInstance.user_id == user.id)
        )
    ).scalar_one_or_none()
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    if user.global_kill_switch:
        raise HTTPException(
            status_code=400, detail="Disable Global Kill Switch before starting bots"
        )
    bot.lifecycle_status = "live_running" if bot.execution_mode == "live" else "paper_running"
    bot.pause_reason = None
    if bot.started_at is None:
        bot.started_at = datetime.now(timezone.utc)
    await db.commit()
    return {"id": str(bot.id), "lifecycle_status": bot.lifecycle_status}


@router.post("/{bot_id}/pause")
async def pause_bot(
    bot_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    bot = (
        await db.execute(
            select(BotInstance).where(BotInstance.id == bot_id, BotInstance.user_id == user.id)
        )
    ).scalar_one_or_none()
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    bot.lifecycle_status = "paused"
    bot.pause_reason = "Paused manually by user"
    await db.commit()
    return {"id": str(bot.id), "lifecycle_status": bot.lifecycle_status}


@router.post("/{bot_id}/archive")
async def archive_bot(
    bot_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    bot = (
        await db.execute(
            select(BotInstance).where(BotInstance.id == bot_id, BotInstance.user_id == user.id)
        )
    ).scalar_one_or_none()
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    bot.lifecycle_status = "archived"
    bot.stopped_at = datetime.now(timezone.utc)
    await db.commit()
    return {"id": str(bot.id), "lifecycle_status": bot.lifecycle_status}


@router.post("/{bot_id}/promote-live", status_code=status.HTTP_201_CREATED)
async def promote_paper_bot_to_live(
    bot_id: uuid.UUID,
    payload: PromoteToLiveRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """
    Paper Trading -> Live Promotion Gate (Anti-Boncos Workflow):
    1. Plan Entitlement check
    2. 2FA enabled & Risk Disclaimer accepted
    3. Paper runtime check (7 days soft guardrail with explicit override)
    4. Live re-verification that Exchange API key has Withdrawals DISABLED
    5. Clones into Live Bot with `promoted_from_bot_id` + optional parallel Shadow Paper Benchmark
    """
    paper_bot = (
        await db.execute(
            select(BotInstance).where(
                BotInstance.id == bot_id,
                BotInstance.user_id == user.id,
                BotInstance.execution_mode == "paper",
            )
        )
    ).scalar_one_or_none()
    if paper_bot is None:
        raise HTTPException(status_code=404, detail="Paper bot not found")

    # Check 1: Plan Entitlements
    ent = await get_user_entitlements(db, user.id)
    if ent.enforced:
        if not ent.allow_live_trading:
            raise HTTPException(
                status_code=403, detail="Upgrade to Pro/Expert plan to promote bots to Live"
            )
        if ent.active_live_bots >= ent.max_live_bots:
            raise HTTPException(
                status_code=403, detail=f"Live bot limit reached ({ent.max_live_bots})"
            )

    # Check 2: Account Security (2FA + Risk Disclaimer)
    if not user.is_2fa_enabled:
        raise HTTPException(
            status_code=400,
            detail="SECURITY CHECKLIST: Enable 2FA (TOTP) in Settings before activating Live Trading",
        )
    if user.risk_disclaimer_at is None:
        if not payload.accept_live_risk_disclaimer:
            raise HTTPException(
                status_code=400,
                detail="You must explicitly accept the Live Trading Risk Disclaimer before promoting",
            )
        user.risk_disclaimer_at = datetime.now(timezone.utc)

    # Check 3: Soft Paper Runtime Guardrail (7 days)
    paper_age = (
        datetime.now(timezone.utc) - paper_bot.started_at
        if paper_bot.started_at
        else timedelta(0)
    )
    if paper_age < timedelta(days=7) and not payload.override_min_paper_days:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Paper bot has only run for {paper_age.days} day(s) (recommended >= 7 days). "
                "Pass override_min_paper_days=true if you accept promoting early."
            ),
        )

    # Check 4: Exchange Connection Ownership, Matching Exchange & Live Withdraw-Disabled Verification
    conn = (
        await db.execute(
            select(ExchangeConnection).where(
                ExchangeConnection.id == payload.exchange_connection_id,
                ExchangeConnection.user_id == user.id,
                ExchangeConnection.status == "active",
            )
        )
    ).scalar_one_or_none()
    if conn is None:
        raise HTTPException(status_code=404, detail="Active exchange connection not found")
    if conn.exchange_id != paper_bot.exchange_id:
        raise HTTPException(
            status_code=400,
            detail=f"Exchange mismatch: Paper bot uses {paper_bot.exchange_id}, connection uses {conn.exchange_id}",
        )
    if conn.mode == "read_only":
        raise HTTPException(
            status_code=400,
            detail="Read-only API key cannot execute Live orders. Connect a Trade-Only (No Withdraw) key.",
        )

    encryptor = EnvelopeEncryptor()
    creds = encryptor.decrypt_exchange_credentials(
        user_id=str(user.id),
        exchange_id=conn.exchange_id,
        api_key_enc=conn.api_key_enc,
        api_secret_enc=conn.api_secret_enc,
        data_key_enc=conn.data_key_enc,
        passphrase_enc=conn.passphrase_enc,
    )
    report = await verify_exchange_api_permissions(
        exchange_id=conn.exchange_id,
        api_key=creds.api_key,
        api_secret=creds.api_secret,
        passphrase=creds.passphrase,
        testnet=(conn.mode == "testnet"),
    )
    if not report.valid or not report.withdraw_disabled or not report.can_spot_trade:
        raise HTTPException(
            status_code=400,
            detail=f"Live API safety re-check failed: {report.message}",
        )

    # Check 5: Clone into Live Bot + Optionally keep Paper Bot as Shadow Benchmark
    now = datetime.now(timezone.utc)
    live_bot = BotInstance(
        user_id=user.id,
        name=f"{paper_bot.name} [LIVE]",
        strategy_id=paper_bot.strategy_id,
        exchange_connection_id=conn.id,
        exchange_id=paper_bot.exchange_id,
        symbol=paper_bot.symbol,
        timeframe=paper_bot.timeframe,
        execution_mode="live",
        lifecycle_status="live_running",
        source_backtest_id=paper_bot.source_backtest_id,
        promoted_from_bot_id=paper_bot.id,
        allocated_quote_usd=Decimal(str(payload.allocated_quote_usd)),
        max_position_pct=paper_bot.max_position_pct,
        stop_loss_pct=paper_bot.stop_loss_pct,
        take_profit_pct=paper_bot.take_profit_pct,
        trailing_stop_pct=paper_bot.trailing_stop_pct,
        max_daily_loss_pct=paper_bot.max_daily_loss_pct,
        max_drawdown_pct=paper_bot.max_drawdown_pct,
        cooldown_candles=paper_bot.cooldown_candles,
        strategy_params=paper_bot.strategy_params,
        runtime_state={"high_water_mark_usd": str(payload.allocated_quote_usd)},
        started_at=now,
    )
    db.add(live_bot)

    if not payload.keep_paper_shadow:
        paper_bot.lifecycle_status = "paused"
        paper_bot.pause_reason = "Promoted to Live Bot"

    await db.flush()
    db.add(
        RiskAuditLog(
            user_id=user.id,
            bot_instance_id=live_bot.id,
            event_type="bot_promoted_live",
            severity="info",
            summary=(
                f"Promoted Paper Bot '{paper_bot.name}' to LIVE on {live_bot.exchange_id.upper()} "
                f"({live_bot.symbol}, {payload.allocated_quote_usd} USDT)"
            ),
            payload_json={
                "promoted_from_bot_id": str(paper_bot.id),
                "keep_paper_shadow": payload.keep_paper_shadow,
                "override_min_paper_days": payload.override_min_paper_days,
            },
        )
    )
    await db.commit()
    await db.refresh(live_bot)

    await send_telegram_message(
        f"<b>BOT PROMOTED TO LIVE</b>\n"
        f"Bot: <code>{live_bot.name}</code> ({live_bot.exchange_id.upper()} {live_bot.symbol})\n"
        f"Allocation: <b>{payload.allocated_quote_usd} USDT</b> | Shadow Paper: {payload.keep_paper_shadow}",
        chat_id=user.telegram_chat_id,
    )

    return {
        "live_bot_id": str(live_bot.id),
        "promoted_from_bot_id": str(paper_bot.id),
        "lifecycle_status": live_bot.lifecycle_status,
        "keep_paper_shadow": payload.keep_paper_shadow,
    }
