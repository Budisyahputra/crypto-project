from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import BacktestRun, StrategyDefinition, User
from app.modules.auth.deps import get_current_user
from app.modules.backtest.engine import run_event_driven_backtest
from app.modules.market_data.service import backfill_ohlcv, load_candles_df
from app.modules.strategies.registry import get_strategy_instance

router = APIRouter(prefix="/api/v1/backtests", tags=["backtests"])


class RunBacktestRequest(BaseModel):
    strategy_id: uuid.UUID
    exchange_id: Literal["binance", "bybit", "okx"] = "binance"
    symbol: str = "BTC/USDT"
    timeframe: Literal["15m", "1h", "4h", "1d"] = "4h"
    candle_limit: int = Field(default=500, ge=100, le=1000)
    initial_capital_usd: float = Field(default=1000.0, ge=50.0, le=1_000_000.0)
    fee_bps: float = Field(default=10.0, ge=0.0, le=100.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)
    stop_loss_pct: float = Field(default=5.0, ge=0.5, le=40.0)
    take_profit_pct: float | None = Field(default=12.0, ge=1.0, le=200.0)
    trailing_stop_pct: float | None = Field(default=4.0, ge=0.5, le=30.0)
    strategy_params: dict[str, Any] | None = None


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_and_run_backtest(
    payload: RunBacktestRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    strat_def = (
        await db.execute(
            select(StrategyDefinition).where(StrategyDefinition.id == payload.strategy_id)
        )
    ).scalar_one_or_none()
    if strat_def is None:
        raise HTTPException(status_code=404, detail="Strategy definition not found")

    symbol = payload.symbol.upper()
    df = await load_candles_df(
        db,
        exchange_id=payload.exchange_id,
        symbol=symbol,
        timeframe=payload.timeframe,
        limit=payload.candle_limit,
        closed_only=True,
    )
    if len(df) < 100:
        await backfill_ohlcv(
            db, payload.exchange_id, symbol, payload.timeframe, limit=payload.candle_limit
        )
        df = await load_candles_df(
            db,
            exchange_id=payload.exchange_id,
            symbol=symbol,
            timeframe=payload.timeframe,
            limit=payload.candle_limit,
            closed_only=True,
        )

    if len(df) < 65:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Not enough historical candles for {payload.exchange_id} {symbol} {payload.timeframe}",
        )

    merged_params = {**(strat_def.default_params_json or {}), **(payload.strategy_params or {})}
    strategy = get_strategy_instance(strat_def.strategy_type)
    metrics = run_event_driven_backtest(
        strategy=strategy,
        candles_df=df,
        symbol=symbol,
        timeframe=payload.timeframe,
        initial_capital_usd=payload.initial_capital_usd,
        fee_bps=payload.fee_bps,
        slippage_bps=payload.slippage_bps,
        stop_loss_pct=payload.stop_loss_pct,
        take_profit_pct=payload.take_profit_pct,
        trailing_stop_pct=payload.trailing_stop_pct,
        strategy_params=merged_params,
    )

    run = BacktestRun(
        user_id=user.id,
        strategy_id=strat_def.id,
        exchange_id=payload.exchange_id,
        symbols=[symbol],
        timeframe=payload.timeframe,
        start_time=df.index[0].to_pydatetime(),
        end_time=df.index[-1].to_pydatetime(),
        initial_capital_usd=Decimal(str(payload.initial_capital_usd)),
        fee_bps=Decimal(str(payload.fee_bps)),
        slippage_bps=Decimal(str(payload.slippage_bps)),
        params_snapshot={
            "strategy_params": merged_params,
            "stop_loss_pct": payload.stop_loss_pct,
            "take_profit_pct": payload.take_profit_pct,
            "trailing_stop_pct": payload.trailing_stop_pct,
        },
        status="completed",
        total_return_pct=Decimal(str(metrics.total_return_pct)),
        sharpe_ratio=Decimal(str(metrics.sharpe_ratio)),
        sortino_ratio=Decimal(str(metrics.sortino_ratio)),
        max_drawdown_pct=Decimal(str(metrics.max_drawdown_pct)),
        win_rate_pct=Decimal(str(metrics.win_rate_pct)),
        profit_factor=Decimal(str(metrics.profit_factor)),
        total_trades=metrics.total_trades,
        avg_hold_hours=Decimal(str(metrics.avg_hold_hours)),
        report_json={
            "final_equity_usd": metrics.final_equity_usd,
            "equity_curve": metrics.equity_curve,
            "trades": metrics.trades,
        },
        completed_at=datetime.now(timezone.utc),
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    return _serialize_backtest(run)


@router.get("")
async def list_backtests(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    rows = (
        await db.execute(
            select(BacktestRun)
            .where(BacktestRun.user_id == user.id)
            .order_by(desc(BacktestRun.created_at))
            .limit(30)
        )
    ).scalars().all()
    return [_serialize_backtest(r, include_report=False) for r in rows]


@router.get("/{backtest_id}")
async def get_backtest_detail(
    backtest_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    run = (
        await db.execute(
            select(BacktestRun).where(
                BacktestRun.id == backtest_id,
                BacktestRun.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found")
    return _serialize_backtest(run, include_report=True)


def _serialize_backtest(run: BacktestRun, include_report: bool = True) -> dict[str, object]:
    out: dict[str, object] = {
        "id": str(run.id),
        "strategy_id": str(run.strategy_id),
        "exchange_id": run.exchange_id,
        "symbols": run.symbols,
        "timeframe": run.timeframe,
        "start_time": run.start_time.isoformat(),
        "end_time": run.end_time.isoformat(),
        "initial_capital_usd": float(run.initial_capital_usd),
        "fee_bps": float(run.fee_bps),
        "slippage_bps": float(run.slippage_bps),
        "status": run.status,
        "total_return_pct": float(run.total_return_pct or 0),
        "sharpe_ratio": float(run.sharpe_ratio or 0),
        "sortino_ratio": float(run.sortino_ratio or 0),
        "max_drawdown_pct": float(run.max_drawdown_pct or 0),
        "win_rate_pct": float(run.win_rate_pct or 0),
        "profit_factor": float(run.profit_factor or 0),
        "total_trades": int(run.total_trades or 0),
        "avg_hold_hours": float(run.avg_hold_hours or 0),
        "params_snapshot": run.params_snapshot,
        "created_at": run.created_at.isoformat(),
    }
    if include_report:
        out["report"] = run.report_json
    return out
