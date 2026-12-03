from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.modules.execution.risk_guard import RiskGuardEngine, RiskInput


def _base_buy_input(**overrides: object) -> RiskInput:
    defaults: dict[str, object] = {
        "action": "BUY",
        "execution_mode": "paper",
        "lifecycle_status": "paper_running",
        "global_kill_switch": False,
        "plan_allow_live": True,
        "active_live_bots": 0,
        "max_live_bots": 5,
        "entitlements_enforced": True,
        "cooldown_until": None,
        "daily_loss_pct": Decimal("0"),
        "max_daily_loss_pct": Decimal("5"),
        "total_drawdown_pct": Decimal("1"),
        "max_drawdown_pct": Decimal("15"),
        "allocated_quote_usd": Decimal("1000"),
        "available_quote_usd": Decimal("1000"),
        "available_base_qty": Decimal("0"),
        "max_position_pct": Decimal("100"),
        "allocation_fraction": Decimal("1.0"),
        "min_notional_quote": Decimal("10"),
        "step_size": Decimal("0.001"),
        "stop_loss_pct": Decimal("5"),
        "take_profit_pct": Decimal("12"),
        "suggested_sl_price": None,
        "suggested_tp_price": None,
        "current_price": Decimal("100"),
        "reference_close": Decimal("99.8"),
        "price_timestamp": datetime.now(timezone.utc),
        "bid": Decimal("99.95"),
        "ask": Decimal("100.05"),
    }
    defaults.update(overrides)
    return RiskInput(**defaults)  # type: ignore[arg-type]


def test_risk_guard_approves_valid_spot_buy_and_floors_step_size() -> None:
    guard = RiskGuardEngine()
    decision = guard.evaluate(
        _base_buy_input(current_price=Decimal("333.33"), reference_close=Decimal("333.0"))
    )
    assert decision.approved is True
    assert decision.order_qty == Decimal("3.000")  # 1000 / 333.33 floored to 0.001 step
    assert decision.stop_loss_price is not None
    assert decision.stop_loss_price < Decimal("333.33")


def test_risk_guard_blocks_on_kill_switch() -> None:
    guard = RiskGuardEngine()
    decision = guard.evaluate(_base_buy_input(global_kill_switch=True))
    assert decision.approved is False
    assert decision.failed_gate == "gate_1_kill_switch"
    assert decision.should_pause_bot is True


def test_risk_guard_blocks_live_on_free_plan_when_enforced() -> None:
    guard = RiskGuardEngine()
    decision = guard.evaluate(
        _base_buy_input(
            execution_mode="live",
            lifecycle_status="live_running",
            plan_allow_live=False,
            entitlements_enforced=True,
        )
    )
    assert decision.approved is False
    assert decision.failed_gate == "gate_2_entitlement"


def test_risk_guard_blocks_during_post_sl_cooldown() -> None:
    guard = RiskGuardEngine()
    decision = guard.evaluate(
        _base_buy_input(cooldown_until=datetime.now(timezone.utc) + timedelta(hours=4))
    )
    assert decision.approved is False
    assert decision.failed_gate == "gate_3_cooldown"


def test_risk_guard_triggers_daily_loss_circuit_breaker() -> None:
    guard = RiskGuardEngine()
    decision = guard.evaluate(
        _base_buy_input(daily_loss_pct=Decimal("5.5"), max_daily_loss_pct=Decimal("5.0"))
    )
    assert decision.approved is False
    assert decision.failed_gate == "gate_4_daily_loss"
    assert decision.should_pause_bot is True


def test_risk_guard_blocks_bad_tick_and_stale_price() -> None:
    guard = RiskGuardEngine()
    stale = guard.evaluate(
        _base_buy_input(price_timestamp=datetime.now(timezone.utc) - timedelta(seconds=120))
    )
    assert stale.approved is False
    assert stale.failed_gate == "gate_7_market_sanity"

    bad_tick = guard.evaluate(
        _base_buy_input(current_price=Decimal("150"), reference_close=Decimal("100"))
    )
    assert bad_tick.approved is False
    assert bad_tick.failed_gate == "gate_7_market_sanity"


def test_risk_guard_prevents_spot_shorting_when_base_zero() -> None:
    guard = RiskGuardEngine()
    decision = guard.evaluate(_base_buy_input(action="SELL", available_base_qty=Decimal("0")))
    assert decision.approved is False
    assert decision.failed_gate == "gate_5_spot_balance"
