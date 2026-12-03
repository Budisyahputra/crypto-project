from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "SwingPulse/1.0"


async def fetch_stablecoin_flows() -> dict[str, Any]:
    """Fetch total stablecoin supply & 7d mint/burn net liquidity flows from DeFiLlama."""
    url = "https://stablecoins.llama.fi/stablecoins?includePrices=true"
    try:
        async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            assets = resp.json().get("peggedAssets", [])
            total_now = 0.0
            total_7d_ago = 0.0
            parsed_top: list[dict[str, Any]] = []

            for a in assets:
                circ_now = float((a.get("circulating") or {}).get("peggedUSD") or 0)
                circ_7d = float((a.get("circulatingPrevWeek") or {}).get("peggedUSD") or 0)
                if circ_now <= 0:
                    continue
                total_now += circ_now
                total_7d_ago += circ_7d if circ_7d > 0 else circ_now
                if len(parsed_top) < 6:
                    delta = circ_now - (circ_7d if circ_7d > 0 else circ_now)
                    pct = (delta / circ_7d * 100.0) if circ_7d > 0 else 0.0
                    parsed_top.append(
                        {
                            "symbol": str(a.get("symbol", "")),
                            "name": str(a.get("name", "")),
                            "supply_usd": round(circ_now, 2),
                            "change_7d_usd": round(delta, 2),
                            "change_7d_pct": round(pct, 3),
                        }
                    )

            net_7d = total_now - total_7d_ago
            net_7d_pct = (net_7d / total_7d_ago * 100.0) if total_7d_ago > 0 else 0.0
            return {
                "total_stablecoin_mcap_usd": round(total_now, 2),
                "stablecoin_7d_change_usd": round(net_7d, 2),
                "stablecoin_7d_change_pct": round(net_7d_pct, 4),
                "top_stablecoins": parsed_top,
            }
    except Exception as exc:
        logger.warning("Stablecoin flow fetch failed: %s", exc)
        return {}


async def fetch_dex_activity() -> dict[str, Any]:
    """Fetch global On-Chain DEX 24h volume and 7d change from DeFiLlama."""
    url = "https://api.llama.fi/overview/dexs?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true"
    try:
        async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            d = resp.json()
            return {
                "dex_volume_24h_usd": round(float(d.get("total24h") or 0), 2),
                "dex_volume_change_7d_pct": round(float(d.get("change_7dover7d") or d.get("change_7d") or 0), 3),
            }
    except Exception as exc:
        logger.warning("DEX volume fetch failed: %s", exc)
        return {}


async def fetch_derivatives_oi() -> dict[str, Any]:
    """Fetch global Derivatives Open Interest (BTC) & 24h Perp Volume from CoinGecko."""
    url = "https://api.coingecko.com/api/v3/derivatives/exchanges?per_page=8"
    try:
        async with httpx.AsyncClient(timeout=12.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list):
                return {}
            total_oi_btc = 0.0
            total_vol_btc = 0.0
            venues: list[dict[str, Any]] = []
            for r in rows:
                oi = float(r.get("open_interest_btc") or 0)
                vol = float(r.get("trade_volume_24h_btc") or 0)
                total_oi_btc += oi
                total_vol_btc += vol
                venues.append(
                    {
                        "name": str(r.get("name", "")),
                        "open_interest_btc": round(oi, 2),
                        "volume_24h_btc": round(vol, 2),
                        "perpetual_pairs": int(r.get("number_of_perpetual_pairs") or 0),
                    }
                )
            return {
                "deriv_open_interest_btc": round(total_oi_btc, 2),
                "deriv_volume_24h_btc": round(total_vol_btc, 2),
                "top_deriv_venues": venues[:6],
            }
    except Exception as exc:
        logger.warning("Derivatives OI fetch failed: %s", exc)
        return {}


async def fetch_btc_mempool_fees() -> dict[str, Any]:
    """Fetch real-time Bitcoin on-chain fee pressure (sat/vB) from Mempool.space."""
    url = "https://mempool.space/api/v1/fees/recommended"
    try:
        async with httpx.AsyncClient(timeout=8.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            d = resp.json()
            return {
                "btc_mempool_fastest_sat": int(d.get("fastestFee") or 0),
                "btc_mempool_hour_sat": int(d.get("hourFee") or 0),
            }
    except Exception as exc:
        logger.warning("Mempool fees fetch failed: %s", exc)
        return {}


async def fetch_spot_orderbook_whales(
    symbols: list[str],
    base_url: str = "https://data-api.binance.vision",
) -> list[dict[str, Any]]:
    """
    Scan top-50 Binance Spot Orderbook depth across tracked pairs to detect
    Whale Bid Walls, Whale Ask Walls, and Orderbook Imbalance (-100% to +100%).
    """
    clean_base = base_url.rstrip("/")

    async with httpx.AsyncClient(timeout=10.0, headers={"User-Agent": USER_AGENT}) as client:
        out: list[dict[str, Any]] = []
        for sym in symbols:
            pair_code = sym.replace("/", "").upper()
            try:
                resp = await client.get(
                    f"{clean_base}/api/v3/depth",
                    params={"symbol": pair_code, "limit": 50},
                )
                resp.raise_for_status()
                book = resp.json()
                bids = [(float(p), float(q)) for p, q in book.get("bids", [])]
                asks = [(float(p), float(q)) for p, q in book.get("asks", [])]
                if not bids or not asks:
                    continue

                bid_usd = sum(p * q for p, q in bids)
                ask_usd = sum(p * q for p, q in asks)
                total = bid_usd + ask_usd
                imbalance_pct = ((bid_usd - ask_usd) / total * 100.0) if total > 0 else 0.0

                max_bid = max(bids, key=lambda x: x[0] * x[1])
                max_ask = max(asks, key=lambda x: x[0] * x[1])

                pressure = (
                    "bid_wall_support"
                    if imbalance_pct >= 12.0
                    else "ask_wall_resistance"
                    if imbalance_pct <= -12.0
                    else "balanced"
                )
                out.append(
                    {
                        "symbol": sym.upper(),
                        "bid_depth_usd": round(bid_usd, 2),
                        "ask_depth_usd": round(ask_usd, 2),
                        "imbalance_pct": round(imbalance_pct, 2),
                        "pressure": pressure,
                        "largest_bid_wall": {
                            "price": max_bid[0],
                            "notional_usd": round(max_bid[0] * max_bid[1], 2),
                        },
                        "largest_ask_wall": {
                            "price": max_ask[0],
                            "notional_usd": round(max_ask[0] * max_ask[1], 2),
                        },
                    }
                )
            except Exception as exc:
                logger.debug("Orderbook whale scan failed for %s: %s", sym, exc)
            await asyncio.sleep(0.15)
        return out
