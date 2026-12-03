from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.config import get_settings

logger = logging.getLogger(__name__)


# ============================================================================
# Pydantic Structured Output Schemas (Official google-genai Interactions API)
# ============================================================================


class ScoredHeadlineItem(BaseModel):
    index: int = Field(description="0-based index of the article from the input list.")
    sentiment_label: Literal["bullish", "neutral", "bearish"] = Field(
        description="Market impact polarity for crypto Spot prices."
    )
    sentiment_score: float = Field(
        description="Polarity score between -1.0 (extreme bearish) and 1.0 (extreme bullish)."
    )
    mentioned_coins: list[str] = Field(
        description="Ticker symbols impacted from [BTC, ETH, SOL, BNB, XRP, AVAX, LINK, SUI]."
    )
    catalysts: list[str] = Field(
        description="Applicable catalysts from [ETF, Regulation, Macro/Fed, Security/Hack, DeFi/TVL, Institutional, Upgrade/Unlock, Exchange/Listing]."
    )
    impact_note: str = Field(
        description="One concise sentence explaining why this headline matters for Spot swing traders."
    )


class NewsSentimentBatchSchema(BaseModel):
    items: list[ScoredHeadlineItem] = Field(
        description="Structured sentiment assessment for each headline in order."
    )


class AISwingMarketBriefSchema(BaseModel):
    headline: str = Field(description="Punchy 1-line market regime headline (max 12 words).")
    regime_verdict: Literal["risk_on_uptrend", "choppy_transition", "risk_off_downtrend", "capitulation_watch"] = Field(
        description="Current macro Spot swing environment."
    )
    swing_stance: str = Field(
        description="Recommended tactical posture for Spot swing traders (e.g., Stay defensive in USDT, scale into oversold bounces, ride trend pullbacks)."
    )
    executive_summary: str = Field(
        description="3 concise sentences synthesizing Fear & Greed, macro liquidity, stablecoin/on-chain flows, and top news catalysts in Indonesian."
    )
    key_risks: list[str] = Field(
        description="Exactly 3 concise bullet points of primary downside/volatility risks right now (Indonesian)."
    )
    action_checklist: list[str] = Field(
        description="Exactly 3 practical non-financial-advice operational checks for Spot swing traders today (Indonesian)."
    )


class AICoinDeepDiveSchema(BaseModel):
    symbol: str = Field(description="Spot asset ticker, e.g. BTC.")
    overall_bias: Literal["bullish", "neutral", "bearish", "cautious_accumulation"] = Field(
        description="Multi-factor directional bias for Spot swing trading (days to weeks)."
    )
    conviction_score: int = Field(
        description="Integer 0 to 100 indicating alignment across TA, fundamentals, on-chain, and sentiment."
    )
    headline: str = Field(description="Concise 1-line research thesis for this coin in Indonesian.")
    technical_summary: str = Field(
        description="2 sentences summarizing 4h & 1d EMA structure, RSI, ADX, and volatility in Indonesian."
    )
    fundamental_onchain_summary: str = Field(
        description="2 sentences summarizing Market Cap/FDV dilution risk, ATH drawdown, Chain TVL, and Spot orderbook whale walls in Indonesian."
    )
    sentiment_catalyst_summary: str = Field(
        description="2 sentences summarizing recent news polarity and active catalysts for this coin in Indonesian."
    )
    bull_case: list[str] = Field(description="2-3 concise bullish triggers in Indonesian.")
    bear_case: list[str] = Field(description="2-3 concise bearish/invalidation risks in Indonesian.")
    key_levels_context: str = Field(
        description="Key structural price context (EMA 20/50/200 and nearest whale bid/ask wall levels) in Indonesian."
    )
    suggested_swing_approach: str = Field(
        description="Concrete tactical Spot swing template fit (EMA Pullback, Breakout, Smart DCA, or Oversold Bounce) + risk disclaimer in Indonesian."
    )


def _create_genai_client() -> Any | None:
    settings = get_settings()
    api_key = settings.gemini_api_key.strip()
    if not api_key:
        return None
    try:
        from google import genai  # Official google-genai >= 3.5.0 SDK

        # Tight timeout + minimal retries so transient 503 fails over immediately
        return genai.Client(
            api_key=api_key,
            http_options={"timeout": 25_000, "retry_options": {"attempts": 1}},
        )
    except Exception:
        try:
            from google import genai

            return genai.Client(api_key=api_key, http_options={"timeout": 25_000})
        except Exception as exc:
            logger.warning("google-genai SDK unavailable: %s", exc)
            return None


