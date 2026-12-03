from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from app.modules.analytics.indicators import enrich_indicators
from app.modules.strategies.base import BaseStrategy, OpenPositionView, StrategyContext


@dataclass
class BacktestTrade:
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    quantity: float
    pnl_usd: float
    pnl_pct: float
    fees_usd: float
    hold_hours: float
    close_reason: str


@dataclass
class BacktestMetrics:
    total_return_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown_pct: float
    win_rate_pct: float
    profit_factor: float
    total_trades: int
    avg_hold_hours: float
    final_equity_usd: float
    equity_curve: list[dict[str, Any]] = field(default_factory=list)
    trades: list[dict[str, Any]] = field(default_factory=list)


def run_event_driven_backtest(
    strategy: BaseStrategy,
    candles_df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    initial_capital_usd: float = 1000.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    stop_loss_pct: float = 5.0,
    take_profit_pct: float | None = 12.0,
    trailing_stop_pct: float | None = 4.0,
    strategy_params: dict[str, Any] | None = None,
) -> BacktestMetrics:
    """
    Deterministic bar-by-bar Spot Swing backtester.
    - Uses the EXACT same BaseStrategy.evaluate() contract as Paper & Live
    - Evaluates strictly closed bars (df.iloc[:i+1]) — zero look-ahead bias
    - Applies realistic fee_bps + slippage_bps on every fill
    - Conservatively checks Stop-Loss before Take-Profit within each bar
    """
    if candles_df.empty or len(candles_df) < 65:
        raise ValueError("Need at least 65 historical candles to run a reliable backtest")

    enriched = enrich_indicators(candles_df)
    fee_rate = fee_bps / 10_000.0
    slip_rate = slippage_bps / 10_000.0

    cash = float(initial_capital_usd)
    pos_qty = 0.0
    pos_entry_avg = 0.0
    pos_cost = 0.0
    pos_sl: float | None = None
    pos_tp: float | None = None
    pos_highest = 0.0
    pos_opened_ts: pd.Timestamp | None = None
    pos_fees = 0.0
    tranches_filled = 0

    trades: list[BacktestTrade] = []
    equity_points: list[dict[str, Any]] = []
    equity_values: list[float] = []

    warmup = 60
    for i in range(warmup, len(enriched)):
        bar = enriched.iloc[i]
        ts = enriched.index[i]
        bar_high = float(bar["high"])
        bar_low = float(bar["low"])
        bar_close = float(bar["close"])

        # Step 1: Intra-bar Risk Protection Check (SL -> Trailing -> TP)
        if pos_qty > 0.0:
            if bar_high > pos_highest:
                pos_highest = bar_high
                if trailing_stop_pct and trailing_stop_pct > 0:
                    trailed = pos_highest * (1.0 - trailing_stop_pct / 100.0)
                    if pos_sl is None or trailed > pos_sl:
                        pos_sl = trailed

            exit_price: float | None = None
            close_reason = ""
            if pos_sl is not None and bar_low <= pos_sl:
                exit_price = pos_sl * (1.0 - slip_rate)
                close_reason = "trailing_stop" if (trailing_stop_pct and pos_sl > pos_entry_avg) else "stop_loss"
            elif pos_tp is not None and bar_high >= pos_tp:
                exit_price = pos_tp * (1.0 - slip_rate)
                close_reason = "take_profit"

            if exit_price is not None:
                gross_proceeds = pos_qty * exit_price
                exit_fee = gross_proceeds * fee_rate
                net_proceeds = gross_proceeds - exit_fee
                cash += net_proceeds
                pnl_usd = net_proceeds - pos_cost
                pnl_pct = (pnl_usd / max(pos_cost, 1e-9)) * 100.0
                hold_hrs = (
                    (ts - pos_opened_ts).total_seconds() / 3600.0
                    if pos_opened_ts is not None
                    else 0.0
                )
                trades.append(
                    BacktestTrade(
                        entry_time=pos_opened_ts.isoformat() if pos_opened_ts else ts.isoformat(),
                        exit_time=ts.isoformat(),
                        entry_price=round(pos_entry_avg, 6),
                        exit_price=round(exit_price, 6),
                        quantity=round(pos_qty, 8),
                        pnl_usd=round(pnl_usd, 4),
                        pnl_pct=round(pnl_pct, 4),
                        fees_usd=round(pos_fees + exit_fee, 4),
                        hold_hours=round(hold_hrs, 2),
                        close_reason=close_reason,
                    )
                )
                pos_qty = 0.0
                pos_entry_avg = 0.0
                pos_cost = 0.0
                pos_sl = None
                pos_tp = None
                pos_highest = 0.0
                pos_opened_ts = None
                pos_fees = 0.0
                tranches_filled = 0

        # Step 2: Evaluate Shared Strategy on Strictly Closed Slice [:i+1]
        pos_view = (
            OpenPositionView(
                entry_price_avg=Decimal(str(round(pos_entry_avg, 8))),
                quantity=Decimal(str(round(pos_qty, 10))),
                cost_quote_usd=Decimal(str(round(pos_cost, 6))),
                stop_loss_price=Decimal(str(round(pos_sl, 8))) if pos_sl else None,
                take_profit_price=Decimal(str(round(pos_tp, 8))) if pos_tp else None,
                highest_price_seen=Decimal(str(round(pos_highest, 8))) if pos_highest else None,
                tranches_filled=tranches_filled,
            )
            if pos_qty > 0.0
            else None
        )

        ctx = StrategyContext(
            symbol=symbol,
            timeframe=timeframe,
            candles=enriched.iloc[: i + 1],
            position=pos_view,
            available_quote_usd=Decimal(str(round(cash, 6))),
            params=strategy_params or {},
        )
        signal = strategy.evaluate(ctx)

        if signal.action == "BUY" and cash >= 10.0:
            spend = min(cash, initial_capital_usd * float(signal.allocation_fraction))
            if spend >= 10.0:
                fill_price = bar_close * (1.0 + slip_rate)
                entry_fee = spend * fee_rate
                net_spend = spend - entry_fee
                bought_qty = net_spend / fill_price
                cash -= spend

                new_total_qty = pos_qty + bought_qty
                pos_entry_avg = (
                    ((pos_entry_avg * pos_qty) + (fill_price * bought_qty)) / new_total_qty
                )
                pos_qty = new_total_qty
                pos_cost += spend
                pos_fees += entry_fee
                tranches_filled += 1
                if pos_opened_ts is None:
                    pos_opened_ts = ts
                pos_highest = max(pos_highest, fill_price)

                # Apply bot SL/TP guardrails (taking tighter of suggested vs max stop_loss_pct)
                default_sl = pos_entry_avg * (1.0 - stop_loss_pct / 100.0)
                if signal.suggested_sl_price is not None:
                    pos_sl = max(default_sl, float(signal.suggested_sl_price))
                else:
                    pos_sl = default_sl

                if take_profit_pct:
                    pos_tp = pos_entry_avg * (1.0 + take_profit_pct / 100.0)
                elif signal.suggested_tp_price is not None:
                    pos_tp = float(signal.suggested_tp_price)

        elif signal.action == "SELL" and pos_qty > 0.0:
            fill_price = bar_close * (1.0 - slip_rate)
            gross_proceeds = pos_qty * fill_price
            exit_fee = gross_proceeds * fee_rate
            net_proceeds = gross_proceeds - exit_fee
            cash += net_proceeds
            pnl_usd = net_proceeds - pos_cost
            pnl_pct = (pnl_usd / max(pos_cost, 1e-9)) * 100.0
            hold_hrs = (
                (ts - pos_opened_ts).total_seconds() / 3600.0
                if pos_opened_ts is not None
                else 0.0
            )
            trades.append(
                BacktestTrade(
                    entry_time=pos_opened_ts.isoformat() if pos_opened_ts else ts.isoformat(),
                    exit_time=ts.isoformat(),
                    entry_price=round(pos_entry_avg, 6),
                    exit_price=round(fill_price, 6),
                    quantity=round(pos_qty, 8),
                    pnl_usd=round(pnl_usd, 4),
                    pnl_pct=round(pnl_pct, 4),
                    fees_usd=round(pos_fees + exit_fee, 4),
                    hold_hours=round(hold_hrs, 2),
                    close_reason="signal",
                )
            )
            pos_qty = 0.0
            pos_entry_avg = 0.0
            pos_cost = 0.0
            pos_sl = None
            pos_tp = None
            pos_highest = 0.0
            pos_opened_ts = None
            pos_fees = 0.0
            tranches_filled = 0

        # Mark-to-market equity
        mtm_equity = cash + (pos_qty * bar_close)
        equity_values.append(mtm_equity)
        equity_points.append({"time": int(ts.timestamp()), "equity": round(mtm_equity, 2)})

    final_equity = equity_values[-1] if equity_values else initial_capital_usd
    total_return_pct = ((final_equity - initial_capital_usd) / initial_capital_usd) * 100.0

    # Drawdown & Risk-adjusted Ratios
    eq_arr = np.array(equity_values, dtype=float)
    peaks = np.maximum.accumulate(eq_arr)
    dd_series = (peaks - eq_arr) / np.where(peaks > 0, peaks, 1.0) * 100.0
    max_drawdown_pct = float(dd_series.max()) if len(dd_series) else 0.0

    returns = np.diff(eq_arr) / np.where(eq_arr[:-1] > 0, eq_arr[:-1], 1.0)
    periods_per_year = {"15m": 35040, "1h": 8760, "4h": 2190, "1d": 365}.get(timeframe, 2190)
    if len(returns) > 2 and float(np.std(returns)) > 1e-12:
        sharpe = float(np.mean(returns) / np.std(returns) * math.sqrt(periods_per_year))
        downside = returns[returns < 0]
        down_std = float(np.std(downside)) if len(downside) > 1 else 0.0
        sortino = (
            float(np.mean(returns) / down_std * math.sqrt(periods_per_year))
            if down_std > 1e-12
            else sharpe
        )
    else:
        sharpe = 0.0
        sortino = 0.0

    wins = [t for t in trades if t.pnl_usd > 0]
    losses = [t for t in trades if t.pnl_usd <= 0]
    win_rate = (len(wins) / len(trades) * 100.0) if trades else 0.0
    gross_profit = sum(t.pnl_usd for t in wins)
    gross_loss = abs(sum(t.pnl_usd for t in losses))
    profit_factor = (
        round(gross_profit / gross_loss, 3)
        if gross_loss > 0
        else (99.0 if gross_profit > 0 else 0.0)
    )
    avg_hold = (sum(t.hold_hours for t in trades) / len(trades)) if trades else 0.0

    return BacktestMetrics(
        total_return_pct=round(total_return_pct, 4),
        sharpe_ratio=round(sharpe, 4),
        sortino_ratio=round(sortino, 4),
        max_drawdown_pct=round(max_drawdown_pct, 4),
        win_rate_pct=round(win_rate, 2),
        profit_factor=round(profit_factor, 3),
        total_trades=len(trades),
        avg_hold_hours=round(avg_hold, 2),
        final_equity_usd=round(final_equity, 2),
        equity_curve=equity_points[-400:],
        trades=[t.__dict__ for t in trades],
    )
