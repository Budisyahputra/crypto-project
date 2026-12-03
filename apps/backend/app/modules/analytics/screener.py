from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import AlertRule, ScreenerSnapshot, User
from app.modules.analytics.indicators import enrich_indicators
from app.modules.notifications.telegram import send_telegram_message

logger = logging.getLogger(__name__)


def _safe_dec(value: Any, places: str = "0.0001") -> Decimal | None:
    if value is None or pd.isna(value):
        return None
    return Decimal(str(round(float(value), 8)))


def score_swing_setup(latest: pd.Series) -> tuple[str, Decimal]:
    """
    Classify trend regime and produce a 0-100 Swing Opportunity Score
    combining Trend Alignment, Pullback/Momentum Quality, ADX, and Volume.
    """
    close = float(latest["close"])
    ema20 = float(latest["ema_20"]) if pd.notna(latest.get("ema_20")) else close
    ema50 = float(latest["ema_50"]) if pd.notna(latest.get("ema_50")) else close
    ema200 = float(latest["ema_200"]) if pd.notna(latest.get("ema_200")) else ema50
    rsi14 = float(latest["rsi_14"]) if pd.notna(latest.get("rsi_14")) else 50.0
    adx14 = float(latest["adx_14"]) if pd.notna(latest.get("adx_14")) else 15.0
    macd_hist = float(latest["macd_hist"]) if pd.notna(latest.get("macd_hist")) else 0.0
    vol_ratio = float(latest["volume_ratio_20"]) if pd.notna(latest.get("volume_ratio_20")) else 1.0

    # Trend Regime Classification
    if close > ema200 and ema20 > ema50:
        regime = "uptrend"
    elif close < ema200 and ema20 < ema50:
        regime = "downtrend"
    else:
        regime = "ranging"

    score = 50.0
    # 1. Trend Structure (+/- 20 pts)
    if regime == "uptrend":
        score += 18.0
        # Healthy pullback near EMA20 in uptrend gets bonus
        dist_ema20_pct = abs(close - ema20) / max(ema20, 1e-9) * 100.0
        if dist_ema20_pct <= 2.5:
            score += 7.0
    elif regime == "downtrend":
        score -= 18.0

    # 2. RSI Sweet Spot for Spot Swing Entries (35..60 bullish recovery / oversold DCA)
    if 40.0 <= rsi14 <= 58.0 and regime == "uptrend":
        score += 10.0
    elif rsi14 < 32.0:
        score += 8.0  # Oversold bounce / Smart DCA zone
    elif rsi14 > 75.0:
        score -= 12.0  # Overbought chase penalty

    # 3. Momentum & Trend Strength
    if macd_hist > 0:
        score += 6.0
    if adx14 >= 20.0:
        score += 5.0
    if vol_ratio >= 1.3:
        score += 6.0

    clamped = max(0.0, min(100.0, round(score, 2)))
    return regime, Decimal(str(clamped))


