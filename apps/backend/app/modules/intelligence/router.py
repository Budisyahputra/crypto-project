from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import (
    CoinFundamental,
    MarketSentimentSnapshot,
    NewsArticle,
    OnchainWhaleSnapshot,
    ScreenerSnapshot,
    User,
)
from app.modules.auth.deps import get_current_user
from app.modules.intelligence.service import (
    get_or_generate_coin_deep_dive,
    refresh_market_intelligence,
)

router = APIRouter(prefix="/api/v1/intelligence", tags=["intelligence"])


@router.get("/overview")
async def get_intelligence_overview(
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Return latest Macro, Fear & Greed, DeFi TVL, News Sentiment, Catalysts & Structured AI Brief."""
    snap = (
        await db.execute(
            select(MarketSentimentSnapshot)
            .order_by(desc(MarketSentimentSnapshot.captured_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    if snap is None:
        await refresh_market_intelligence(db)
        snap = (
            await db.execute(
                select(MarketSentimentSnapshot)
                .order_by(desc(MarketSentimentSnapshot.captured_at))
                .limit(1)
            )
        ).scalar_one_or_none()

    cutoff = datetime.now(timezone.utc) - timedelta(hours=48)
    recent_news = (
        await db.execute(
            select(NewsArticle)
            .where(NewsArticle.published_at >= cutoff)
            .order_by(desc(NewsArticle.published_at))
            .limit(100)
        )
    ).scalars().all()

    sent_counts = Counter(n.sentiment_label for n in recent_news)
    ai_scored = sum(1 for n in recent_news if n.scored_by and n.scored_by != "lexicon")
    cat_counts: Counter[str] = Counter()
    for n in recent_news:
        for c in n.catalysts or []:
            cat_counts[c] += 1

    if snap is None:
        return {"status": "empty"}

    return {
        "captured_at": snap.captured_at.isoformat(),
        "fear_greed_value": snap.fear_greed_value,
        "fear_greed_label": snap.fear_greed_label,
        "fng_history": snap.fng_history_json,
        "total_market_cap_usd": float(snap.total_market_cap_usd) if snap.total_market_cap_usd else None,
        "total_volume_24h_usd": float(snap.total_volume_24h_usd) if snap.total_volume_24h_usd else None,
        "btc_dominance_pct": float(snap.btc_dominance_pct) if snap.btc_dominance_pct else None,
        "eth_dominance_pct": float(snap.eth_dominance_pct) if snap.eth_dominance_pct else None,
        "market_cap_change_24h": float(snap.market_cap_change_24h) if snap.market_cap_change_24h else None,
        "total_defi_tvl_usd": float(snap.total_defi_tvl_usd) if snap.total_defi_tvl_usd else None,
        "top_chains": snap.top_chains_json,
        "news_sentiment_score": float(snap.news_sentiment_score),
        "news_sentiment_label": snap.news_sentiment_label,
        "sentiment_breakdown": {
            "bullish": sent_counts.get("bullish", 0),
            "neutral": sent_counts.get("neutral", 0),
            "bearish": sent_counts.get("bearish", 0),
            "total_48h": len(recent_news),
            "ai_scored": ai_scored,
        },
        "top_catalysts": [
            {"name": name, "count": count} for name, count in cat_counts.most_common(8)
        ],
        "ai_market_brief": snap.ai_market_brief,
        "ai_brief_structured": snap.ai_brief_json or None,
    }


@router.get("/news")
async def list_crypto_news(
    symbol: str | None = Query(default=None),
    sentiment: Literal["bullish", "neutral", "bearish"] | None = Query(default=None),
    catalyst: str | None = Query(default=None),
    source: str | None = Query(default=None),
    limit: int = Query(default=30, ge=5, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    query = select(NewsArticle).order_by(desc(NewsArticle.published_at))
    if symbol:
        base = symbol.upper().split("/")[0]
        query = query.where(NewsArticle.mentioned_coins.any(base))
    if sentiment:
        query = query.where(NewsArticle.sentiment_label == sentiment)
    if catalyst:
        query = query.where(NewsArticle.catalysts.any(catalyst))
    if source:
        query = query.where(NewsArticle.source == source)

    rows = (await db.execute(query.limit(limit))).scalars().all()
    return [
        {
            "id": str(r.id),
            "source": r.source,
            "title": r.title,
            "summary": r.summary,
            "url": r.url,
            "published_at": r.published_at.isoformat(),
            "sentiment_label": r.sentiment_label,
            "sentiment_score": float(r.sentiment_score),
            "mentioned_coins": r.mentioned_coins,
            "catalysts": r.catalysts,
            "ai_impact_note": r.ai_impact_note,
            "scored_by": r.scored_by,
        }
        for r in rows
    ]


@router.get("/fundamentals")
async def list_coin_fundamentals(
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    funds = (
        await db.execute(
            select(CoinFundamental).order_by(desc(CoinFundamental.market_cap_usd))
        )
    ).scalars().all()

    subq = (
        select(
            ScreenerSnapshot.symbol,
            func.max(ScreenerSnapshot.computed_at).label("max_ts"),
        )
        .where(ScreenerSnapshot.timeframe == "4h")
        .group_by(ScreenerSnapshot.symbol)
        .subquery()
    )
    ta_rows = (
        await db.execute(
            select(ScreenerSnapshot)
            .join(
                subq,
                (ScreenerSnapshot.symbol == subq.c.symbol)
                & (ScreenerSnapshot.computed_at == subq.c.max_ts),
            )
            .where(ScreenerSnapshot.timeframe == "4h")
        )
    ).scalars().all()
    ta_by_base = {r.symbol.split("/")[0]: r for r in ta_rows}

    result = []
    for f in funds:
        ta = ta_by_base.get(f.symbol)
        result.append(
            {
                "symbol": f.symbol,
                "name": f.name,
                "price_usd": float(f.price_usd),
                "market_cap_usd": float(f.market_cap_usd) if f.market_cap_usd else None,
                "fdv_usd": float(f.fdv_usd) if f.fdv_usd else None,
                "mc_fdv_ratio": float(f.mc_fdv_ratio) if f.mc_fdv_ratio else None,
                "volume_24h_usd": float(f.volume_24h_usd) if f.volume_24h_usd else None,
                "price_change_24h_pct": float(f.price_change_24h_pct) if f.price_change_24h_pct is not None else None,
                "price_change_7d_pct": float(f.price_change_7d_pct) if f.price_change_7d_pct is not None else None,
                "ath_usd": float(f.ath_usd) if f.ath_usd else None,
                "ath_change_pct": float(f.ath_change_pct) if f.ath_change_pct is not None else None,
                "chain_tvl_usd": float(f.chain_tvl_usd) if f.chain_tvl_usd else None,
                "news_sentiment_score": float(f.news_sentiment_score),
                "news_mentions_24h": f.news_mentions_24h,
                "ta_4h_regime": ta.trend_regime if ta else None,
                "ta_4h_rsi": float(ta.rsi_14) if (ta and ta.rsi_14 is not None) else None,
                "ta_4h_swing_score": float(ta.swing_score) if (ta and ta.swing_score is not None) else None,
                "updated_at": f.updated_at.isoformat(),
            }
        )
    return result


@router.get("/onchain-whales")
async def get_onchain_whale_metrics(
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Return Stablecoin 7d Net Flows, Global DEX Volume, Derivatives OI, Mempool Fees & Orderbook Whale Walls."""
    snap = (
        await db.execute(
            select(OnchainWhaleSnapshot)
            .order_by(desc(OnchainWhaleSnapshot.captured_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if snap is None:
        await refresh_market_intelligence(db)
        snap = (
            await db.execute(
                select(OnchainWhaleSnapshot)
                .order_by(desc(OnchainWhaleSnapshot.captured_at))
                .limit(1)
            )
        ).scalar_one_or_none()

    if snap is None:
        return {"status": "empty"}

    return {
        "captured_at": snap.captured_at.isoformat(),
        "total_stablecoin_mcap_usd": float(snap.total_stablecoin_mcap_usd) if snap.total_stablecoin_mcap_usd else None,
        "stablecoin_7d_change_usd": float(snap.stablecoin_7d_change_usd) if snap.stablecoin_7d_change_usd else None,
        "stablecoin_7d_change_pct": float(snap.stablecoin_7d_change_pct) if snap.stablecoin_7d_change_pct else None,
        "dex_volume_24h_usd": float(snap.dex_volume_24h_usd) if snap.dex_volume_24h_usd else None,
        "dex_volume_change_7d_pct": float(snap.dex_volume_change_7d_pct) if snap.dex_volume_change_7d_pct else None,
        "deriv_open_interest_btc": float(snap.deriv_open_interest_btc) if snap.deriv_open_interest_btc else None,
        "deriv_volume_24h_btc": float(snap.deriv_volume_24h_btc) if snap.deriv_volume_24h_btc else None,
        "btc_mempool_fastest_sat": snap.btc_mempool_fastest_sat,
        "btc_mempool_hour_sat": snap.btc_mempool_hour_sat,
        "top_stablecoins": snap.top_stablecoins_json,
        "top_deriv_venues": snap.top_deriv_venues_json,
        "orderbook_whales": snap.orderbook_whales_json,
    }


class DeepDiveRequest(BaseModel):
    symbol: str = "BTC"
    exchange_id: Literal["binance", "bybit", "okx"] = "binance"
    force_refresh: bool = False


@router.post("/deep-dive")
async def create_coin_deep_dive(
    payload: DeepDiveRequest,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    return await get_or_generate_coin_deep_dive(
        db=db,
        symbol=payload.symbol,
        exchange_id=payload.exchange_id,
        force_refresh=payload.force_refresh,
    )


@router.post("/refresh")
async def trigger_intelligence_refresh(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    return await refresh_market_intelligence(db)
