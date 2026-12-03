from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

# Domain-tuned crypto sentiment lexicon (phrase -> polarity weight)
BULLISH_PHRASES: dict[str, float] = {
    "etf approved": 2.0,
    "spot etf": 1.2,
    "all-time high": 1.8,
    "record high": 1.6,
    "institutional adoption": 1.6,
    "rate cut": 1.4,
    "mainnet launch": 1.3,
    "net inflow": 1.5,
    "inflows": 1.3,
    "inflow": 1.2,
    "surge": 1.4,
    "surges": 1.4,
    "soar": 1.4,
    "soars": 1.4,
    "rally": 1.3,
    "rallies": 1.3,
    "breakout": 1.3,
    "bullish": 1.4,
    "accumulation": 1.2,
    "accumulate": 1.1,
    "approval": 1.3,
    "approved": 1.3,
    "partnership": 1.0,
    "upgrade": 0.9,
    "rebound": 1.0,
    "rebounds": 1.0,
    "recovery": 0.9,
    "outperform": 1.0,
    "growth": 0.8,
    "gains": 0.9,
    "rises": 0.8,
    "adoption": 1.0,
    "buyback": 1.1,
    "treasury": 0.8,
    "milestone": 0.8,
    "optimism": 0.9,
}

BEARISH_PHRASES: dict[str, float] = {
    "rug pull": -2.2,
    "hacked": -2.0,
    "exploit": -1.9,
    "exploited": -1.9,
    "drained": -1.8,
    "bankruptcy": -2.0,
    "insolvent": -2.0,
    "lawsuit": -1.5,
    "sued": -1.5,
    "crackdown": -1.6,
    "indicted": -1.7,
    "fraud": -1.7,
    "liquidation": -1.4,
    "liquidations": -1.4,
    "outflows": -1.4,
    "outflow": -1.3,
    "sell-off": -1.5,
    "selloff": -1.5,
    "crash": -1.6,
    "crashes": -1.6,
    "plunge": -1.5,
    "plunges": -1.5,
    "collapse": -1.7,
    "capitulation": -1.5,
    "bearish": -1.4,
    "delist": -1.4,
    "delisting": -1.4,
    "hack": -1.7,
    "ban": -1.4,
    "drops": -0.9,
    "falls": -0.9,
    "slump": -1.1,
    "decline": -0.9,
    "warning": -0.8,
    "probe": -1.1,
    "investigation": -1.1,
    "rejected": -1.2,
    "delay": -0.7,
    "fear": -0.9,
    "losses": -1.0,
    "pressure": -0.7,
    "hawkish": -1.0,
    "token unlock": -0.8,
}

NEGATIONS = ("not ", "no ", "denies ", "dismisses ", "avoids ", "fails to ", "without ")

COIN_PATTERNS: dict[str, str] = {
    "BTC": r"\b(btc|bitcoin)\b",
    "ETH": r"\b(eth|ethereum|ether)\b",
    "SOL": r"\b(sol|solana)\b",
    "BNB": r"\b(bnb|binance coin|bnb chain)\b",
    "XRP": r"\b(xrp|ripple)\b",
    "AVAX": r"\b(avax|avalanche)\b",
    "LINK": r"\b(link|chainlink)\b",
    "SUI": r"\b(sui)\b",
}

CATALYST_PATTERNS: dict[str, str] = {
    "ETF": r"\b(etf|etfs|blackrock|fidelity|grayscale)\b",
    "Regulation": r"\b(sec|cftc|doj|regulator|regulation|lawsuit|bill|congress|ojk|mica|senate)\b",
    "Macro/Fed": r"\b(fed|fomc|powell|cpi|inflation|interest rate|rate cut|treasury|tariff|recession)\b",
    "Security/Hack": r"\b(hack|hacked|exploit|vulnerability|drained|phishing|breach|scam|rug pull)\b",
    "DeFi/TVL": r"\b(defi|tvl|dex|lending|staking|restaking|stablecoin|yield|liquidity)\b",
    "Institutional": r"\b(institutional|bank|wall street|whale|treasury|microstrategy|strategy|fund)\b",
    "Upgrade/Unlock": r"\b(upgrade|hard fork|mainnet|testnet|token unlock|airdrop|burn|halving)\b",
    "Exchange/Listing": r"\b(binance|bybit|okx|coinbase|kraken|listing|delist|spot market)\b",
}


