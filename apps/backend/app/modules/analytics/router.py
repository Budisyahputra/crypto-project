from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import AlertRule, ScreenerSnapshot, User
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


@router.get("/screener")
async def get_swing_screener(
    exchange_id: str | None = Query(default=None),
    timeframe: Literal["15m", "1h", "4h", "1d"] = Query(default="4h"),
    trend_regime: Literal["uptrend", "downtrend", "ranging"] | None = Query(default=None),
    min_swing_score: float = Query(default=0.0, ge=0.0, le=100.0),
    max_rsi: float = Query(default=100.0, ge=0.0, le=100.0),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    """Return latest Swing Screener snapshot per (exchange, symbol) for chosen timeframe."""
    subq = (
        select(
            ScreenerSnapshot.exchange_id,
            ScreenerSnapshot.symbol,
            func.max(ScreenerSnapshot.computed_at).label("max_ts"),
        )
        .where(ScreenerSnapshot.timeframe == timeframe)
        .group_by(ScreenerSnapshot.exchange_id, ScreenerSnapshot.symbol)
        .subquery()
    )

    query = (
        select(ScreenerSnapshot)
        .join(
            subq,
            (ScreenerSnapshot.exchange_id == subq.c.exchange_id)
            & (ScreenerSnapshot.symbol == subq.c.symbol)
            & (ScreenerSnapshot.computed_at == subq.c.max_ts),
        )
        .where(ScreenerSnapshot.timeframe == timeframe)
    )
    if exchange_id:
        query = query.where(ScreenerSnapshot.exchange_id == exchange_id.lower())
    if trend_regime:
        query = query.where(ScreenerSnapshot.trend_regime == trend_regime)
    if min_swing_score > 0:
        query = query.where(ScreenerSnapshot.swing_score >= min_swing_score)
    if max_rsi < 100:
        query = query.where(ScreenerSnapshot.rsi_14 <= max_rsi)

    query = query.order_by(desc(ScreenerSnapshot.swing_score))
    rows = (await db.execute(query)).scalars().all()

    return [
        {
            "computed_at": r.computed_at.isoformat(),
            "exchange_id": r.exchange_id,
            "symbol": r.symbol,
            "timeframe": r.timeframe,
            "close_price": float(r.close_price),
            "rsi_14": float(r.rsi_14) if r.rsi_14 is not None else None,
            "ema_20": float(r.ema_20) if r.ema_20 is not None else None,
            "ema_50": float(r.ema_50) if r.ema_50 is not None else None,
            "ema_200": float(r.ema_200) if r.ema_200 is not None else None,
            "macd_hist": float(r.macd_hist) if r.macd_hist is not None else None,
            "atr_pct": float(r.atr_pct) if r.atr_pct is not None else None,
            "adx_14": float(r.adx_14) if r.adx_14 is not None else None,
            "volume_ratio_20": float(r.volume_ratio_20) if r.volume_ratio_20 is not None else None,
            "trend_regime": r.trend_regime,
            "swing_score": float(r.swing_score) if r.swing_score is not None else 0.0,
        }
        for r in rows
    ]


class CreateAlertRuleRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    exchange_id: Literal["binance", "bybit", "okx"] = "binance"
    symbol: str | None = None
    timeframe: Literal["15m", "1h", "4h", "1d"] = "4h"
    conditions_json: dict[str, Any]
    channels: list[Literal["web", "telegram"]] = ["web", "telegram"]
    cooldown_minutes: int = Field(default=240, ge=5, le=10080)


@router.get("/alerts")
async def list_alerts(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    rows = (
        await db.execute(
            select(AlertRule)
            .where(AlertRule.user_id == user.id)
            .order_by(desc(AlertRule.created_at))
        )
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "exchange_id": r.exchange_id,
            "symbol": r.symbol,
            "timeframe": r.timeframe,
            "conditions_json": r.conditions_json,
            "channels": r.channels,
            "cooldown_minutes": r.cooldown_minutes,
            "is_active": r.is_active,
            "last_triggered_at": r.last_triggered_at.isoformat() if r.last_triggered_at else None,
        }
        for r in rows
    ]


@router.post("/alerts", status_code=status.HTTP_201_CREATED)
async def create_alert(
    payload: CreateAlertRuleRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    rule = AlertRule(
        user_id=user.id,
        name=payload.name.strip(),
        exchange_id=payload.exchange_id,
        symbol=payload.symbol.upper() if payload.symbol else None,
        timeframe=payload.timeframe,
        conditions_json=payload.conditions_json,
        channels=list(payload.channels),
        cooldown_minutes=payload.cooldown_minutes,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return {"id": str(rule.id), "name": rule.name, "is_active": rule.is_active}


@router.delete("/alerts/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert(
    alert_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    rule = (
        await db.execute(
            select(AlertRule).where(AlertRule.id == alert_id, AlertRule.user_id == user.id)
        )
    ).scalar_one_or_none()
    if rule is None:
        raise HTTPException(status_code=404, detail="Alert rule not found")
    await db.delete(rule)
    await db.commit()
