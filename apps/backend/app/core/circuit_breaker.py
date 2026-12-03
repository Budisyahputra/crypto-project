from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from app.config import get_settings


@dataclass(frozen=True)
class SanityCheckResult:
    ok: bool
    reason: str | None = None


def validate_market_sanity(
    current_price: Decimal,
    reference_close: Decimal | None,
    price_timestamp: datetime | None,
    bid: Decimal | None = None,
    ask: Decimal | None = None,
    max_staleness_seconds: int | None = None,
    max_deviation_pct: float | None = None,
    max_spread_pct: float = 2.0,
) -> SanityCheckResult:
    """Gate #7: Protect execution against stale feeds, bad ticks, and extreme spreads."""
    settings = get_settings()
    staleness_limit = max_staleness_seconds or settings.max_price_staleness_seconds
    deviation_limit = Decimal(
        str(max_deviation_pct or settings.max_single_tick_deviation_pct)
    )

    if current_price <= 0:
        return SanityCheckResult(False, "Invalid non-positive market price")

    if price_timestamp is not None:
        now = datetime.now(timezone.utc)
        ts = (
            price_timestamp
            if price_timestamp.tzinfo is not None
            else price_timestamp.replace(tzinfo=timezone.utc)
        )
        age = (now - ts).total_seconds()
        if age > staleness_limit:
            return SanityCheckResult(
                False,
                f"Stale price feed ({age:.1f}s > {staleness_limit}s limit)",
            )

    if reference_close is not None and reference_close > 0:
        deviation_pct = abs(current_price - reference_close) / reference_close * Decimal("100")
        if deviation_pct > deviation_limit:
            return SanityCheckResult(
                False,
                f"Bad tick anomaly: price deviated {deviation_pct:.2f}% from reference close",
            )

    if bid is not None and ask is not None and bid > 0 and ask >= bid:
        spread_pct = (ask - bid) / bid * Decimal("100")
        if spread_pct > Decimal(str(max_spread_pct)):
            return SanityCheckResult(
                False,
                f"Abnormal orderbook spread ({spread_pct:.2f}% > {max_spread_pct:.2f}%)",
            )

    return SanityCheckResult(True)