@dataclass(frozen=True)
class SentimentAnalysis:
    label: Literal["bullish", "neutral", "bearish"]
    score: float  # -1.0000 .. +1.0000
    mentioned_coins: list[str]
    catalysts: list[str]


def analyze_crypto_text(title: str, summary: str = "") -> SentimentAnalysis:
    """
    Deterministic crypto-domain sentiment, coin mention, and catalyst extractor.
    Title carries 2x weight vs body summary to prioritize headline signal.
    """
    title_l = title.lower()
    body_l = summary.lower()
    full_l = f"{title_l} {body_l}"

    raw_score = 0.0
    for phrase, weight in BULLISH_PHRASES.items():
        if phrase in title_l:
            flipped = any(f"{neg}{phrase}" in title_l for neg in NEGATIONS)
            raw_score += (-weight if flipped else weight) * 1.6
        elif phrase in body_l:
            raw_score += weight * 0.7

    for phrase, weight in BEARISH_PHRASES.items():
        if phrase in title_l:
            flipped = any(f"{neg}{phrase}" in title_l for neg in NEGATIONS)
            raw_score += (-weight if flipped else weight) * 1.6
        elif phrase in body_l:
            raw_score += weight * 0.7

    score = round(math.tanh(raw_score / 2.6), 4)
    if score >= 0.15:
        label: Literal["bullish", "neutral", "bearish"] = "bullish"
    elif score <= -0.15:
        label = "bearish"
    else:
        label = "neutral"

    coins = [
        sym for sym, pat in COIN_PATTERNS.items() if re.search(pat, full_l, re.IGNORECASE)
    ]
    catalysts = [
        cat for cat, pat in CATALYST_PATTERNS.items() if re.search(pat, full_l, re.IGNORECASE)
    ]

    return SentimentAnalysis(
        label=label,
        score=score,
        mentioned_coins=coins,
        catalysts=catalysts,
    )


async def build_executive_market_brief(
    fear_greed_value: int | None,
    fear_greed_label: str | None,
    market_cap_usd: float | None,
    btc_dom: float | None,
    market_cap_chg_24h: float | None,
    defi_tvl_usd: float | None,
    news_score: float,
    news_label: str,
    top_headlines: list[str],
    top_catalysts: list[str],
) -> str:
    """
    Deterministic zero-cost Market Intelligence Brief fallback.
    (Primary AI synthesis runs via official google-genai SDK in gemini_ai.py.)
    """
    # Deterministic Executive Synthesis (Zero-cost fallback)
    parts: list[str] = []
    if fear_greed_value is not None:
        stance = (
            "Extreme Fear sering menjadi zona akumulasi bertahap (Smart DCA), namun tetap tunggu konfirmasi struktur swing sebelum entry agresif."
            if fear_greed_value <= 25
            else "Extreme Greed mengindikasikan euforia tinggi — perketat Trailing Stop-Loss dan hindari FOMO breakout."
            if fear_greed_value >= 75
            else "Sentimen makro berada di zona transisi — prioritaskan pair dengan Trend Regime uptrend dan volume terkonfirmasi."
        )
        parts.append(
            f"Indeks Fear & Greed saat ini di {fear_greed_value}/100 ({fear_greed_label}). {stance}"
        )

    if market_cap_usd and btc_dom is not None:
        mcap_t = market_cap_usd / 1e12
        chg_str = f"{market_cap_chg_24h:+.2f}%" if market_cap_chg_24h is not None else "n/a"
        tvl_str = f" dengan total DeFi TVL ${(defi_tvl_usd / 1e9):.1f}B" if defi_tvl_usd else ""
        parts.append(
            f"Kapitalisasi pasar kripto global tercatat ${mcap_t:.2f}T ({chg_str} 24j), "
            f"BTC Dominance {btc_dom:.1f}%{tvl_str}."
        )

    cat_str = ", ".join(top_catalysts[:3]) if top_catalysts else "pergerakan teknikal umum"
    parts.append(
        f"Agregasi berita terkini (CoinDesk, Cointelegraph, Decrypt) menunjukkan bias {news_label.upper()} "
        f"(skor {news_score:+.2f}) dengan katalis dominan: {cat_str}."
    )
    return " ".join(parts)
