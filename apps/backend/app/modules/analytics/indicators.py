from __future__ import annotations

import numpy as np
import pandas as pd


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False, min_periods=length).mean()


def rma(series: pd.Series, length: int) -> pd.Series:
    """Wilder's Moving Average (matches TradingView RSI/ATR/ADX)."""
    return series.ewm(alpha=1.0 / length, adjust=False, min_periods=length).mean()


def rsi(series: pd.Series, length: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = rma(gain, length)
    avg_loss = rma(loss, length)
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    result = 100.0 - (100.0 / (1.0 + rs))
    return result.fillna(50.0).clip(0.0, 100.0)


def macd(
    series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    ema_fast = ema(series, fast)
    ema_slow = ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return rma(tr, length)


def adx(df: pd.DataFrame, length: int = 14) -> pd.Series:
    up_move = df["high"].diff()
    down_move = -df["low"].diff()

    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
        index=df.index,
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
        index=df.index,
    )
    atr_val = atr(df, length).replace(0.0, np.nan)
    plus_di = 100.0 * rma(plus_dm, length) / atr_val
    minus_di = 100.0 * rma(minus_dm, length) / atr_val
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)).fillna(0.0)
    return rma(dx, length)


def enrich_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Compute all core Spot Swing TA indicators cleanly without look-ahead bias."""
    if df.empty:
        return df.copy()

    out = df.copy()
    close = out["close"].astype(float)
    volume = out["volume"].astype(float)

    out["ema_20"] = ema(close, 20)
    out["ema_50"] = ema(close, 50)
    out["ema_200"] = ema(close, 200)
    out["rsi_14"] = rsi(close, 14)

    macd_line, macd_sig, macd_hist = macd(close, 12, 26, 9)
    out["macd"] = macd_line
    out["macd_signal"] = macd_sig
    out["macd_hist"] = macd_hist

    out["atr_14"] = atr(out, 14)
    out["atr_pct"] = (out["atr_14"] / close.replace(0.0, np.nan)) * 100.0
    out["adx_14"] = adx(out, 14)

    vol_ma20 = volume.rolling(window=20, min_periods=5).mean()
    out["volume_ratio_20"] = volume / vol_ma20.replace(0.0, np.nan)

    # Shifted by 1 bar so breakout check compares current close against PRIOR 20 bars (no look-ahead)
    out["donchian_high_20"] = out["high"].rolling(window=20, min_periods=20).max().shift(1)
    out["donchian_low_20"] = out["low"].rolling(window=20, min_periods=20).min().shift(1)

    # Bollinger Bands (20, 2.0) for Oversold Mean-Reversion / Capitulation Bounce detection
    bb_mid = close.rolling(window=20, min_periods=20).mean()
    bb_std = close.rolling(window=20, min_periods=20).std(ddof=0)
    out["bb_mid_20"] = bb_mid
    out["bb_upper_20"] = bb_mid + (2.0 * bb_std)
    out["bb_lower_20"] = bb_mid - (2.0 * bb_std)

    return out
