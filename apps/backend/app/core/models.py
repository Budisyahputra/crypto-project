from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False, default="user")
    totp_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    is_2fa_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    telegram_chat_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    timezone: Mapped[str] = mapped_column(Text, nullable=False, default="UTC")
    global_kill_switch: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    risk_disclaimer_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Plan(Base):
    __tablename__ = "plans"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    price_monthly_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0"))
    price_annual_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0"))
    max_exchanges: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_live_bots: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_paper_bots: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    max_backtest_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    allow_live_trading: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_webhooks: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    features_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    plan_id: Mapped[str] = mapped_column(Text, ForeignKey("plans.id"), nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False, default="manual")
    provider_customer_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider_sub_id: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    current_period_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    current_period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ExchangeConnection(Base):
    __tablename__ = "exchange_connections"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False, default="read_only")
    api_key_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    api_secret_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    passphrase_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    data_key_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    api_key_last4: Mapped[str] = mapped_column(Text, nullable=False)
    withdraw_disabled_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ip_whitelist_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class MarketPair(Base):
    __tablename__ = "market_pairs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    base_asset: Mapped[str] = mapped_column(Text, nullable=False)
    quote_asset: Mapped[str] = mapped_column(Text, nullable=False)
    min_notional_quote: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False, default=Decimal("10"))
    min_qty: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False, default=Decimal("0.00001"))
    step_size: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False, default=Decimal("0.00001"))
    tick_size: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False, default=Decimal("0.01"))
    maker_fee_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, default=Decimal("0.001"))
    taker_fee_rate: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False, default=Decimal("0.001"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class OHLCVCandle(Base):
    __tablename__ = "ohlcv_candles"

    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    exchange_id: Mapped[str] = mapped_column(Text, primary_key=True)
    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    timeframe: Mapped[str] = mapped_column(Text, primary_key=True)
    open: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False)
    quote_volume: Mapped[Decimal] = mapped_column(Numeric(28, 10), nullable=False, default=Decimal("0"))
    is_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ScreenerSnapshot(Base):
    __tablename__ = "screener_snapshots"

    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    exchange_id: Mapped[str] = mapped_column(Text, primary_key=True)
    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    timeframe: Mapped[str] = mapped_column(Text, primary_key=True)
    close_price: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    rsi_14: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    ema_20: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    ema_50: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    ema_200: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    macd_hist: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    atr_14: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    atr_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    adx_14: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    volume_ratio_20: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    trend_regime: Mapped[str | None] = mapped_column(Text, nullable=True)
    swing_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    extra_metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False, default="binance")
    symbol: Mapped[str | None] = mapped_column(Text, nullable=True)
    timeframe: Mapped[str] = mapped_column(Text, nullable=False, default="4h")
    conditions_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    channels: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=lambda: ["web", "telegram"])
    cooldown_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=240)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StrategyDefinition(Base):
    __tablename__ = "strategy_definitions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    strategy_type: Mapped[str] = mapped_column(Text, nullable=False)
    default_timeframe: Mapped[str] = mapped_column(Text, nullable=False, default="4h")
    params_schema_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    default_params_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    is_system_template: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    strategy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("strategy_definitions.id"), nullable=False
    )
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False)
    symbols: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    timeframe: Mapped[str] = mapped_column(Text, nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    initial_capital_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    fee_bps: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False, default=Decimal("10.0"))
    slippage_bps: Mapped[Decimal] = mapped_column(Numeric(8, 3), nullable=False, default=Decimal("5.0"))
    params_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="queued")
    total_return_pct: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    sharpe_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    sortino_ratio: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    max_drawdown_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    win_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    profit_factor: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    total_trades: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avg_hold_hours: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    report_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BotInstance(Base):
    __tablename__ = "bot_instances"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    strategy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("strategy_definitions.id"), nullable=False
    )
    exchange_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("exchange_connections.id"), nullable=True
    )
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    timeframe: Mapped[str] = mapped_column(Text, nullable=False)
    execution_mode: Mapped[str] = mapped_column(Text, nullable=False, default="paper")
    lifecycle_status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    source_backtest_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("backtest_runs.id"), nullable=True
    )
    promoted_from_bot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bot_instances.id"), nullable=True
    )
    allocated_quote_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    max_position_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("100.00"))
    stop_loss_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    take_profit_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    trailing_stop_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    max_daily_loss_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False, default=Decimal("5.000"))
    max_drawdown_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False, default=Decimal("15.000"))
    cooldown_candles: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    strategy_params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    runtime_state: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    pause_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PaperBalance(Base):
    __tablename__ = "paper_balances"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    bot_instance_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bot_instances.id", ondelete="CASCADE"), nullable=False
    )
    asset: Mapped[str] = mapped_column(Text, nullable=False)
    free_amount: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False, default=Decimal("0"))
    locked_amount: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False, default=Decimal("0"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    bot_instance_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bot_instances.id", ondelete="CASCADE"), nullable=False
    )
    execution_mode: Mapped[str] = mapped_column(Text, nullable=False)
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    entry_price_avg: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    exit_price_avg: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    cost_quote_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    stop_loss_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    take_profit_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    highest_price_seen: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    exchange_sl_order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    realized_pnl_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    realized_pnl_pct: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False, default=Decimal("0"))
    total_fees_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    close_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    bot_instance_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bot_instances.id", ondelete="CASCADE"), nullable=False
    )
    position_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("positions.id"), nullable=True
    )
    execution_mode: Mapped[str] = mapped_column(Text, nullable=False)
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False)
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    client_order_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    exchange_order_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    broker_id_used: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_broker_tagged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    side: Mapped[str] = mapped_column(Text, nullable=False)
    order_type: Mapped[str] = mapped_column(Text, nullable=False)
    requested_qty: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    filled_qty: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False, default=Decimal("0"))
    requested_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    avg_fill_price: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    notional_quote_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    fee_asset: Mapped[str | None] = mapped_column(Text, nullable=True)
    fee_amount: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False, default=Decimal("0"))
    fee_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    estimated_rebate_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    slippage_bps: Mapped[Decimal | None] = mapped_column(Numeric(10, 3), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_exchange_response: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class EquitySnapshot(Base):
    __tablename__ = "equity_snapshots"

    snapshot_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    bot_instance_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    execution_mode: Mapped[str] = mapped_column(Text, nullable=False)
    total_equity_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    cash_quote_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    position_value_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    unrealized_pnl_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    realized_pnl_usd: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=Decimal("0"))
    drawdown_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False, default=Decimal("0"))


