from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd

from app.modules.analytics.indicators import enrich_indicators
from app.modules.strategies.base import BaseStrategy, SignalIntent, StrategyContext


def _ensure_indicators(df: pd.DataFrame) -> pd.DataFrame:
    required = {
        "ema_20", "ema_50", "ema_200", "rsi_14", "atr_14",
        "adx_14", "donchian_high_20", "bb_lower_20", "bb_mid_20",
    }
    if required.issubset(df.columns):
        return df
    return enrich_indicators(df)


def _dec(val: float) -> Decimal:
    return Decimal(str(round(float(val), 8)))


class EmaPullbackSwingStrategy(BaseStrategy):
    """
    Template 1: EMA Trend Pullback Swing (4h / 1d Spot)
    - Uptrend filter: Close > EMA200 and EMA20 > EMA50
    - Entry: Recent pullback touched near EMA20 + RSI(14) rebounds upward in sweet spot
    - Exit: Trend structure breaks (Close < EMA50) or SL/TP/Trailing hit in Fast Loop
    """

    strategy_type = "ema_pullback_swing"

    def evaluate(self, ctx: StrategyContext) -> SignalIntent:
        df = _ensure_indicators(ctx.candles)
        ts = df.index[-1].to_pydatetime()
        if len(df) < 60:
            return SignalIntent("HOLD", 0.0, "Insufficient warmup candles", ts)

        p: dict[str, Any] = ctx.params or {}
        pullback_tol = float(p.get("pullback_tolerance_pct", 2.5)) / 100.0
        rsi_rebound = float(p.get("rsi_rebound", 45.0))
        rsi_max = float(p.get("rsi_max", 68.0))
        atr_sl_mult = float(p.get("atr_sl_mult", 2.0))
        atr_tp_mult = float(p.get("atr_tp_mult", 4.0))

        cur = df.iloc[-1]
        prev = df.iloc[-2]
        close = float(cur["close"])
        ema20 = float(cur["ema_20"]) if pd.notna(cur["ema_20"]) else close
        ema50 = float(cur["ema_50"]) if pd.notna(cur["ema_50"]) else close
        ema200 = float(cur["ema_200"]) if pd.notna(cur["ema_200"]) else ema50
        rsi_cur = float(cur["rsi_14"])
        rsi_prev = float(prev["rsi_14"])
        atr_val = float(cur["atr_14"]) if pd.notna(cur["atr_14"]) else close * 0.02

        if ctx.position is not None:
            if close < ema50 and cur["macd_hist"] < 0:
                return SignalIntent(
                    action="SELL",
                    confidence=0.80,
                    reason=f"Trend breakdown: close ({close:.4f}) below EMA50 ({ema50:.4f})",
                    candle_close_time=ts,
                )
            return SignalIntent("HOLD", 0.0, "Holding swing position in uptrend", ts)

        uptrend = close > ema200 and ema20 > ema50
        recent_low = float(df["low"].iloc[-3:].min())
        touched_pullback_zone = recent_low <= ema20 * (1.0 + pullback_tol) and close >= ema20 * 0.99
        momentum_rebound = rsi_cur >= rsi_rebound and rsi_cur <= rsi_max and rsi_cur > rsi_prev

        if uptrend and touched_pullback_zone and momentum_rebound:
            sl_price = max(close - atr_sl_mult * atr_val, close * 0.85)
            tp_price = close + atr_tp_mult * atr_val
            return SignalIntent(
                action="BUY",
                confidence=0.82,
                reason=(
                    f"EMA Pullback Swing: uptrend confirmed, pullback to EMA20 ({ema20:.4f}), "
                    f"RSI rebound {rsi_prev:.1f}->{rsi_cur:.1f}"
                ),
                candle_close_time=ts,
                allocation_fraction=Decimal("1.0"),
                suggested_sl_price=_dec(sl_price),
                suggested_tp_price=_dec(tp_price),
            )

        return SignalIntent("HOLD", 0.0, "Waiting for EMA pullback setup", ts)