def _run_structured_interaction(
    model: str,
    system_instruction: str,
    prompt: str,
    schema_cls: type[BaseModel],
    fallback_models: tuple[str, ...] = (
        "gemini-3.5-flash-lite",
        "gemini-4-neon",
        "gemini-4-carbon",
        "gemini-3.1-flash-lite",
    ),
) -> tuple[BaseModel | None, str]:
    client = _create_genai_client()
    if client is None:
        return None, ""

    candidates: list[str] = [model]
    for fb in fallback_models:
        if fb not in candidates:
            candidates.append(fb)

    for candidate in candidates:
        try:
            interaction = client.interactions.create(
                model=candidate,
                system_instruction=system_instruction,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": schema_cls.model_json_schema(),
                },
                store=False,
                timeout=20.0,
            )
            raw_text = interaction.output_text
            if raw_text:
                return schema_cls.model_validate_json(raw_text), candidate
        except Exception as exc:
            logger.warning("Gemini Interactions API (%s) failed, trying fallback: %s", candidate, exc)
    return None, ""


async def score_news_batch_with_gemini(
    articles: list[dict[str, Any]], max_batch: int = 24
) -> tuple[dict[int, ScoredHeadlineItem], str]:
    """
    Score up to 24 crypto headlines in one fast structured call using gemini-3.5-flash-lite.
    Returns ({index -> ScoredHeadlineItem}, model_used); empty dict triggers lexicon fallback.
    """
    settings = get_settings()
    if not settings.gemini_api_key.strip() or not articles:
        return {}, ""

    batch = articles[:max_batch]
    compact_input = [
        {
            "index": idx,
            "source": a["source"],
            "title": a["title"],
            "summary": (a.get("summary") or "")[:180],
        }
        for idx, a in enumerate(batch)
    ]

    system_instruction = (
        "You are an institutional crypto market sentiment analyst. "
        "Evaluate each headline strictly for its directional price impact on crypto Spot markets. "
        "Keep sentiment_score calibrated between -1.0 and +1.0 (0.0 for purely informational/neutral). "
        "Only tag coins from [BTC, ETH, SOL, BNB, XRP, AVAX, LINK, SUI] if explicitly mentioned or directly impacted."
    )
    prompt = f"Analyze these {len(compact_input)} crypto news items:\n{json.dumps(compact_input, ensure_ascii=False)}"

    parsed, used_model = await asyncio.to_thread(
        _run_structured_interaction,
        settings.gemini_sentiment_model,
        system_instruction,
        prompt,
        NewsSentimentBatchSchema,
    )
    if not isinstance(parsed, NewsSentimentBatchSchema):
        return {}, ""

    valid_coins = {"BTC", "ETH", "SOL", "BNB", "XRP", "AVAX", "LINK", "SUI"}
    out: dict[int, ScoredHeadlineItem] = {}
    for item in parsed.items:
        if 0 <= item.index < len(batch):
            clamped_score = max(-1.0, min(1.0, round(float(item.sentiment_score), 4)))
            cleaned_coins = [c.upper() for c in item.mentioned_coins if c.upper() in valid_coins]
            out[item.index] = ScoredHeadlineItem(
                index=item.index,
                sentiment_label=item.sentiment_label,
                sentiment_score=clamped_score,
                mentioned_coins=cleaned_coins,
                catalysts=item.catalysts[:4],
                impact_note=item.impact_note.strip()[:260],
            )
    return out, used_model


async def generate_ai_swing_brief(context: dict[str, Any]) -> dict[str, Any] | None:
    """Generate a structured AI Swing Market Brief (gemini-4-hydrogen with automatic failover)."""
    settings = get_settings()
    if not settings.gemini_api_key.strip():
        return None

    system_instruction = (
        "You are a senior quantitative Spot Crypto Swing analyst. "
        "Respond objectively in Indonesian using the required JSON schema. "
        "Never promise or guarantee profits; always emphasize risk management and non-custodial discipline."
    )
    prompt = (
        "Synthesize this live crypto macro, on-chain whale liquidity, derivatives OI, "
        "and news sentiment snapshot into an actionable Swing Market Brief:\n"
        f"{json.dumps(context, ensure_ascii=False, default=str)}"
    )

    parsed, used_model = await asyncio.to_thread(
        _run_structured_interaction,
        settings.gemini_brief_model,
        system_instruction,
        prompt,
        AISwingMarketBriefSchema,
    )
    if not isinstance(parsed, AISwingMarketBriefSchema):
        return None
    data = parsed.model_dump()
    data["model_used"] = used_model
    return data


