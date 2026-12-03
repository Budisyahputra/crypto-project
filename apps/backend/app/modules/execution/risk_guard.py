from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from typing import Literal

from app.core.circuit_breaker import validate_market_sanity


@dataclass(frozen=True)
class RiskInput:
    action: Literal["BUY", "SELL"]
    execution_mode: Literal["paper", "live"]
    lifecycle_status: str
    global_kill_switch: bool
    plan_allow_live: bool
    active_live_bots: int
    max_live_bots: int
    entitlements_enforced: bool

    # Cooldown & drawdown
    cooldown_until: datetime | None
    daily_loss_pct: Decimal
    max_daily_loss_pct: Decimal
    total_drawdown_pct: Decimal
    max_drawdown_pct: Decimal

    # Spot balances & sizing
    allocated_quote_usd: Decimal
    available_quote_usd: Decimal
    available_base_qty: Decimal
    max_position_pct: Decimal
    allocation_fraction: Decimal

    # Exchange filter rules
    min_notional_quote: Decimal
    step_size: Decimal

    # Protection levels
    stop_loss_pct: Decimal
    take_profit_pct: Decimal | None
    suggested_sl_price: Decimal | None
    suggested_tp_price: Decimal | None

    # Live price sanity
    current_price: Decimal
    reference_close: Decimal | None
    price_timestamp: datetime | None
    bid: Decimal | None = None
    ask: Decimal | None = None
    is_emergency_exit: bool = False  # SL/Trailing/KillSwitch bypasses cooldown & drawdown block


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    order_qty: Decimal = Decimal("0")
    notional_usd: Decimal = Decimal("0")
    stop_loss_price: Decimal | None = None
    take_profit_price: Decimal | None = None
    failed_gate: str | None = None
    reason: str = "Approved"
    should_pause_bot: bool = False