class BreakoutAtrSwingStrategy(BaseStrategy):
    """
    Template 2: Volatility Breakout Swing (4h Spot)
    - Entry: Close breaks above prior 20-bar Donchian High with Volume & ADX confirmation
    - Exit: Close drops below Donchian Low 20 or EMA50 breakdown (plus Fast Loop SL/Trailing)
    """

    strategy_type = "breakout_atr_swing"

    def evaluate(self, ctx: StrategyContext) -> SignalIntent:
        df = _ensure_indicators(ctx.candles)
        ts = df.index[-1].to_pydatetime()
        if len(df) < 55:
            return SignalIntent("HOLD", 0.0, "Insufficient warmup candles", ts)

        p: dict[str, Any] = ctx.params or {}
        vol_mult = float(p.get("volume_mult", 1.3))
        adx_min = float(p.get("adx_min", 20.0))
        atr_sl_mult = float(p.get("atr_sl_mult", 2.2))
        atr_tp_mult = float(p.get("atr_tp_mult", 5.0))
        require_macro_uptrend = bool(p.get("require_macro_uptrend", True))

        cur = df.iloc[-1]
        close = float(cur["close"])
        d_high = cur["donchian_high_20"]
        d_low = cur["donchian_low_20"]
        ema50 = float(cur["ema_50"]) if pd.notna(cur["ema_50"]) else close
        ema200 = float(cur["ema_200"]) if pd.notna(cur["ema_200"]) else ema50
        adx_val = float(cur["adx_14"]) if pd.notna(cur["adx_14"]) else 0.0
        vol_ratio = float(cur["volume_ratio_20"]) if pd.notna(cur["volume_ratio_20"]) else 0.0
        atr_val = float(cur["atr_14"]) if pd.notna(cur["atr_14"]) else close * 0.025

        if pd.isna(d_high) or pd.isna(d_low):
            return SignalIntent("HOLD", 0.0, "Warming up Donchian channels", ts)

        if ctx.position is not None:
            if close < float(d_low) or close < ema50:
                return SignalIntent(
                    action="SELL",
                    confidence=0.80,
                    reason=f"Breakout failed / trend lost (close {close:.4f} < support)",
                    candle_close_time=ts,
                )
            return SignalIntent("HOLD", 0.0, "Riding breakout swing", ts)

        if require_macro_uptrend and close < ema200:
            return SignalIntent("HOLD", 0.0, "Macro bear filter active (Close < EMA200)", ts)

        if close > float(d_high) and vol_ratio >= vol_mult and adx_val >= adx_min:
            sl_price = max(close - atr_sl_mult * atr_val, close * 0.85)
            tp_price = close + atr_tp_mult * atr_val
            return SignalIntent(
                action="BUY",
                confidence=0.85,
                reason=(
                    f"Donchian 20 Breakout: close ({close:.4f}) > {float(d_high):.4f}, "
                    f"Vol {vol_ratio:.2f}x, ADX {adx_val:.1f}"
                ),
                candle_close_time=ts,
                allocation_fraction=Decimal("1.0"),
                suggested_sl_price=_dec(sl_price),
                suggested_tp_price=_dec(tp_price),
            )

        return SignalIntent("HOLD", 0.0, "No breakout signal", ts)


class SmartDcaSpotStrategy(BaseStrategy):
    """
    Template 3: Smart DCA Accumulation Swing (1d / 4h Spot)
    - Splits capital into N tranches (default 4)
    - Buys initial tranche in oversold RSI zone, adds safety tranches only on deep dips
    - Takes profit automatically on swing rally target when RSI reaches exit zone
    """

    strategy_type = "smart_dca_spot"

    def evaluate(self, ctx: StrategyContext) -> SignalIntent:
        df = _ensure_indicators(ctx.candles)
        ts = df.index[-1].to_pydatetime()
        if len(df) < 50:
            return SignalIntent("HOLD", 0.0, "Insufficient warmup candles", ts)

        p: dict[str, Any] = ctx.params or {}
        max_tranches = max(1, int(p.get("max_tranches", 4)))
        rsi_entry = float(p.get("rsi_entry", 35.0))
        safety_step_pct = float(p.get("safety_step_pct", 6.0)) / 100.0
        target_profit_pct = float(p.get("target_profit_pct", 10.0)) / 100.0
        rsi_exit = float(p.get("rsi_exit", 62.0))
        require_reversal_candle = bool(p.get("require_reversal_candle", True))

        cur = df.iloc[-1]
        prev = df.iloc[-2]
        close = float(cur["close"])
        open_px = float(cur["open"])
        rsi_cur = float(cur["rsi_14"])
        rsi_prev = float(prev["rsi_14"])
        ema50 = float(cur["ema_50"]) if pd.notna(cur["ema_50"]) else close
        tranche_frac = (Decimal("1.0") / Decimal(str(max_tranches))).quantize(Decimal("0.0001"))

        reversal_ok = (not require_reversal_candle) or (close > open_px and rsi_cur > rsi_prev)

        if ctx.position is None:
            oversold = (rsi_cur <= rsi_entry or close <= ema50 * 0.93) and reversal_ok
            if oversold:
                return SignalIntent(
                    action="BUY",
                    confidence=0.78,
                    reason=(
                        f"Smart DCA Tranche #1: RSI={rsi_cur:.1f} <= {rsi_entry} "
                        f"with reversal confirmation"
                    ),
                    candle_close_time=ts,
                    allocation_fraction=tranche_frac,
                    suggested_tp_price=_dec(close * (1.0 + target_profit_pct)),
                )
            return SignalIntent("HOLD", 0.0, "Waiting for confirmed oversold DCA zone", ts)

        # Open position exists: check Take Profit first
        avg_entry = float(ctx.position.entry_price_avg)
        unrealized_pct = (close - avg_entry) / max(avg_entry, 1e-9)
        if unrealized_pct >= target_profit_pct and rsi_cur >= rsi_exit:
            return SignalIntent(
                action="SELL",
                confidence=0.86,
                reason=(
                    f"Smart DCA Swing TP: +{unrealized_pct * 100:.2f}% profit "
                    f"(RSI={rsi_cur:.1f})"
                ),
                candle_close_time=ts,
            )

        # Otherwise check if eligible for next safety tranche on deeper pullback
        if ctx.position.tranches_filled < max_tranches and ctx.available_quote_usd > Decimal("10"):
            next_dip_threshold = avg_entry * (1.0 - safety_step_pct)
            if close <= next_dip_threshold and rsi_cur <= (rsi_entry + 6.0) and reversal_ok:
                return SignalIntent(
                    action="BUY",
                    confidence=0.75,
                    reason=(
                        f"Smart DCA Safety Tranche #{ctx.position.tranches_filled + 1}: "
                        f"price {close:.4f} <= {next_dip_threshold:.4f}"
                    ),
                    candle_close_time=ts,
                    allocation_fraction=tranche_frac,
                )

        return SignalIntent("HOLD", 0.0, "Holding Smart DCA accumulation position", ts)


