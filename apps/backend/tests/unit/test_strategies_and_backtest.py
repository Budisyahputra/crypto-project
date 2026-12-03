from __future__ import annotations

import numpy as np
import pandas as pd

from app.modules.backtest.engine import run_event_driven_backtest
from app.modules.strategies.registry import get_strategy_instance


def _make_synthetic_swing_candles(bars: int = 320) -> pd.DataFrame:
    """Create a realistic synthetic Spot swing price series with trends, dips, and breakouts."""
    idx = pd.date_range("2025-01-01", periods=bars, freq="4h", tz="UTC")
    rng = np.random.default_rng(42)

    # Trend + cyclical swing wave + noise
    t = np.arange(bars, dtype=float)
    base = 100.0 + (0.28 * t) + 14.0 * np.sin(t / 12.0) + rng.normal(0, 0.8, size=bars)
    close = np.maximum(base, 20.0)
    open_px = np.roll(close, 1)
    open_px[0] = close[0]
    high = np.maximum(open_px, close) + rng.uniform(0.5, 2.2, size=bars)
    low = np.minimum(open_px, close) - rng.uniform(0.5, 2.2, size=bars)
    volume = rng.uniform(1000, 3500, size=bars)
    # Inject volume surges on swing highs
    volume[t % 24 < 3] *= 2.4

    return pd.DataFrame(
        {
            "open": open_px,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "quote_volume": close * volume,
        },
        index=idx,
    )


def test_all_three_spot_swing_templates_run_deterministically_in_backtest() -> None:
    df = _make_synthetic_swing_candles(320)

    for strategy_type in (
        "ema_pullback_swing",
        "breakout_atr_swing",
        "smart_dca_spot",
        "mean_reversion_oversold_swing",
    ):
        strategy = get_strategy_instance(strategy_type)
        m1 = run_event_driven_backtest(
            strategy=strategy,
            candles_df=df,
            symbol="SOL/USDT",
            timeframe="4h",
            initial_capital_usd=1000.0,
            fee_bps=10.0,
            slippage_bps=5.0,
            stop_loss_pct=5.0,
            take_profit_pct=12.0,
            trailing_stop_pct=4.0,
        )
        m2 = run_event_driven_backtest(
            strategy=strategy,
            candles_df=df,
            symbol="SOL/USDT",
            timeframe="4h",
            initial_capital_usd=1000.0,
            fee_bps=10.0,
            slippage_bps=5.0,
            stop_loss_pct=5.0,
            take_profit_pct=12.0,
            trailing_stop_pct=4.0,
        )

        # Determinism check
        assert m1.total_return_pct == m2.total_return_pct
        assert m1.total_trades == m2.total_trades
        assert m1.final_equity_usd > 0
        assert len(m1.equity_curve) > 50
        assert 0.0 <= m1.max_drawdown_pct <= 100.0
