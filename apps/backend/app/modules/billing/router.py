from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import Order, Plan, User
from app.modules.auth.deps import get_current_user
from app.modules.billing.service import get_user_entitlements

router = APIRouter(prefix="/api/v1/billing", tags=["billing"])


@router.get("/plans")
async def list_plans(db: AsyncSession = Depends(get_db)) -> list[dict[str, object]]:
    result = await db.execute(select(Plan).order_by(Plan.price_monthly_usd.asc()))
    plans = result.scalars().all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "price_monthly_usd": float(p.price_monthly_usd),
            "price_annual_usd": float(p.price_annual_usd),
            "max_exchanges": p.max_exchanges,
            "max_live_bots": p.max_live_bots,
            "max_paper_bots": p.max_paper_bots,
            "max_backtest_days": p.max_backtest_days,
            "allow_live_trading": p.allow_live_trading,
            "allow_webhooks": p.allow_webhooks,
            "features": p.features_json,
        }
        for p in plans
    ]


@router.get("/entitlements")
async def my_entitlements(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    status = await get_user_entitlements(db, user.id)
    return asdict(status)


@router.get("/broker-rebates/summary")
async def broker_rebate_summary(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Track filled live Spot volume & estimated Exchange Broker Rebate revenue."""
    rows = await db.execute(
        select(
            Order.exchange_id,
            func.count(Order.id).label("filled_orders"),
            func.coalesce(func.sum(Order.notional_quote_usd), Decimal("0")).label("volume_usd"),
            func.coalesce(func.sum(Order.fee_usd), Decimal("0")).label("fees_usd"),
            func.coalesce(func.sum(Order.estimated_rebate_usd), Decimal("0")).label("est_rebate_usd"),
        )
        .where(
            Order.user_id == user.id,
            Order.execution_mode == "live",
            Order.status == "filled",
        )
        .group_by(Order.exchange_id)
    )
    by_exchange = [
        {
            "exchange_id": r.exchange_id,
            "filled_orders": int(r.filled_orders),
            "volume_usd": float(r.volume_usd),
            "fees_usd": float(r.fees_usd),
            "estimated_rebate_usd": float(r.est_rebate_usd),
        }
        for r in rows.all()
    ]
    return {
        "total_volume_usd": sum(item["volume_usd"] for item in by_exchange),
        "total_estimated_rebate_usd": sum(
            item["estimated_rebate_usd"] for item in by_exchange
        ),
        "by_exchange": by_exchange,
    }
