from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from decimal import Decimal

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text

from app.config import get_settings
from app.core.db import get_session_factory
from app.core.models import Plan, Subscription, User
from app.core.redis import CHANNEL_LIVE_UPDATES, close_redis, get_redis
from app.core.security import hash_password
from app.modules.analytics.router import router as analytics_router
from app.modules.auth.router import router as auth_router
from app.modules.backtest.router import router as backtest_router
from app.modules.billing.router import router as billing_router
from app.modules.exchanges.router import router as exchanges_router
from app.modules.execution.router import router as bots_router
from app.modules.intelligence.router import router as intelligence_router
from app.modules.market_data.router import router as market_router
from app.modules.strategies.registry import seed_system_strategies
from app.modules.strategies.router import router as strategies_router
from app.modules.webhooks.router import router as webhooks_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _bootstrap_seed_data() -> None:
    """Seed SaaS plans, 3 built-in Spot Swing templates, and personal Owner account."""
    settings = get_settings()
    session_factory = get_session_factory()
    async with session_factory() as db:
        # Ensure default plans exist even if schema.sql wasn't re-run
        default_plans = [
            Plan(
                id="free", name="Explorer (Free)",
                price_monthly_usd=Decimal("0"), price_annual_usd=Decimal("0"),
                max_exchanges=1, max_live_bots=0, max_paper_bots=3,
                max_backtest_days=90, allow_live_trading=False, allow_webhooks=False,
            ),
            Plan(
                id="pro", name="Pro Swing Trader",
                price_monthly_usd=Decimal("24"), price_annual_usd=Decimal("216"),
                max_exchanges=3, max_live_bots=5, max_paper_bots=15,
                max_backtest_days=730, allow_live_trading=True, allow_webhooks=True,
            ),
            Plan(
                id="expert", name="Expert / Quant",
                price_monthly_usd=Decimal("69"), price_annual_usd=Decimal("621"),
                max_exchanges=10, max_live_bots=25, max_paper_bots=50,
                max_backtest_days=1825, allow_live_trading=True, allow_webhooks=True,
            ),
        ]
        for plan in default_plans:
            existing = (await db.execute(select(Plan).where(Plan.id == plan.id))).scalar_one_or_none()
            if existing is None:
                db.add(plan)
        await db.commit()

        # Seed 3 Spot Swing templates
        created_strats = await seed_system_strategies(db)
        if created_strats:
            logger.info("Seeded %d built-in Spot Swing strategy templates", created_strats)

        # Seed personal Owner account on Expert plan for immediate personal dogfooding
        if settings.owner_email and settings.owner_password:
            owner = (
                await db.execute(select(User).where(User.email == settings.owner_email.lower()))
            ).scalar_one_or_none()
            if owner is None:
                owner = User(
                    email=settings.owner_email.lower(),
                    password_hash=hash_password(settings.owner_password),
                    display_name=settings.owner_display_name,
                    role="admin",
                )
                db.add(owner)
                await db.flush()
                db.add(
                    Subscription(
                        user_id=owner.id,
                        plan_id="expert",
                        provider="manual",
                        status="active",
                    )
                )
                await db.commit()
                logger.info("Bootstrapped Owner account: %s (plan=expert)", owner.email)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        await _bootstrap_seed_data()
    except Exception as exc:
        logger.warning("Startup seed skipped/deferred: %s", exc)
    yield
    await close_redis()


settings = get_settings()
app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.1.0",
    description="Global Crypto Analysis & Non-Custodial Spot Swing Auto-Trading MVP",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount all domain routers
app.include_router(auth_router)
app.include_router(billing_router)
app.include_router(exchanges_router)
app.include_router(market_router)
app.include_router(analytics_router)
app.include_router(strategies_router)
app.include_router(backtest_router)
app.include_router(bots_router)
app.include_router(intelligence_router)
app.include_router(webhooks_router)


@app.get("/health")
async def health_check() -> dict[str, object]:
    db_ok = False
    redis_ok = False
    try:
        session_factory = get_session_factory()
        async with session_factory() as db:
            await db.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        pass
    try:
        redis = get_redis()
        redis_ok = bool(await redis.ping())
    except Exception:
        pass

    return {
        "status": "ok" if (db_ok and redis_ok) else "degraded",
        "service": settings.app_name,
        "db": db_ok,
        "redis": redis_ok,
        "exchanges": settings.exchange_list,
    }


@app.websocket("/ws/live")
async def websocket_live_stream(websocket: WebSocket) -> None:
    """Push real-time tickers and bot execution events from Redis Pub/Sub to Next.js UI."""
    await websocket.accept()
    redis = get_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe(CHANNEL_LIVE_UPDATES)
    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message and message.get("data"):
                await websocket.send_text(str(message["data"]))
            else:
                await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        pass
    finally:
        await pubsub.unsubscribe(CHANNEL_LIVE_UPDATES)
        await pubsub.aclose()
