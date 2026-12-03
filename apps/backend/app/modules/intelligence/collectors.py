from __future__ import annotations

import asyncio
import hashlib
import html
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from app.modules.intelligence.sentiment import analyze_crypto_text

logger = logging.getLogger(__name__)

RSS_FEEDS: list[tuple[str, str]] = [
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("Decrypt", "https://decrypt.co/feed"),
]

# Tracked Spot coins mapped to CoinGecko ID and DeFiLlama Chain name (for L1 TVL)
TRACKED_COINGECKO_MAP: dict[str, tuple[str, str | None]] = {
    "BTC": ("bitcoin", "Bitcoin"),
    "ETH": ("ethereum", "Ethereum"),
    "SOL": ("solana", "Solana"),
    "BNB": ("binancecoin", "BSC"),
    "XRP": ("ripple", None),
    "AVAX": ("avalanche-2", "Avalanche"),
    "LINK": ("chainlink", None),
    "SUI": ("sui", "Sui"),
}

USER_AGENT = "SwingPulse/1.0"


def _strip_html(raw: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", raw or "")
    clean = html.unescape(clean)
    return re.sub(r"\s+", " ", clean).strip()[:360]


def _parse_rss_date(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    try:
        dt = parsedate_to_datetime(raw.strip())
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)


def parse_rss_xml(source_name: str, xml_text: str, max_items: int = 18) -> list[dict[str, Any]]:
    """Parse RSS 2.0 / Atom XML safely using stdlib ElementTree and score sentiment."""
    articles: list[dict[str, Any]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        logger.warning("RSS XML parse failed for %s: %s", source_name, exc)
        return articles

    items = root.findall(".//item")
    for item in items[:max_items]:
        title = _strip_html(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        desc = _strip_html(item.findtext("description") or "")
        pub_dt = _parse_rss_date(item.findtext("pubDate"))
        analysis = analyze_crypto_text(title, desc)
        url_hash = hashlib.sha256(link.encode("utf-8")).hexdigest()[:32]
        articles.append(
            {
                "url_hash": url_hash,
                "source": source_name,
                "title": title,
                "summary": desc,
                "url": link,
                "published_at": pub_dt,
                "sentiment_label": analysis.label,
                "sentiment_score": analysis.score,
                "mentioned_coins": analysis.mentioned_coins,
                "catalysts": analysis.catalysts,
            }
        )
    return articles


async def fetch_all_rss_news() -> list[dict[str, Any]]:
    async with httpx.AsyncClient(
        timeout=12.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
    ) as client:
        async def _one(name: str, url: str) -> list[dict[str, Any]]:
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                return parse_rss_xml(name, resp.text)
            except Exception as exc:
                logger.warning("RSS fetch failed for %s: %s", name, exc)
                return []

        results = await asyncio.gather(*[_one(n, u) for n, u in RSS_FEEDS])
        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        for batch in results:
            for item in batch:
                if item["url_hash"] not in seen:
                    seen.add(item["url_hash"])
                    merged.append(item)
        merged.sort(key=lambda x: x["published_at"], reverse=True)
        return merged


async def fetch_fear_and_greed(limit: int = 14) -> dict[str, Any]:
    url = f"https://api.alternative.me/fng/?limit={limit}&format=json"
    try:
        async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            rows = resp.json().get("data", [])
            if not rows:
                return {}
            history = [
                {
                    "timestamp": int(r["timestamp"]),
                    "value": int(r["value"]),
                    "label": str(r["value_classification"]),
                }
                for r in reversed(rows)
            ]
            latest = rows[0]
            return {
                "value": int(latest["value"]),
                "label": str(latest["value_classification"]),
                "history": history,
            }
    except Exception as exc:
        logger.warning("Fear & Greed fetch failed: %s", exc)
        return {}


async def fetch_coingecko_global() -> dict[str, Any]:
    url = "https://api.coingecko.com/api/v3/global"
    try:
        async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            d = resp.json().get("data", {})
            mcap = d.get("total_market_cap", {}) or {}
            vol = d.get("total_volume", {}) or {}
            dom = d.get("market_cap_percentage", {}) or {}
            return {
                "total_market_cap_usd": float(mcap.get("usd") or 0),
                "total_volume_24h_usd": float(vol.get("usd") or 0),
                "btc_dominance_pct": float(dom.get("btc") or 0),
                "eth_dominance_pct": float(dom.get("eth") or 0),
                "market_cap_change_24h": float(d.get("market_cap_change_percentage_24h_usd") or 0),
            }
    except Exception as exc:
        logger.warning("CoinGecko global fetch failed: %s", exc)
        return {}


async def fetch_defillama_chains() -> dict[str, Any]:
    url = "https://api.llama.fi/v2/chains"
    try:
        async with httpx.AsyncClient(timeout=12.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            chains = resp.json()
            if not isinstance(chains, list):
                return {}
            valid = [c for c in chains if isinstance(c, dict) and (c.get("tvl") or 0) > 0]
            total_tvl = sum(float(c["tvl"]) for c in valid)
            valid.sort(key=lambda c: float(c["tvl"]), reverse=True)
            top_chains = [
                {
                    "name": str(c.get("name")),
                    "token_symbol": c.get("tokenSymbol"),
                    "tvl_usd": round(float(c["tvl"]), 2),
                }
                for c in valid[:8]
            ]
            by_name = {str(c.get("name")): float(c["tvl"]) for c in valid}
            return {
                "total_defi_tvl_usd": round(total_tvl, 2),
                "top_chains": top_chains,
                "by_name": by_name,
            }
    except Exception as exc:
        logger.warning("DeFiLlama chains fetch failed: %s", exc)
        return {}


async def fetch_coingecko_fundamentals() -> list[dict[str, Any]]:
    ids = ",".join(cg_id for cg_id, _ in TRACKED_COINGECKO_MAP.values())
    url = (
        "https://api.coingecko.com/api/v3/coins/markets"
        f"?vs_currency=usd&ids={ids}&order=market_cap_desc&price_change_percentage=24h,7d"
    )
    id_to_sym = {cg_id: sym for sym, (cg_id, _) in TRACKED_COINGECKO_MAP.items()}
    try:
        async with httpx.AsyncClient(timeout=12.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            rows = resp.json()
            out: list[dict[str, Any]] = []
            for r in rows:
                cg_id = str(r.get("id", ""))
                sym = id_to_sym.get(cg_id)
                if not sym:
                    continue
                mcap = r.get("market_cap")
                fdv = r.get("fully_diluted_valuation")
                mc_fdv = (float(mcap) / float(fdv)) if (mcap and fdv and float(fdv) > 0) else None
                out.append(
                    {
                        "symbol": sym,
                        "coingecko_id": cg_id,
                        "name": str(r.get("name", sym)),
                        "price_usd": float(r.get("current_price") or 0),
                        "market_cap_usd": float(mcap) if mcap is not None else None,
                        "fdv_usd": float(fdv) if fdv is not None else None,
                        "mc_fdv_ratio": round(mc_fdv, 4) if mc_fdv is not None else None,
                        "volume_24h_usd": float(r.get("total_volume") or 0),
                        "circulating_supply": float(r.get("circulating_supply") or 0),
                        "max_supply": float(r["max_supply"]) if r.get("max_supply") else None,
                        "price_change_24h_pct": (
                            float(r["price_change_percentage_24h"])
                            if r.get("price_change_percentage_24h") is not None
                            else None
                        ),
                        "price_change_7d_pct": (
                            float(r["price_change_percentage_7d_in_currency"])
                            if r.get("price_change_percentage_7d_in_currency") is not None
                            else None
                        ),
                        "ath_usd": float(r["ath"]) if r.get("ath") is not None else None,
                        "ath_change_pct": (
                            float(r["ath_change_percentage"])
                            if r.get("ath_change_percentage") is not None
                            else None
                        ),
                    }
                )
            return out
    except Exception as exc:
        logger.warning("CoinGecko fundamentals fetch failed: %s", exc)
        return []