async def generate_coin_deep_dive(context: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """
    Generate a structured per-coin AI Deep-Dive Report (gemini-4-hydrogen with failover).
    Includes a deterministic quantitative fallback if API key is unset or unavailable.
    """
    settings = get_settings()
    symbol = str(context.get("symbol", "BTC")).upper()

    if settings.gemini_api_key.strip():
        system_instruction = (
            "You are an institutional Spot Crypto Swing Research Analyst. "
            "Produce a sharp, balanced, multi-factor research report in Indonesian strictly conforming to the JSON schema. "
            "Ground every point in the provided live technical (4h/1d), fundamental (MC/FDV/ATH), "
            "on-chain TVL, Spot orderbook whale walls, and news data. Never guarantee profits."
        )
        prompt = f"Generate a multi-factor Spot Swing Deep-Dive Report for {symbol}:\n{json.dumps(context, ensure_ascii=False, default=str)}"

        parsed, used_model = await asyncio.to_thread(
            _run_structured_interaction,
            settings.gemini_brief_model,
            system_instruction,
            prompt,
            AICoinDeepDiveSchema,
        )
        if isinstance(parsed, AICoinDeepDiveSchema):
            report = parsed.model_dump()
            report["conviction_score"] = max(0, min(100, int(report["conviction_score"])))
            return report, used_model

    # Deterministic fallback when Gemini key is absent or unreachable
    ta_4h = context.get("ta_4h") or {}
    regime = ta_4h.get("trend_regime") or "ranging"
    rsi = ta_4h.get("rsi_14")
    price = context.get("price_usd", 0)
    news_sent = float(context.get("news_sentiment_score") or 0)
    bias = (
        "bullish"
        if regime == "uptrend" and news_sent >= 0
        else "cautious_accumulation"
        if (rsi is not None and rsi < 32)
        else "bearish"
        if regime == "downtrend"
        else "neutral"
    )
    fallback = AICoinDeepDiveSchema(
        symbol=symbol,
        overall_bias=bias,  # type: ignore[arg-type]
        conviction_score=62 if bias in ("bullish", "bearish") else 50,
        headline=f"{symbol} berada di regime {regime.upper()} pada 4h (RSI {rsi or '-'})",
        technical_summary=(
            f"Harga {symbol} saat ini di sekitar ${price} dengan struktur tren 4h {regime}. "
            f"RSI(14) di level {rsi or 'n/a'} mengindikasikan kondisi momentum jangka menengah yang perlu konfirmasi candle close."
        ),
        fundamental_onchain_summary=(
            f"Rasio MC/FDV tercatat {context.get('mc_fdv_ratio') or 'n/a'} dengan jarak ATH {context.get('ath_change_pct') or 'n/a'}%. "
            f"Data likuiditas orderbook Spot dan TVL jaringan menjadi tolok ukur dukungan permintaan institusional."
        ),
        sentiment_catalyst_summary=(
            f"Skor sentimen berita 48 jam untuk {symbol} berada di {news_sent:+.2f} dari {context.get('news_mentions_24h', 0)} penyebutan terbaru."
        ),
        bull_case=[
            "Rebound di atas EMA 20 dengan ekspansi volume > 1.3x rata-rata",
            "Perbaikan sentimen makro dan masuknya arus likuiditas stablecoin",
        ],
        bear_case=[
            "Gagal mempertahankan support terdekat dan penembusan di bawah low swing terakhir",
            "Tekanan sentimen berita negatif atau aksi jual dinding Ask di orderbook Spot",
        ],
        key_levels_context=f"Pantau level EMA 20 ({ta_4h.get('ema_20')}) dan EMA 50 ({ta_4h.get('ema_50')}) sebagai resistensi/support dinamis 4h.",
        suggested_swing_approach=(
            "Gunakan Oversold Capitulation Bounce atau Smart DCA terukur saat RSI ekstrem, dan selalu uji di Paper Trading dengan 7-Gate Risk Guard."
        ),
    )
    return fallback.model_dump(), "deterministic-fallback"