class MeanReversionOversoldSwingStrategy(BaseStrategy):
    """
    Template 4: Oversold Capitulation Bounce Swing (4h / 1d Downtrend-Optimized Spot)
    Built specifically for bear/downtrend & choppy markets:
    - Waits for extreme washout (RSI <= 30 + touch below Bollinger Lower Band 20)
    - Requires exhaustion reversal confirmation (bullish green candle + RSI turning up + volume spike)
    - Uses tight swing-low ATR Stop-Loss and exits quickly on relief rally back to EMA20/BB Mid
    """

    strategy_type = "mean_reversion_oversold_swing"

    def evaluate(self, ctx: StrategyContext) -> SignalIntent:
        df = _ensure_indicators(ctx.candles)
        ts = df.index[-1].to_pydatetime()
        if len(df) < 55:
            return SignalIntent("HOLD", 0.0, "Insufficient warmup candles", ts)

        p: dict[str, Any] = ctx.params or {}
        rsi_washout = float(p.get("rsi_washout", 30.0))
        rsi_exit = float(p.get("rsi_exit", 52.0))
        vol_spike = float(p.get("volume_spike", 1.2))
        atr_sl_buffer = float(p.get("atr_sl_buffer", 0.8))

        cur = df.iloc[-1]
        prev = df.iloc[-2]
        close = float(cur["close"])
        open_px = float(cur["open"])
        rsi_cur = float(cur["rsi_14"])
        rsi_prev = float(prev["rsi_14"])
        ema20 = float(cur["ema_20"]) if pd.notna(cur["ema_20"]) else close
        bb_low = cur["bb_lower_20"]
        bb_mid = cur["bb_mid_20"]
        atr_val = float(cur["atr_14"]) if pd.notna(cur["atr_14"]) else close * 0.02

        if pd.isna(bb_low) or pd.isna(bb_mid):
            return SignalIntent("HOLD", 0.0, "Warming up Bollinger Bands", ts)

        if ctx.position is not None:
            # Lock in relief-rally mean reversion promptly before macro bear trend resumes
            if close >= float(bb_mid) or (close >= ema20 and rsi_cur >= rsi_exit):
                return SignalIntent(
                    action="SELL",
                    confidence=0.84,
                    reason=(
                        f"Mean-Reversion Relief Rally Target Hit: close ({close:.4f}) "
                        f"reached EMA20/BB Mid (RSI {rsi_cur:.1f})"
                    ),
                    candle_close_time=ts,
                )
            return SignalIntent("HOLD", 0.0, "Holding oversold bounce position", ts)

        recent_slice = df.iloc[-3:]
        recent_min_rsi = float(recent_slice["rsi_14"].min())
        recent_min_low = float(recent_slice["low"].min())
        recent_max_vol = float(recent_slice["volume_ratio_20"].fillna(0).max())

        stretched_below_bb = recent_min_low <= float(bb_low) * 1.005
        bullish_reversal = close > open_px and rsi_cur > rsi_prev and close > float(prev["low"])

        if (
            recent_min_rsi <= rsi_washout
            and stretched_below_bb
            and bullish_reversal
            and recent_max_vol >= vol_spike
        ):
            sl_price = max(recent_min_low - atr_sl_buffer * atr_val, close * 0.90)
            tp_price = max(float(bb_mid), close + 2.0 * atr_val)
            return SignalIntent(
                action="BUY",
                confidence=0.83,
                reason=(
                    f"Capitulation Bounce: RSI washout {recent_min_rsi:.1f}->{rsi_cur:.1f}, "
                    f"BB lower stretch & bullish reversal (Vol {recent_max_vol:.2f}x)"
                ),
                candle_close_time=ts,
                allocation_fraction=Decimal("0.65"),  # Conservative sizing in downtrend regime
                suggested_sl_price=_dec(sl_price),
                suggested_tp_price=_dec(tp_price),
            )

        return SignalIntent("HOLD", 0.0, "Waiting for capitulation washout + reversal bar", ts)
