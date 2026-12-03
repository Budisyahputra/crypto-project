from __future__ import annotations

import asyncio
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.models import (
    AICoinReport,
    CoinFundamental,
    MarketSentimentSnapshot,
    NewsArticle,
    OnchainWhaleSnapshot,
    ScreenerSnapshot,
)
from app.modules.intelligence.collectors import (
    TRACKED_COINGECKO_MAP,
    fetch_all_rss_news,
    fetch_coingecko_fundamentals,
    fetch_coingecko_global,
    fetch_defillama_chains,
    fetch_fear_and_greed,
)
from app.modules.intelligence.gemini_ai import (
    generate_ai_swing_brief,
    generate_coin_deep_dive,
    score_news_batch_with_gemini,
)
from app.modules.intelligence.onchain_collectors import (
    fetch_btc_mempool_fees,
    fetch_derivatives_oi,
    fetch_dex_activity,
    fetch_spot_orderbook_whales,
    fetch_stablecoin_flows,
)
from app.modules.intelligence.sentiment import build_executive_market_brief

logger = logging.getLogger(__name__)


def _dec(val: float | int | None, places: int = 4) -> Decimal | None:
    if val is None:
        return None
    return Decimal(str(round(float(val), places)))


async def refresh_market_intelligence(db: AsyncSession) -> dict[str, Any]:
    """
    Concurrently collect News RSS, Fear & Greed, Global Macro, DeFi TVL, Coin Fundamentals,
    Stablecoin 7d Flows, DEX Volume, Derivatives OI, Mempool Fees & Orderbook Whales;
    upgrade News Sentiment & Swing Brief via official google-genai SDK Structured Output.
    """
    settings = get_settings()

    # Load previous snapshots so transient CoinGecko 429s never overwrite valid metrics with NULL
    prev_sent = (
        await db.execute(
            select(MarketSentimentSnapshot)
            .order_by(desc(MarketSentimentSnapshot.captured_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    prev_whale = (
        await db.execute(
            select(OnchainWhaleSnapshot)
            .order_by(desc(OnchainWhaleSnapshot.captured_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    # Run non-CoinGecko feeds concurrently, stagger CoinGecko gently to avoid 429 burst limit
    async def _fetch_coingecko_staggered() -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
        g = await fetch_coingecko_global()
        await asyncio.sleep(1.2)
        f = await fetch_coingecko_fundamentals()
        await asyncio.sleep(1.2)
        d = await fetch_derivatives_oi()
        return g, f, d

    (
        news_items,
        fng,
        llama,
        stables,
        dex_act,
        mempool,
        ob_whales,
        (cg_global, cg_funds, deriv_oi),
    ) = await asyncio.gather(
        fetch_all_rss_news(),
        fetch_fear_and_greed(14),
        fetch_defillama_chains(),
        fetch_stablecoin_flows(),
        fetch_dex_activity(),
        fetch_btc_mempool_fees(),
        fetch_spot_orderbook_whales(settings.symbol_list, settings.binance_public_api_url),
        _fetch_coingecko_staggered(),
    )

    # 1. Upgrade News Sentiment via Gemini Structured Output (with automatic model failover)
    gemini_scores, sentiment_model_used = await score_news_batch_with_gemini(news_items, max_batch=24)
    ai_scored_count = 0

    news_upserted = 0
    if news_items:
        rows = []
        for idx, a in enumerate(news_items):
            g_item = gemini_scores.get(idx)
            if g_item is not None:
                ai_scored_count += 1
                rows.append(
                    {
                        "url_hash": a["url_hash"],
                        "source": a["source"],
                        "title": a["title"],
                        "summary": a["summary"],
                        "url": a["url"],
                        "published_at": a["published_at"],
                        "sentiment_label": g_item.sentiment_label,
                        "sentiment_score": _dec(g_item.sentiment_score, 4) or Decimal("0"),
                        "mentioned_coins": g_item.mentioned_coins or a["mentioned_coins"],
                        "catalysts": g_item.catalysts or a["catalysts"],
                        "ai_impact_note": g_item.impact_note,
                        "scored_by": sentiment_model_used or settings.gemini_sentiment_model,
                    }
                )
            else:
                rows.append(
                    {
                        "url_hash": a["url_hash"],
                        "source": a["source"],
                        "title": a["title"],
                        "summary": a["summary"],
                        "url": a["url"],
                        "published_at": a["published_at"],
                        "sentiment_label": a["sentiment_label"],
                        "sentiment_score": _dec(a["sentiment_score"], 4) or Decimal("0"),
                        "mentioned_coins": a["mentioned_coins"],
                        "catalysts": a["catalysts"],
                        "ai_impact_note": None,
                        "scored_by": "lexicon",
                    }
                )

        stmt = pg_insert(NewsArticle).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["url_hash"],
            set_={
                "sentiment_label": stmt.excluded.sentiment_label,
                "sentiment_score": stmt.excluded.sentiment_score,
                "mentioned_coins": stmt.excluded.mentioned_coins,
                "catalysts": stmt.excluded.catalysts,
                "ai_impact_note": stmt.excluded.ai_impact_note,
                "scored_by": stmt.excluded.scored_by,
            },
        )
        await db.execute(stmt)
        news_upserted = len(rows)

    # 2. Aggregate 48h News Sentiment
    cutoff = datetime.now(timezone.utc) - timedelta(hours=48)
    recent_news = (
        await db.execute(
            select(NewsArticle)
            .where(NewsArticle.published_at >= cutoff)
            .order_by(desc(NewsArticle.published_at))
            .limit(80)
        )
    ).scalars().all()

    avg_news_score = (
        sum(float(n.sentiment_score) for n in recent_news) / len(recent_news)
        if recent_news
        else 0.0
    )
    news_label = (
        "bullish" if avg_news_score >= 0.12 else "bearish" if avg_news_score <= -0.12 else "neutral"
    )

    coin_scores: dict[str, list[float]] = {}
    catalyst_counter: Counter[str] = Counter()
    for n in recent_news:
        for coin in n.mentioned_coins or []:
            coin_scores.setdefault(coin, []).append(float(n.sentiment_score))
        for cat in n.catalysts or []:
            catalyst_counter[cat] += 1

    top_catalysts = [c for c, _ in catalyst_counter.most_common(5)]
    top_headlines = [n.title for n in recent_news[:10]]

    # 3. Upsert Coin Fundamentals merged with DeFiLlama Chain TVL & News Sentiment
    chain_tvl_map: dict[str, float] = llama.get("by_name", {}) if llama else {}
    funds_upserted = 0
    for item in cg_funds:
        sym = item["symbol"]
        _, llama_chain_name = TRACKED_COINGECKO_MAP.get(sym, ("", None))
        chain_tvl = chain_tvl_map.get(llama_chain_name) if llama_chain_name else None
        mentions = coin_scores.get(sym, [])
        coin_sent = (sum(mentions) / len(mentions)) if mentions else 0.0

        row = {
            "symbol": sym,
            "coingecko_id": item["coingecko_id"],
            "name": item["name"],
            "price_usd": _dec(item["price_usd"], 8) or Decimal("0"),
            "market_cap_usd": _dec(item["market_cap_usd"], 2),
            "fdv_usd": _dec(item["fdv_usd"], 2),
            "mc_fdv_ratio": _dec(item["mc_fdv_ratio"], 4),
            "volume_24h_usd": _dec(item["volume_24h_usd"], 2),
            "circulating_supply": _dec(item["circulating_supply"], 4),
            "max_supply": _dec(item["max_supply"], 4),
            "price_change_24h_pct": _dec(item["price_change_24h_pct"], 4),
            "price_change_7d_pct": _dec(item["price_change_7d_pct"], 4),
            "ath_usd": _dec(item["ath_usd"], 8),
            "ath_change_pct": _dec(item["ath_change_pct"], 4),
            "chain_tvl_usd": _dec(chain_tvl, 2),
            "news_sentiment_score": _dec(coin_sent, 4) or Decimal("0"),
            "news_mentions_24h": len(mentions),
            "updated_at": datetime.now(timezone.utc),
        }
        stmt = pg_insert(CoinFundamental).values(row)
        stmt = stmt.on_conflict_do_update(
            index_elements=["symbol"],
            set_={k: getattr(stmt.excluded, k) for k in row if k != "symbol"},
        )
        await db.execute(stmt)
        funds_upserted += 1

    # 4. Store On-Chain Whale, Stablecoin Flow, Derivatives OI & Orderbook Snapshot (preserving prior values on 429)
    now = datetime.now(timezone.utc)
    deriv_oi_val = deriv_oi.get("deriv_open_interest_btc")
    deriv_vol_val = deriv_oi.get("deriv_volume_24h_btc")
    deriv_venues = deriv_oi.get("top_deriv_venues") or (prev_whale.top_deriv_venues_json if prev_whale else [])
    whale_snap = OnchainWhaleSnapshot(
        captured_at=now,
        total_stablecoin_mcap_usd=_dec(stables.get("total_stablecoin_mcap_usd"), 2)
        or (prev_whale.total_stablecoin_mcap_usd if prev_whale else None),
        stablecoin_7d_change_usd=_dec(stables.get("stablecoin_7d_change_usd"), 2)
        or (prev_whale.stablecoin_7d_change_usd if prev_whale else None),
        stablecoin_7d_change_pct=_dec(stables.get("stablecoin_7d_change_pct"), 4)
        or (prev_whale.stablecoin_7d_change_pct if prev_whale else None),
        dex_volume_24h_usd=_dec(dex_act.get("dex_volume_24h_usd"), 2)
        or (prev_whale.dex_volume_24h_usd if prev_whale else None),
        dex_volume_change_7d_pct=_dec(dex_act.get("dex_volume_change_7d_pct"), 4)
        or (prev_whale.dex_volume_change_7d_pct if prev_whale else None),
        deriv_open_interest_btc=_dec(deriv_oi_val, 4)
        or (prev_whale.deriv_open_interest_btc if prev_whale else None),
        deriv_volume_24h_btc=_dec(deriv_vol_val, 4)
        or (prev_whale.deriv_volume_24h_btc if prev_whale else None),
        btc_mempool_fastest_sat=mempool.get("btc_mempool_fastest_sat")
        or (prev_whale.btc_mempool_fastest_sat if prev_whale else None),
        btc_mempool_hour_sat=mempool.get("btc_mempool_hour_sat")
        or (prev_whale.btc_mempool_hour_sat if prev_whale else None),
        top_stablecoins_json=stables.get("top_stablecoins")
        or (prev_whale.top_stablecoins_json if prev_whale else []),
        top_deriv_venues_json=deriv_venues,
        orderbook_whales_json=ob_whales or (prev_whale.orderbook_whales_json if prev_whale else []),
    )
    db.add(whale_snap)

    # Resolve macro values with previous snapshot fallback
    mcap_val = cg_global.get("total_market_cap_usd") or (
        float(prev_sent.total_market_cap_usd) if (prev_sent and prev_sent.total_market_cap_usd) else None
    )
    vol24_val = cg_global.get("total_volume_24h_usd") or (
        float(prev_sent.total_volume_24h_usd) if (prev_sent and prev_sent.total_volume_24h_usd) else None
    )
    btc_dom_val = cg_global.get("btc_dominance_pct") or (
        float(prev_sent.btc_dominance_pct) if (prev_sent and prev_sent.btc_dominance_pct) else None
    )
    eth_dom_val = cg_global.get("eth_dominance_pct") or (
        float(prev_sent.eth_dominance_pct) if (prev_sent and prev_sent.eth_dominance_pct) else None
    )
    mcap_chg_val = (
        cg_global.get("market_cap_change_24h")
        if cg_global.get("market_cap_change_24h") is not None
        else (float(prev_sent.market_cap_change_24h) if (prev_sent and prev_sent.market_cap_change_24h is not None) else None)
    )

    # 5. Generate Structured AI Swing Market Brief (gemini-4-hydrogen with failover)
    brief_ctx = {
        "fear_greed_value": fng.get("value"),
        "fear_greed_label": fng.get("label"),
        "total_market_cap_usd": mcap_val,
        "market_cap_change_24h_pct": mcap_chg_val,
        "btc_dominance_pct": btc_dom_val,
        "total_defi_tvl_usd": llama.get("total_defi_tvl_usd"),
        "stablecoin_7d_net_flow_usd": stables.get("stablecoin_7d_change_usd"),
        "dex_volume_24h_usd": dex_act.get("dex_volume_24h_usd"),
        "derivatives_open_interest_btc": float(whale_snap.deriv_open_interest_btc)
        if whale_snap.deriv_open_interest_btc
        else None,
        "news_sentiment_score": round(avg_news_score, 4),
        "news_sentiment_label": news_label,
        "top_catalysts": top_catalysts,
        "top_headlines": top_headlines[:8],
    }
    structured_brief = await generate_ai_swing_brief(brief_ctx)
    if structured_brief:
        brief_text = structured_brief["executive_summary"]
    else:
        brief_text = await build_executive_market_brief(
            fear_greed_value=fng.get("value"),
            fear_greed_label=fng.get("label"),
            market_cap_usd=mcap_val,
            btc_dom=btc_dom_val,
            market_cap_chg_24h=mcap_chg_val,
            defi_tvl_usd=llama.get("total_defi_tvl_usd"),
            news_score=avg_news_score,
            news_label=news_label,
            top_headlines=top_headlines,
            top_catalysts=top_catalysts,
        )
        structured_brief = {}

    snap = MarketSentimentSnapshot(
        captured_at=now,
        fear_greed_value=fng.get("value") or (prev_sent.fear_greed_value if prev_sent else None),
        fear_greed_label=fng.get("label") or (prev_sent.fear_greed_label if prev_sent else None),
        total_market_cap_usd=_dec(mcap_val, 2),
        total_volume_24h_usd=_dec(vol24_val, 2),
        btc_dominance_pct=_dec(btc_dom_val, 4),
        eth_dominance_pct=_dec(eth_dom_val, 4),
        market_cap_change_24h=_dec(mcap_chg_val, 4),
        total_defi_tvl_usd=_dec(llama.get("total_defi_tvl_usd"), 2)
        or (prev_sent.total_defi_tvl_usd if prev_sent else None),
        news_sentiment_score=_dec(avg_news_score, 4) or Decimal("0"),
        news_sentiment_label=news_label,
        top_chains_json=llama.get("top_chains") or (prev_sent.top_chains_json if prev_sent else []),
        fng_history_json=fng.get("history") or (prev_sent.fng_history_json if prev_sent else []),
        ai_market_brief=brief_text,
        ai_brief_json=structured_brief,
    )
    db.add(snap)
    await db.commit()

    logger.info(
        "Intelligence refreshed: %d news (%d Gemini-scored), %d fundamentals, %d orderbook whales, F&G=%s",
        news_upserted,
        ai_scored_count,
        funds_upserted,
        len(ob_whales),
        fng.get("value"),
    )
    return {
        "captured_at": now.isoformat(),
        "news_upserted": news_upserted,
        "gemini_scored_news": ai_scored_count,
        "ai_brief_model": structured_brief.get("model_used", "deterministic"),
        "fundamentals_upserted": funds_upserted,
        "orderbook_whales_scanned": len(ob_whales),
        "fear_greed_value": fng.get("value"),
        "news_sentiment_label": news_label,
    }


async def get_or_generate_coin_deep_dive(
    db: AsyncSession,
    symbol: str,
    exchange_id: str = "binance",
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Build or return cached Gemini 4 Hydrogen Structured Deep-Dive Report for a Spot coin."""
    base = symbol.upper().split("/")[0]
    pair = f"{base}/USDT"

    if not force_refresh:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=60)
        cached = (
            await db.execute(
                select(AICoinReport)
                .where(
                    AICoinReport.symbol == base,
                    AICoinReport.created_at >= cutoff,
                )
                .order_by(desc(AICoinReport.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if cached is not None:
            return {
                "id": str(cached.id),
                "symbol": cached.symbol,
                "model_used": cached.model_used,
                "overall_bias": cached.overall_bias,
                "conviction_score": cached.conviction_score,
                "report": cached.report_json,
                "created_at": cached.created_at.isoformat(),
                "cached": True,
            }

    # Gather multi-factor live data for this coin
    fund = (
        await db.execute(select(CoinFundamental).where(CoinFundamental.symbol == base))
    ).scalar_one_or_none()

    ta_4h = (
        await db.execute(
            select(ScreenerSnapshot)
            .where(
                ScreenerSnapshot.symbol == pair,
                ScreenerSnapshot.timeframe == "4h",
            )
            .order_by(desc(ScreenerSnapshot.computed_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    ta_1d = (
        await db.execute(
            select(ScreenerSnapshot)
            .where(
                ScreenerSnapshot.symbol == pair,
                ScreenerSnapshot.timeframe == "1d",
            )
            .order_by(desc(ScreenerSnapshot.computed_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    coin_news = (
        await db.execute(
            select(NewsArticle)
            .where(NewsArticle.mentioned_coins.any(base))
            .order_by(desc(NewsArticle.published_at))
            .limit(8)
        )
    ).scalars().all()

    whale_snap = (
        await db.execute(
            select(OnchainWhaleSnapshot)
            .order_by(desc(OnchainWhaleSnapshot.captured_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    ob_coin = None
    if whale_snap and whale_snap.orderbook_whales_json:
        for item in whale_snap.orderbook_whales_json:
            if item.get("symbol") == pair:
                ob_coin = item
                break

    ctx: dict[str, Any] = {
        "symbol": base,
        "pair": pair,
        "price_usd": float(ta_4h.close_price) if ta_4h else (float(fund.price_usd) if fund else 0),
        "market_cap_usd": float(fund.market_cap_usd) if (fund and fund.market_cap_usd) else None,
        "fdv_usd": float(fund.fdv_usd) if (fund and fund.fdv_usd) else None,
        "mc_fdv_ratio": float(fund.mc_fdv_ratio) if (fund and fund.mc_fdv_ratio) else None,
        "ath_change_pct": float(fund.ath_change_pct) if (fund and fund.ath_change_pct) else None,
        "price_change_24h_pct": float(fund.price_change_24h_pct) if (fund and fund.price_change_24h_pct) else None,
        "price_change_7d_pct": float(fund.price_change_7d_pct) if (fund and fund.price_change_7d_pct) else None,
        "chain_tvl_usd": float(fund.chain_tvl_usd) if (fund and fund.chain_tvl_usd) else None,
        "news_sentiment_score": float(fund.news_sentiment_score) if fund else 0.0,
        "news_mentions_24h": fund.news_mentions_24h if fund else len(coin_news),
        "ta_4h": {
            "trend_regime": ta_4h.trend_regime,
            "rsi_14": float(ta_4h.rsi_14) if ta_4h.rsi_14 else None,
            "ema_20": float(ta_4h.ema_20) if ta_4h.ema_20 else None,
            "ema_50": float(ta_4h.ema_50) if ta_4h.ema_50 else None,
            "ema_200": float(ta_4h.ema_200) if ta_4h.ema_200 else None,
            "adx_14": float(ta_4h.adx_14) if ta_4h.adx_14 else None,
            "atr_pct": float(ta_4h.atr_pct) if ta_4h.atr_pct else None,
            "swing_score": float(ta_4h.swing_score) if ta_4h.swing_score else None,
        }
        if ta_4h
        else None,
        "ta_1d": {
            "trend_regime": ta_1d.trend_regime,
            "rsi_14": float(ta_1d.rsi_14) if ta_1d.rsi_14 else None,
            "ema_50": float(ta_1d.ema_50) if ta_1d.ema_50 else None,
            "ema_200": float(ta_1d.ema_200) if ta_1d.ema_200 else None,
        }
        if ta_1d
        else None,
        "spot_orderbook_whale": ob_coin,
        "recent_news": [
            {
                "source": n.source,
                "title": n.title,
                "sentiment": n.sentiment_label,
                "score": float(n.sentiment_score),
                "catalysts": n.catalysts,
            }
            for n in coin_news
        ],
    }

    report_dict, model_used = await generate_coin_deep_dive(ctx)
    record = AICoinReport(
        symbol=base,
        exchange_id=exchange_id.lower(),
        model_used=model_used,
        overall_bias=report_dict["overall_bias"],
        conviction_score=int(report_dict["conviction_score"]),
        report_json=report_dict,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    return {
        "id": str(record.id),
        "symbol": record.symbol,
        "model_used": record.model_used,
        "overall_bias": record.overall_bias,
        "conviction_score": record.conviction_score,
        "report": record.report_json,
        "created_at": record.created_at.isoformat(),
        "cached": False,
    }
