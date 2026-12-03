from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.models import StrategyDefinition, User
from app.modules.auth.deps import get_current_user

router = APIRouter(prefix="/api/v1/strategies", tags=["strategies"])


@router.get("")
async def list_strategies(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, object]]:
    rows = (
        await db.execute(
            select(StrategyDefinition)
            .where(
                or_(
                    StrategyDefinition.is_system_template.is_(True),
                    StrategyDefinition.user_id == user.id,
                )
            )
            .order_by(StrategyDefinition.is_system_template.desc(), StrategyDefinition.name.asc())
        )
    ).scalars().all()

    return [
        {
            "id": str(s.id),
            "slug": s.slug,
            "name": s.name,
            "description": s.description,
            "strategy_type": s.strategy_type,
            "default_timeframe": s.default_timeframe,
            "params_schema_json": s.params_schema_json,
            "default_params_json": s.default_params_json,
            "is_system_template": s.is_system_template,
            "version": s.version,
        }
        for s in rows
    ]
