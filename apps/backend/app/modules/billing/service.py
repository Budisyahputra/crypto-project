from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.models import BotInstance, ExchangeConnection, Plan, Subscription


@dataclass(frozen=True)
class EntitlementStatus:
    plan_id: str
    plan_name: str
    allow_live_trading: bool
    max_live_bots: int
    max_paper_bots: int
    max_exchanges: int
    max_backtest_days: int
    active_live_bots: int
    active_paper_bots: int
    active_exchanges: int
    enforced: bool


async def get_user_entitlements(
    db: AsyncSession, user_id: uuid.UUID
) -> EntitlementStatus:
    settings = get_settings()

    sub_q = await db.execute(
        select(Subscription)
        .where(
            Subscription.user_id == user_id,
            Subscription.status.in_(["active", "trialing"]),
        )
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )
    sub = sub_q.scalar_one_or_none()
    plan_id = sub.plan_id if sub else "free"

    plan_q = await db.execute(select(Plan).where(Plan.id == plan_id))
    plan = plan_q.scalar_one_or_none()
    if plan is None:
        # Fallback defaults if plans table hasn't been seeded yet
        allow_live = not settings.saas_enforce_entitlements
        max_live = 25 if allow_live else 0
        max_paper = 50
        max_exchanges = 10
        max_bt_days = 1825
        plan_name = "Personal Mode"
    else:
        allow_live = plan.allow_live_trading or (not settings.saas_enforce_entitlements)
        max_live = plan.max_live_bots if settings.saas_enforce_entitlements else max(plan.max_live_bots, 25)
        max_paper = plan.max_paper_bots
        max_exchanges = plan.max_exchanges
        max_bt_days = plan.max_backtest_days
        plan_name = plan.name

    live_count = (
        await db.execute(
            select(func.count(BotInstance.id)).where(
                BotInstance.user_id == user_id,
                BotInstance.execution_mode == "live",
                BotInstance.lifecycle_status != "archived",
            )
        )
    ).scalar_one()

    paper_count = (
        await db.execute(
            select(func.count(BotInstance.id)).where(
                BotInstance.user_id == user_id,
                BotInstance.execution_mode == "paper",
                BotInstance.lifecycle_status != "archived",
            )
        )
    ).scalar_one()

    exch_count = (
        await db.execute(
            select(func.count(ExchangeConnection.id)).where(
                ExchangeConnection.user_id == user_id,
                ExchangeConnection.status == "active",
            )
        )
    ).scalar_one()

    return EntitlementStatus(
        plan_id=plan_id,
        plan_name=plan_name,
        allow_live_trading=allow_live,
        max_live_bots=max_live,
        max_paper_bots=max_paper,
        max_exchanges=max_exchanges,
        max_backtest_days=max_bt_days,
        active_live_bots=int(live_count),
        active_paper_bots=int(paper_count),
        active_exchanges=int(exch_count),
        enforced=settings.saas_enforce_entitlements,
    )