class RiskAuditLog(Base):
    __tablename__ = "risk_audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    bot_instance_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bot_instances.id", ondelete="SET NULL"), nullable=True
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False, default="info")
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    url_hash: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sentiment_label: Mapped[str] = mapped_column(Text, nullable=False, default="neutral")
    sentiment_score: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    mentioned_coins: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    catalysts: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    ai_impact_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    scored_by: Mapped[str] = mapped_column(Text, nullable=False, default="lexicon")
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MarketSentimentSnapshot(Base):
    __tablename__ = "market_sentiment_snapshots"

    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    fear_greed_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fear_greed_label: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_market_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    total_volume_24h_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    btc_dominance_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    eth_dominance_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    market_cap_change_24h: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    total_defi_tvl_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    news_sentiment_score: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    news_sentiment_label: Mapped[str] = mapped_column(Text, nullable=False, default="neutral")
    top_chains_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    fng_history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    ai_market_brief: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_brief_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class CoinFundamental(Base):
    __tablename__ = "coin_fundamentals"

    symbol: Mapped[str] = mapped_column(Text, primary_key=True)
    coingecko_id: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    price_usd: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False, default=Decimal("0"))
    market_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    fdv_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    mc_fdv_ratio: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    volume_24h_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    circulating_supply: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    max_supply: Mapped[Decimal | None] = mapped_column(Numeric(28, 4), nullable=True)
    price_change_24h_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    price_change_7d_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    ath_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    ath_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    chain_tvl_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    news_sentiment_score: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    news_mentions_24h: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class AICoinReport(Base):
    __tablename__ = "ai_coin_reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    symbol: Mapped[str] = mapped_column(Text, nullable=False)
    exchange_id: Mapped[str] = mapped_column(Text, nullable=False, default="binance")
    model_used: Mapped[str] = mapped_column(Text, nullable=False)
    overall_bias: Mapped[str] = mapped_column(Text, nullable=False)
    conviction_score: Mapped[int] = mapped_column(Integer, nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OnchainWhaleSnapshot(Base):
    __tablename__ = "onchain_whale_snapshots"

    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    total_stablecoin_mcap_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    stablecoin_7d_change_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    stablecoin_7d_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    dex_volume_24h_usd: Mapped[Decimal | None] = mapped_column(Numeric(24, 2), nullable=True)
    dex_volume_change_7d_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    deriv_open_interest_btc: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), nullable=True)
    deriv_volume_24h_btc: Mapped[Decimal | None] = mapped_column(Numeric(24, 4), nullable=True)
    btc_mempool_fastest_sat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    btc_mempool_hour_sat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    top_stablecoins_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    top_deriv_venues_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    orderbook_whales_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)


class WebhookEndpoint(Base):
    __tablename__ = "webhook_endpoints"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    bot_instance_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bot_instances.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(Text, nullable=False)
    webhook_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    secret_token: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    trigger_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_payload_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