def _floor_to_step(qty: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return qty.quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    units = (qty / step).to_integral_value(rounding=ROUND_DOWN)
    return units * step


class RiskGuardEngine:
    """
    7-Gate Pre-Trade Risk Validator.
    Every Spot order (Paper or Live) MUST pass all 7 gates before execution.
    """

    def evaluate(self, req: RiskInput) -> RiskDecision:
        # Gate 1: Kill Switch & Lifecycle
        if req.global_kill_switch and not req.is_emergency_exit:
            return RiskDecision(
                approved=False,
                failed_gate="gate_1_kill_switch",
                reason="Global Kill Switch is enabled",
                should_pause_bot=True,
            )

        expected_status = "live_running" if req.execution_mode == "live" else "paper_running"
        if req.lifecycle_status != expected_status and not req.is_emergency_exit:
            return RiskDecision(
                approved=False,
                failed_gate="gate_1_lifecycle",
                reason=f"Bot status '{req.lifecycle_status}' is not '{expected_status}'",
            )

        # Gate 2: Plan Entitlements (Live entries)
        if req.execution_mode == "live" and req.action == "BUY" and req.entitlements_enforced:
            if not req.plan_allow_live:
                return RiskDecision(
                    approved=False,
                    failed_gate="gate_2_entitlement",
                    reason="Current subscription plan does not allow Live Trading",
                    should_pause_bot=True,
                )
            if req.active_live_bots > req.max_live_bots:
                return RiskDecision(
                    approved=False,
                    failed_gate="gate_2_entitlement",
                    reason=f"Live bot quota exceeded ({req.active_live_bots}/{req.max_live_bots})",
                )

        # Gate 3: Post-Stop-Loss Cooldown (only gates new BUY entries)
        if req.action == "BUY" and req.cooldown_until is not None:
            now = datetime.now(timezone.utc)
            cd = (
                req.cooldown_until
                if req.cooldown_until.tzinfo is not None
                else req.cooldown_until.replace(tzinfo=timezone.utc)
            )
            if now < cd:
                return RiskDecision(
                    approved=False,
                    failed_gate="gate_3_cooldown",
                    reason=f"Bot is in post-SL cooldown until {cd.isoformat()}",
                )

        # Gate 4: Daily Loss & Max Drawdown Circuit Breaker (only gates BUY entries)
        if req.action == "BUY":
            if req.daily_loss_pct >= req.max_daily_loss_pct:
                return RiskDecision(
                    approved=False,
                    failed_gate="gate_4_daily_loss",
                    reason=(
                        f"Daily loss limit breached ({req.daily_loss_pct:.2f}% >= "
                        f"{req.max_daily_loss_pct:.2f}%)"
                    ),
                    should_pause_bot=True,
                )
            if req.total_drawdown_pct >= req.max_drawdown_pct:
                return RiskDecision(
                    approved=False,
                    failed_gate="gate_4_max_drawdown",
                    reason=(
                        f"Max drawdown breached ({req.total_drawdown_pct:.2f}% >= "
                        f"{req.max_drawdown_pct:.2f}%)"
                    ),
                    should_pause_bot=True,
                )

        # Gate 7 (run price sanity before sizing math): Bad-Tick / Staleness Guard
        sanity = validate_market_sanity(
            current_price=req.current_price,
            reference_close=req.reference_close,
            price_timestamp=req.price_timestamp,
            bid=req.bid,
            ask=req.ask,
        )
        if not sanity.ok and not req.is_emergency_exit:
            return RiskDecision(
                approved=False,
                failed_gate="gate_7_market_sanity",
                reason=sanity.reason or "Market price sanity check failed",
            )

        # Gate 5 & 6: Spot Balance, Position Sizing & Exchange Filter Compliance
        if req.action == "BUY":
            max_trade_quote = (
                req.allocated_quote_usd
                * (req.max_position_pct / Decimal("100"))
                * req.allocation_fraction
            )
            notional = min(max_trade_quote, req.available_quote_usd)
            if notional < req.min_notional_quote:
                return RiskDecision(
                    approved=False,
                    failed_gate="gate_5_spot_balance",
                    reason=(
                        f"Order notional {notional:.2f} USDT below exchange min_notional "
                        f"({req.min_notional_quote:.2f} USDT)"
                    ),
                )

            raw_qty = notional / req.current_price
            order_qty = _floor_to_step(raw_qty, req.step_size)
            actual_notional = order_qty * req.current_price
            if order_qty <= 0 or actual_notional < req.min_notional_quote:
                return RiskDecision(
                    approved=False,
                    failed_gate="gate_6_step_size",
                    reason="Rounded order quantity falls below exchange min_notional",
                )

            # Enforce hard SL ceiling so strategy cannot expose more than stop_loss_pct
            hard_sl = req.current_price * (Decimal("1") - req.stop_loss_pct / Decimal("100"))
            sl_price = (
                max(hard_sl, req.suggested_sl_price)
                if req.suggested_sl_price is not None and req.suggested_sl_price < req.current_price
                else hard_sl
            )
            tp_price: Decimal | None = None
            if req.take_profit_pct is not None and req.take_profit_pct > 0:
                tp_price = req.current_price * (
                    Decimal("1") + req.take_profit_pct / Decimal("100")
                )
            elif req.suggested_tp_price is not None and req.suggested_tp_price > req.current_price:
                tp_price = req.suggested_tp_price

            return RiskDecision(
                approved=True,
                order_qty=order_qty,
                notional_usd=actual_notional.quantize(Decimal("0.0001")),
                stop_loss_price=sl_price.quantize(Decimal("0.00000001")),
                take_profit_price=tp_price.quantize(Decimal("0.00000001")) if tp_price else None,
                reason="All 7 risk gates passed (Spot BUY)",
            )

        # Spot SELL validation (no shorting allowed)
        order_qty = _floor_to_step(req.available_base_qty, req.step_size)
        notional = order_qty * req.current_price
        if order_qty <= 0 or notional < req.min_notional_quote:
            return RiskDecision(
                approved=False,
                failed_gate="gate_5_spot_balance",
                reason=(
                    f"Available Spot base balance ({order_qty}) worth {notional:.2f} USDT "
                    f"is below min_notional ({req.min_notional_quote:.2f} USDT)"
                ),
            )

        return RiskDecision(
            approved=True,
            order_qty=order_qty,
            notional_usd=notional.quantize(Decimal("0.0001")),
            reason="All 7 risk gates passed (Spot SELL)",
        )