async def compute_and_store_screener_snapshot(
    db: AsyncSession,
    exchange_id: str,
    symbol: str,
    timeframe: str,
    candles_df: pd.DataFrame,
) -> dict[str, Any] | None:
    if candles_df.empty or len(candles_df) < 30:
        return None

    enriched = enrich_indicators(candles_df)
    latest = enriched.iloc[-1]
    computed_at = enriched.index[-1].to_pydatetime()
    regime, swing_score = score_swing_setup(latest)

    row = {
        "computed_at": computed_at,
        "exchange_id": exchange_id.lower(),
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "close_price": _safe_dec(latest["close"]),
        "rsi_14": _safe_dec(latest.get("rsi_14")),
        "ema_20": _safe_dec(latest.get("ema_20")),
        "ema_50": _safe_dec(latest.get("ema_50")),
        "ema_200": _safe_dec(latest.get("ema_200")),
        "macd_hist": _safe_dec(latest.get("macd_hist")),
        "atr_14": _safe_dec(latest.get("atr_14")),
        "atr_pct": _safe_dec(latest.get("atr_pct")),
        "adx_14": _safe_dec(latest.get("adx_14")),
        "volume_ratio_20": _safe_dec(latest.get("volume_ratio_20")),
        "trend_regime": regime,
        "swing_score": swing_score,
        "extra_metrics": {
            "donchian_high_20": (
                float(latest["donchian_high_20"])
                if pd.notna(latest.get("donchian_high_20"))
                else None
            ),
            "donchian_low_20": (
                float(latest["donchian_low_20"])
                if pd.notna(latest.get("donchian_low_20"))
                else None
            ),
        },
    }

    stmt = pg_insert(ScreenerSnapshot).values(row)
    stmt = stmt.on_conflict_do_update(
        index_elements=["exchange_id", "symbol", "timeframe", "computed_at"],
        set_={
            "close_price": stmt.excluded.close_price,
            "rsi_14": stmt.excluded.rsi_14,
            "ema_20": stmt.excluded.ema_20,
            "ema_50": stmt.excluded.ema_50,
            "ema_200": stmt.excluded.ema_200,
            "macd_hist": stmt.excluded.macd_hist,
            "atr_14": stmt.excluded.atr_14,
            "atr_pct": stmt.excluded.atr_pct,
            "adx_14": stmt.excluded.adx_14,
            "volume_ratio_20": stmt.excluded.volume_ratio_20,
            "trend_regime": stmt.excluded.trend_regime,
            "swing_score": stmt.excluded.swing_score,
            "extra_metrics": stmt.excluded.extra_metrics,
        },
    )
    await db.execute(stmt)
    await db.commit()

    await evaluate_alert_rules(db, row)
    return row


def _matches_condition(snapshot: dict[str, Any], conditions: dict[str, Any]) -> bool:
    for field, rule in conditions.items():
        val = snapshot.get(field)
        if val is None:
            return False
        if isinstance(rule, dict):
            num = float(val)
            if "lt" in rule and not (num < float(rule["lt"])):
                return False
            if "lte" in rule and not (num <= float(rule["lte"])):
                return False
            if "gt" in rule and not (num > float(rule["gt"])):
                return False
            if "gte" in rule and not (num >= float(rule["gte"])):
                return False
        else:
            if str(val).lower() != str(rule).lower():
                return False
    return True


async def evaluate_alert_rules(db: AsyncSession, snapshot: dict[str, Any]) -> int:
    """Evaluate active user alert rules against the freshly computed screener snapshot."""
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(AlertRule, User)
        .join(User, User.id == AlertRule.user_id)
        .where(
            AlertRule.is_active.is_(True),
            AlertRule.exchange_id == snapshot["exchange_id"],
            AlertRule.timeframe == snapshot["timeframe"],
        )
    )
    triggered = 0
    for rule, user in result.all():
        if rule.symbol and rule.symbol.upper() != snapshot["symbol"]:
            continue
        if rule.last_triggered_at is not None:
            if now - rule.last_triggered_at < timedelta(minutes=rule.cooldown_minutes):
                continue
        if not _matches_condition(snapshot, rule.conditions_json or {}):
            continue

        rule.last_triggered_at = now
        triggered += 1
        if "telegram" in (rule.channels or []):
            msg = (
                f"<b>Swing Alert: {rule.name}</b>\n"
                f"Pair: <code>{snapshot['symbol']}</code> ({snapshot['exchange_id'].upper()} {snapshot['timeframe']})\n"
                f"Price: <b>{snapshot['close_price']}</b> | Regime: <b>{snapshot['trend_regime']}</b>\n"
                f"RSI(14): {snapshot['rsi_14']} | Swing Score: <b>{snapshot['swing_score']}/100</b>"
            )
            await send_telegram_message(msg, chat_id=user.telegram_chat_id)
    if triggered:
        await db.commit()
    return triggered
