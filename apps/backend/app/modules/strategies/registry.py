from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import StrategyDefinition
from app.modules.strategies.base import BaseStrategy
from app.modules.strategies.templates import (
    BreakoutAtrSwingStrategy,
    EmaPullbackSwingStrategy,
    MeanReversionOversoldSwingStrategy,
    SmartDcaSpotStrategy,
)

STRATEGY_REGISTRY: dict[str, type[BaseStrategy]] = {
    "ema_pullback_swing": EmaPullbackSwingStrategy,
    "breakout_atr_swing": BreakoutAtrSwingStrategy,
    "smart_dca_spot": SmartDcaSpotStrategy,
    "mean_reversion_oversold_swing": MeanReversionOversoldSwingStrategy,
}

SYSTEM_STRATEGY_TEMPLATES: list[dict[str, Any]] = [
    {
        "slug": "ema-pullback-swing",
        "name": "EMA Trend Pullback Swing",
        "description": (
            "Spot trend-following swing bot. Filters macro uptrends (Close > EMA200 & EMA20 > EMA50), "
            "enters on pullbacks to EMA20 with RSI momentum rebound, and protects gains with ATR Trailing Stop."
        ),
        "strategy_type": "ema_pullback_swing",
        "default_timeframe": "4h",
        "default_params_json": {
            "pullback_tolerance_pct": 2.5,
            "rsi_rebound": 45.0,
            "rsi_max": 68.0,
            "atr_sl_mult": 2.0,
            "atr_tp_mult": 4.0,
        },
        "params_schema_json": {
            "pullback_tolerance_pct": {"type": "number", "min": 0.5, "max": 8.0, "label": "EMA20 Pullback Tolerance (%)"},
            "rsi_rebound": {"type": "number", "min": 30, "max": 60, "label": "RSI Rebound Floor"},
            "rsi_max": {"type": "number", "min": 55, "max": 80, "label": "RSI Max Entry"},
            "atr_sl_mult": {"type": "number", "min": 1.0, "max": 5.0, "label": "ATR Stop-Loss Multiplier"},
            "atr_tp_mult": {"type": "number", "min": 1.5, "max": 10.0, "label": "ATR Take-Profit Multiplier"},
        },
    },
    {
        "slug": "volatility-breakout-swing",
        "name": "Volatility Breakout Swing (Donchian + ADX)",
        "description": (
            "Captures major Spot swing breakouts above 20-candle Donchian highs confirmed by "
            "volume expansion (>1.3x MA20) and trend strength (ADX > 20)."
        ),
        "strategy_type": "breakout_atr_swing",
        "default_timeframe": "4h",
        "default_params_json": {
            "volume_mult": 1.3,
            "adx_min": 20.0,
            "atr_sl_mult": 2.2,
            "atr_tp_mult": 5.0,
        },
        "params_schema_json": {
            "volume_mult": {"type": "number", "min": 1.0, "max": 4.0, "label": "Volume Expansion Multiplier"},
            "adx_min": {"type": "number", "min": 12, "max": 40, "label": "Minimum ADX(14)"},
            "atr_sl_mult": {"type": "number", "min": 1.0, "max": 5.0, "label": "ATR Stop-Loss Multiplier"},
            "atr_tp_mult": {"type": "number", "min": 2.0, "max": 12.0, "label": "ATR Take-Profit Multiplier"},
        },
    },
    {
        "slug": "smart-dca-spot-swing",
        "name": "Smart DCA Accumulation Swing",
        "description": (
            "Accumulates Spot positions across up to 4 tranches during oversold RSI dips "
            "and automatically exits on swing rallies (+12% target + RSI confirmation)."
        ),
        "strategy_type": "smart_dca_spot",
        "default_timeframe": "1d",
        "default_params_json": {
            "max_tranches": 4,
            "rsi_entry": 38.0,
            "safety_step_pct": 5.0,
            "target_profit_pct": 12.0,
            "rsi_exit": 66.0,
        },
        "params_schema_json": {
            "max_tranches": {"type": "integer", "min": 1, "max": 8, "label": "Max Accumulation Tranches"},
            "rsi_entry": {"type": "number", "min": 20, "max": 50, "label": "Oversold RSI Entry"},
            "safety_step_pct": {"type": "number", "min": 2.0, "max": 15.0, "label": "Dip Step Between Tranches (%)"},
            "target_profit_pct": {"type": "number", "min": 3.0, "max": 40.0, "label": "Swing Take-Profit Target (%)"},
            "rsi_exit": {"type": "number", "min": 55, "max": 85, "label": "RSI Exit Confirmation"},
        },
    },
    {
        "slug": "oversold-capitulation-bounce",
        "name": "Oversold Capitulation Bounce (Downtrend Ready)",
        "description": (
            "Engineered for bear/downtrend relief-rally swings. Waits for extreme RSI washout (<=30) "
            "below the 20-bar Bollinger Lower Band plus a confirmed green reversal bar & volume spike, "
            "using conservative 65% sizing and quick mean-reversion exit at EMA20 / BB Mid."
        ),
        "strategy_type": "mean_reversion_oversold_swing",
        "default_timeframe": "4h",
        "default_params_json": {
            "rsi_washout": 30.0,
            "rsi_exit": 52.0,
            "volume_spike": 1.2,
            "atr_sl_buffer": 0.8,
        },
        "params_schema_json": {
            "rsi_washout": {"type": "number", "min": 18, "max": 38, "label": "Extreme RSI Washout Floor"},
            "rsi_exit": {"type": "number", "min": 45, "max": 70, "label": "Relief Rally RSI Exit"},
            "volume_spike": {"type": "number", "min": 1.0, "max": 3.0, "label": "Capitulation Volume Spike"},
            "atr_sl_buffer": {"type": "number", "min": 0.3, "max": 2.5, "label": "Swing Low ATR Stop Buffer"},
        },
    },
]


def get_strategy_instance(strategy_type: str) -> BaseStrategy:
    cls = STRATEGY_REGISTRY.get(strategy_type)
    if cls is None:
        raise ValueError(f"Unknown strategy_type: {strategy_type}")
    return cls()


async def seed_system_strategies(db: AsyncSession) -> int:
    created = 0
    for item in SYSTEM_STRATEGY_TEMPLATES:
        existing = (
            await db.execute(
                select(StrategyDefinition).where(
                    StrategyDefinition.slug == item["slug"],
                    StrategyDefinition.is_system_template.is_(True),
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                StrategyDefinition(
                    user_id=None,
                    slug=item["slug"],
                    name=item["name"],
                    description=item["description"],
                    strategy_type=item["strategy_type"],
                    default_timeframe=item["default_timeframe"],
                    params_schema_json=item["params_schema_json"],
                    default_params_json=item["default_params_json"],
                    is_system_template=True,
                )
            )
            created += 1
    if created:
        await db.commit()
    return created
