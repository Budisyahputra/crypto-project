from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

import pandas as pd


@dataclass(frozen=True)
class OpenPositionView:
    entry_price_avg: Decimal
    quantity: Decimal
    cost_quote_usd: Decimal
    stop_loss_price: Decimal | None = None
    take_profit_price: Decimal | None = None
    highest_price_seen: Decimal | None = None
    tranches_filled: int = 1


@dataclass(frozen=True)
class StrategyContext:
    symbol: str
    timeframe: str
    candles: pd.DataFrame  # Strictly closed candles up to current evaluation bar
    position: OpenPositionView | None
    available_quote_usd: Decimal
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SignalIntent:
    action: Literal["BUY", "SELL", "HOLD"]
    confidence: float
    reason: str
    candle_close_time: datetime
    allocation_fraction: Decimal = Decimal("1.0")
    suggested_sl_price: Decimal | None = None
    suggested_tp_price: Decimal | None = None


class BaseStrategy(ABC):
    """Deterministic strategy contract shared by Backtest, Paper, and Live engines."""

    strategy_type: str = "base"

    @abstractmethod
    def evaluate(self, ctx: StrategyContext) -> SignalIntent:
        """Return a Spot-only BUY/SELL/HOLD intent based solely on closed candles."""
        raise NotImplementedError
