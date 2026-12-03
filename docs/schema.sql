-- ============================================================================
-- Crypto Analysis & Spot Swing Auto-Trading Platform
-- MVP Database Schema: PostgreSQL 16 + TimescaleDB 2.x
-- Design Principles:
--   1. Multi-tenant SaaS-ready (user_id on all user-owned entities)
--   2. Non-custodial enforcement at DB constraint level (withdraw_disabled_verified)
--   3. Strict financial precision using NUMERIC (never FLOAT/DOUBLE)
--   4. Idempotent order execution (UNIQUE client_order_id) + Broker Rebate tracking
--   5. Single DB engine: Relational + Time-Series Hypertables + Continuous Aggregates
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ============================================================================
-- 1. USERS, SECURITY & SAAS ENTITLEMENTS
-- ============================================================================

CREATE TABLE users (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email               TEXT NOT NULL UNIQUE,
    password_hash       TEXT NOT NULL,
    display_name        TEXT NOT NULL,
    role                TEXT NOT NULL DEFAULT 'user'
                        CHECK (role IN ('user', 'admin')),
    totp_secret_enc     BYTEA,                          -- Encrypted TOTP secret for 2FA
    is_2fa_enabled      BOOLEAN NOT NULL DEFAULT FALSE,
    telegram_chat_id    TEXT,
    timezone            TEXT NOT NULL DEFAULT 'UTC',
    global_kill_switch  BOOLEAN NOT NULL DEFAULT FALSE, -- Emergency stop for all live bots
    risk_disclaimer_at  TIMESTAMPTZ,                    -- Timestamp user accepted risk terms
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE plans (
    id                  TEXT PRIMARY KEY,               -- 'free', 'pro', 'expert', 'enterprise'
    name                TEXT NOT NULL,
    price_monthly_usd   NUMERIC(10, 2) NOT NULL DEFAULT 0,
    price_annual_usd    NUMERIC(10, 2) NOT NULL DEFAULT 0,
    max_exchanges       INTEGER NOT NULL DEFAULT 1,
    max_live_bots       INTEGER NOT NULL DEFAULT 0,
    max_paper_bots      INTEGER NOT NULL DEFAULT 3,
    max_backtest_days   INTEGER NOT NULL DEFAULT 90,
    allow_live_trading  BOOLEAN NOT NULL DEFAULT FALSE,
    allow_webhooks      BOOLEAN NOT NULL DEFAULT FALSE,
    features_json       JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Default SaaS Tiers (aligned with Freemium SaaS + Exchange Broker Rebate model)
INSERT INTO plans (
    id, name, price_monthly_usd, price_annual_usd,
    max_exchanges, max_live_bots, max_paper_bots, max_backtest_days,
    allow_live_trading, allow_webhooks, features_json
) VALUES
    ('free', 'Explorer (Free)', 0.00, 0.00, 1, 0, 3, 90, FALSE, FALSE,
     '{"screener": "basic", "alerts_limit": 5, "telegram_alerts": true}'::JSONB),
    ('pro', 'Pro Swing Trader', 24.00, 216.00, 3, 5, 15, 730, TRUE, TRUE,
     '{"screener": "full", "alerts_limit": 50, "telegram_alerts": true, "shadow_paper": true}'::JSONB),
    ('expert', 'Expert / Quant', 69.00, 621.00, 10, 25, 50, 1825, TRUE, TRUE,
     '{"screener": "full", "alerts_limit": 250, "telegram_alerts": true, "shadow_paper": true, "api_export": true}'::JSONB)
ON CONFLICT (id) DO NOTHING;

CREATE TABLE subscriptions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_id                 TEXT NOT NULL REFERENCES plans(id),
    provider                TEXT NOT NULL DEFAULT 'manual'
                            CHECK (provider IN ('manual', 'paddle', 'lemonsqueezy', 'nowpayments')),
    provider_customer_id    TEXT,
    provider_sub_id         TEXT UNIQUE,
    status                  TEXT NOT NULL DEFAULT 'active'
                            CHECK (status IN ('active', 'trialing', 'past_due', 'canceled', 'expired')),
    current_period_start    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    current_period_end      TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_subscriptions_user_status ON subscriptions(user_id, status);

-- ============================================================================
-- 2. NON-CUSTODIAL EXCHANGE CONNECTIONS
-- ============================================================================

CREATE TABLE exchange_connections (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exchange_id                 TEXT NOT NULL
                                CHECK (exchange_id IN ('binance', 'bybit', 'okx')),
    label                       TEXT NOT NULL,
    mode                        TEXT NOT NULL DEFAULT 'read_only'
                                CHECK (mode IN ('read_only', 'trade_only', 'testnet')),

    -- Envelope Encryption (AES-256-GCM; DEK encrypted by Master Key / KMS)
    api_key_enc                 BYTEA NOT NULL,
    api_secret_enc              BYTEA NOT NULL,
    passphrase_enc              BYTEA,                  -- Required for OKX
    data_key_enc                BYTEA NOT NULL,         -- Per-record encrypted DEK
    key_version                 INTEGER NOT NULL DEFAULT 1,
    api_key_last4               TEXT NOT NULL,

    -- Security Enforcement (CRITICAL: Trade keys MUST have withdrawals disabled)
    withdraw_disabled_verified  BOOLEAN NOT NULL DEFAULT FALSE,
    ip_whitelist_verified       BOOLEAN NOT NULL DEFAULT FALSE,
    last_verified_at            TIMESTAMPTZ,
    status                      TEXT NOT NULL DEFAULT 'active'
                                CHECK (status IN ('active', 'invalid_key', 'rate_limited', 'revoked')),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_user_exchange_label UNIQUE (user_id, exchange_id, label),
    CONSTRAINT chk_no_withdraw_on_trade CHECK (
        mode <> 'trade_only' OR withdraw_disabled_verified = TRUE
    )
);

CREATE INDEX idx_exchange_conn_user ON exchange_connections(user_id, exchange_id);

-- ============================================================================
-- 3. MARKET METADATA & TIMESCALEDB TIME-SERIES ANALYTICS
-- ============================================================================

CREATE TABLE market_pairs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    exchange_id         TEXT NOT NULL,
    symbol              TEXT NOT NULL,                  -- Standard CCXT format: 'BTC/USDT'
    base_asset          TEXT NOT NULL,                  -- 'BTC'
    quote_asset         TEXT NOT NULL,                  -- 'USDT'
    min_notional_quote  NUMERIC(24, 10) NOT NULL DEFAULT 10,
    min_qty             NUMERIC(28, 12) NOT NULL DEFAULT 0.00001,
    step_size           NUMERIC(28, 12) NOT NULL DEFAULT 0.00001,
    tick_size           NUMERIC(24, 10) NOT NULL DEFAULT 0.01,
    maker_fee_rate      NUMERIC(10, 6) NOT NULL DEFAULT 0.001,  -- 0.10%
    taker_fee_rate      NUMERIC(10, 6) NOT NULL DEFAULT 0.001,  -- 0.10%
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_market_pair UNIQUE (exchange_id, symbol)
);

-- Base OHLCV Candles Hypertable (primarily stores 15m base candles & backfilled timeframes)
CREATE TABLE ohlcv_candles (
    open_time       TIMESTAMPTZ NOT NULL,
    exchange_id     TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    timeframe       TEXT NOT NULL CHECK (timeframe IN ('15m', '1h', '4h', '1d')),
    open            NUMERIC(24, 10) NOT NULL,
    high            NUMERIC(24, 10) NOT NULL,
    low             NUMERIC(24, 10) NOT NULL,
    close           NUMERIC(24, 10) NOT NULL,
    volume          NUMERIC(28, 10) NOT NULL,
    quote_volume    NUMERIC(28, 10) NOT NULL DEFAULT 0,
    is_closed       BOOLEAN NOT NULL DEFAULT TRUE,

    PRIMARY KEY (exchange_id, symbol, timeframe, open_time)
);

SELECT create_hypertable(
    'ohlcv_candles',
    by_range('open_time', INTERVAL '7 days'),
    if_not_exists => TRUE
);

CREATE INDEX idx_ohlcv_lookup ON ohlcv_candles (symbol, timeframe, open_time DESC);

-- Enable native TimescaleDB columnar compression for historical candles (> 30 days)
ALTER TABLE ohlcv_candles SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'exchange_id, symbol, timeframe',
    timescaledb.compress_orderby = 'open_time DESC'
);

SELECT add_compression_policy('ohlcv_candles', INTERVAL '30 days', if_not_exists => TRUE);

-- Continuous Aggregate: Auto-build 4h swing candles from 15m base candles
CREATE MATERIALIZED VIEW ohlcv_4h_cagg
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('4 hours', open_time)   AS open_time,
    exchange_id,
    symbol,
    first(open, open_time)              AS open,
    max(high)                           AS high,
    min(low)                            AS low,
    last(close, open_time)              AS close,
    sum(volume)                         AS volume,
    sum(quote_volume)                   AS quote_volume
FROM ohlcv_candles
WHERE timeframe = '15m' AND is_closed = TRUE
GROUP BY time_bucket('4 hours', open_time), exchange_id, symbol
WITH NO DATA;

SELECT add_continuous_aggregate_policy('ohlcv_4h_cagg',
    start_offset    => INTERVAL '3 days',
    end_offset      => INTERVAL '15 minutes',
    schedule_interval => INTERVAL '15 minutes',
    if_not_exists   => TRUE
);

-- Precomputed Swing Screener Metrics (TimescaleDB Hypertable)
CREATE TABLE screener_snapshots (
    computed_at     TIMESTAMPTZ NOT NULL,
    exchange_id     TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    timeframe       TEXT NOT NULL CHECK (timeframe IN ('15m', '1h', '4h', '1d')),
    close_price     NUMERIC(24, 10) NOT NULL,
    rsi_14          NUMERIC(8, 4),
    ema_20          NUMERIC(24, 10),
    ema_50          NUMERIC(24, 10),
    ema_200         NUMERIC(24, 10),
    macd_hist       NUMERIC(24, 10),
    atr_14          NUMERIC(24, 10),
    atr_pct         NUMERIC(8, 4),
    adx_14          NUMERIC(8, 4),
    volume_ratio_20 NUMERIC(10, 4),
    trend_regime    TEXT CHECK (trend_regime IN ('uptrend', 'downtrend', 'ranging')),
    swing_score     NUMERIC(5, 2),                      -- 0.00 to 100.00 composite score
    extra_metrics   JSONB NOT NULL DEFAULT '{}'::JSONB, -- Phase 2: on-chain & sentiment scores

    PRIMARY KEY (exchange_id, symbol, timeframe, computed_at)
);

SELECT create_hypertable(
    'screener_snapshots',
    by_range('computed_at', INTERVAL '7 days'),
    if_not_exists => TRUE
);

SELECT add_retention_policy('screener_snapshots', INTERVAL '90 days', if_not_exists => TRUE);

-- User Alert Rules (Screener & Price Alerts -> Web / Telegram)
CREATE TABLE alert_rules (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name                TEXT NOT NULL,
    exchange_id         TEXT NOT NULL DEFAULT 'binance',
    symbol              TEXT,                           -- NULL = scan across watchlist/all pairs
    timeframe           TEXT NOT NULL DEFAULT '4h'
                        CHECK (timeframe IN ('15m', '1h', '4h', '1d')),
    conditions_json     JSONB NOT NULL,                 -- e.g. {"rsi_14": {"lt": 35}, "trend_regime": "uptrend"}
    channels            TEXT[] NOT NULL DEFAULT ARRAY['web', 'telegram'],
    cooldown_minutes    INTEGER NOT NULL DEFAULT 240,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    last_triggered_at   TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_alert_rules_active ON alert_rules(is_active, exchange_id, timeframe);

-- ============================================================================
-- 4. STRATEGIES, BACKTESTING & BOT LIFECYCLE (PAPER -> LIVE)
-- ============================================================================

CREATE TABLE strategy_definitions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID REFERENCES users(id) ON DELETE CASCADE, -- NULL = System Built-in Template
    slug                TEXT NOT NULL,
    name                TEXT NOT NULL,
    description         TEXT,
    strategy_type       TEXT NOT NULL
                        CHECK (strategy_type IN (
                            'ema_pullback_swing',
                            'breakout_atr_swing',
                            'smart_dca_spot',
                            'mean_reversion_oversold_swing',
                            'rsi_mean_reversion',
                            'custom_rule'
                        )),
    default_timeframe   TEXT NOT NULL DEFAULT '4h'
                        CHECK (default_timeframe IN ('15m', '1h', '4h', '1d')),
    params_schema_json  JSONB NOT NULL DEFAULT '{}'::JSONB,
    default_params_json JSONB NOT NULL DEFAULT '{}'::JSONB,
    is_system_template  BOOLEAN NOT NULL DEFAULT FALSE,
    version             INTEGER NOT NULL DEFAULT 1,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE backtest_runs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    strategy_id         UUID NOT NULL REFERENCES strategy_definitions(id),
    exchange_id         TEXT NOT NULL,
    symbols             TEXT[] NOT NULL,
    timeframe           TEXT NOT NULL CHECK (timeframe IN ('15m', '1h', '4h', '1d')),
    start_time          TIMESTAMPTZ NOT NULL,
    end_time            TIMESTAMPTZ NOT NULL,
    initial_capital_usd NUMERIC(24, 8) NOT NULL,
    fee_bps             NUMERIC(8, 3) NOT NULL DEFAULT 10.0,  -- 10 bps = 0.10%
    slippage_bps        NUMERIC(8, 3) NOT NULL DEFAULT 5.0,   -- 5 bps = 0.05%
    params_snapshot     JSONB NOT NULL,

    -- Performance Evaluation Metrics
    status              TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    total_return_pct    NUMERIC(12, 4),
    sharpe_ratio        NUMERIC(10, 4),
    sortino_ratio       NUMERIC(10, 4),
    max_drawdown_pct    NUMERIC(10, 4),
    win_rate_pct        NUMERIC(8, 4),
    profit_factor       NUMERIC(10, 4),
    total_trades        INTEGER,
    avg_hold_hours      NUMERIC(10, 2),
    report_json         JSONB,                          -- Equity curve summary & trade breakdown
    error_message       TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ
);

CREATE INDEX idx_backtest_runs_user ON backtest_runs(user_id, created_at DESC);

CREATE TABLE bot_instances (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name                    TEXT NOT NULL,
    strategy_id             UUID NOT NULL REFERENCES strategy_definitions(id),
    exchange_connection_id  UUID REFERENCES exchange_connections(id), -- NULL allowed for Paper mode
    exchange_id             TEXT NOT NULL,
    symbol                  TEXT NOT NULL,              -- Spot pair: e.g. 'SOL/USDT'
    timeframe               TEXT NOT NULL CHECK (timeframe IN ('15m', '1h', '4h', '1d')),

    -- Mode & State Machine (Strategy Validation Lifecycle)
    execution_mode          TEXT NOT NULL DEFAULT 'paper'
                            CHECK (execution_mode IN ('paper', 'live')),
    lifecycle_status        TEXT NOT NULL DEFAULT 'draft'
                            CHECK (lifecycle_status IN (
                                'draft', 'paper_running', 'live_running',
                                'paused', 'error_halted', 'archived'
                            )),
    source_backtest_id      UUID REFERENCES backtest_runs(id),
    promoted_from_bot_id    UUID REFERENCES bot_instances(id), -- Traces exact Paper -> Live graduation

    -- Capital Allocation & Mandatory Risk Guardrails
    allocated_quote_usd     NUMERIC(24, 8) NOT NULL CHECK (allocated_quote_usd > 0),
    max_position_pct        NUMERIC(5, 2) NOT NULL DEFAULT 100.00
                            CHECK (max_position_pct > 0 AND max_position_pct <= 100),
    stop_loss_pct           NUMERIC(6, 3) NOT NULL CHECK (stop_loss_pct > 0 AND stop_loss_pct <= 50),
    take_profit_pct         NUMERIC(6, 3) CHECK (take_profit_pct IS NULL OR take_profit_pct > 0),
    trailing_stop_pct       NUMERIC(6, 3) CHECK (trailing_stop_pct IS NULL OR trailing_stop_pct > 0),
    max_daily_loss_pct      NUMERIC(6, 3) NOT NULL DEFAULT 5.00,
    max_drawdown_pct        NUMERIC(6, 3) NOT NULL DEFAULT 15.00,
    cooldown_candles        INTEGER NOT NULL DEFAULT 2,

    -- Strategy Runtime Config & State
    strategy_params         JSONB NOT NULL DEFAULT '{}'::JSONB,
    runtime_state           JSONB NOT NULL DEFAULT '{}'::JSONB, -- last_candle_ts, high_water_mark_usd, cooldown_until
    pause_reason            TEXT,
    started_at              TIMESTAMPTZ,
    stopped_at              TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    -- Live bots MUST have a linked Exchange Connection
    CONSTRAINT chk_live_requires_exchange_conn CHECK (
        execution_mode <> 'live' OR exchange_connection_id IS NOT NULL
    )
);

CREATE INDEX idx_bots_active_dispatch ON bot_instances(lifecycle_status, exchange_id, symbol, timeframe);
CREATE INDEX idx_bots_user ON bot_instances(user_id, execution_mode);

-- ============================================================================
-- 5. PAPER BALANCES, POSITIONS, IDEMPOTENT ORDERS & BROKER REBATE LEDGER
-- ============================================================================

CREATE TABLE paper_balances (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bot_instance_id     UUID NOT NULL REFERENCES bot_instances(id) ON DELETE CASCADE,
    asset               TEXT NOT NULL,                  -- 'USDT', 'BTC', 'ETH', etc.
    free_amount         NUMERIC(28, 12) NOT NULL DEFAULT 0 CHECK (free_amount >= 0),
    locked_amount       NUMERIC(28, 12) NOT NULL DEFAULT 0 CHECK (locked_amount >= 0),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_paper_bot_asset UNIQUE (bot_instance_id, asset)
);

CREATE TABLE positions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bot_instance_id     UUID NOT NULL REFERENCES bot_instances(id) ON DELETE CASCADE,
    execution_mode      TEXT NOT NULL CHECK (execution_mode IN ('paper', 'live')),
    exchange_id         TEXT NOT NULL,
    symbol              TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open', 'closed')),

    -- Spot Position Accounting
    entry_price_avg     NUMERIC(24, 10) NOT NULL,
    exit_price_avg      NUMERIC(24, 10),
    quantity            NUMERIC(28, 12) NOT NULL CHECK (quantity >= 0),
    cost_quote_usd      NUMERIC(24, 8) NOT NULL,

    -- Dynamic Swing Protection Levels
    stop_loss_price     NUMERIC(24, 10),
    take_profit_price   NUMERIC(24, 10),
    highest_price_seen  NUMERIC(24, 10),                -- Used by Trailing Stop-Loss engine
    exchange_sl_order_id TEXT,                          -- Native exchange stop/OCO order ID (Live failsafe)

    -- Realized Results
    realized_pnl_usd    NUMERIC(24, 8) DEFAULT 0,
    realized_pnl_pct    NUMERIC(10, 4) DEFAULT 0,
    total_fees_usd      NUMERIC(24, 8) NOT NULL DEFAULT 0,
    close_reason        TEXT CHECK (close_reason IN (
                            'signal', 'take_profit', 'stop_loss',
                            'trailing_stop', 'kill_switch', 'manual', 'reconciled_external'
                        )),
    opened_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at           TIMESTAMPTZ
);

CREATE INDEX idx_positions_bot_open ON positions(bot_instance_id, status);
CREATE INDEX idx_positions_user_status ON positions(user_id, execution_mode, status);

CREATE TABLE orders (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bot_instance_id         UUID NOT NULL REFERENCES bot_instances(id) ON DELETE CASCADE,
    position_id             UUID REFERENCES positions(id),
    execution_mode          TEXT NOT NULL CHECK (execution_mode IN ('paper', 'live')),
    exchange_id             TEXT NOT NULL,
    symbol                  TEXT NOT NULL,

    -- Strict Idempotency & Exchange Broker Rebate Attribution
    client_order_id         TEXT NOT NULL UNIQUE,       -- e.g. 'x-BRKR-<bot8>-<ts>-<seq>'
    exchange_order_id       TEXT,
    broker_id_used          TEXT,                       -- Binance Link / Bybit Broker / OKX Tag
    is_broker_tagged        BOOLEAN NOT NULL DEFAULT FALSE,

    -- Order Details
    side                    TEXT NOT NULL CHECK (side IN ('buy', 'sell')),
    order_type              TEXT NOT NULL CHECK (order_type IN ('market', 'limit', 'stop_loss_limit', 'oco')),
    requested_qty           NUMERIC(28, 12) NOT NULL,
    filled_qty              NUMERIC(28, 12) NOT NULL DEFAULT 0,
    requested_price         NUMERIC(24, 10),
    avg_fill_price          NUMERIC(24, 10),
    notional_quote_usd      NUMERIC(24, 8) NOT NULL DEFAULT 0,
    fee_asset               TEXT,
    fee_amount              NUMERIC(28, 12) NOT NULL DEFAULT 0,
    fee_usd                 NUMERIC(24, 8) NOT NULL DEFAULT 0,
    estimated_rebate_usd    NUMERIC(24, 8) NOT NULL DEFAULT 0, -- Internal tracking for Broker Rebate MRR
    slippage_bps            NUMERIC(10, 3),

    status                  TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN (
                                'pending', 'submitted', 'partially_filled',
                                'filled', 'canceled', 'rejected', 'expired'
                            )),
    reject_reason           TEXT,
    raw_exchange_response   JSONB,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_orders_bot_created ON orders(bot_instance_id, created_at DESC);
CREATE INDEX idx_orders_broker_rebate ON orders(exchange_id, is_broker_tagged, created_at DESC)
    WHERE execution_mode = 'live' AND status = 'filled';

-- Equity Curve Snapshots (TimescaleDB Hypertable; intentionally no FK to allow compression)
CREATE TABLE equity_snapshots (
    snapshot_time       TIMESTAMPTZ NOT NULL,
    user_id             UUID NOT NULL,
    bot_instance_id     UUID NOT NULL,
    execution_mode      TEXT NOT NULL CHECK (execution_mode IN ('paper', 'live')),
    total_equity_usd    NUMERIC(24, 8) NOT NULL,
    cash_quote_usd      NUMERIC(24, 8) NOT NULL,
    position_value_usd  NUMERIC(24, 8) NOT NULL DEFAULT 0,
    unrealized_pnl_usd  NUMERIC(24, 8) NOT NULL DEFAULT 0,
    realized_pnl_usd    NUMERIC(24, 8) NOT NULL DEFAULT 0,
    drawdown_pct        NUMERIC(8, 4) NOT NULL DEFAULT 0,

    PRIMARY KEY (bot_instance_id, snapshot_time)
);

SELECT create_hypertable(
    'equity_snapshots',
    by_range('snapshot_time', INTERVAL '14 days'),
    if_not_exists => TRUE
);

ALTER TABLE equity_snapshots SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'bot_instance_id, user_id, execution_mode',
    timescaledb.compress_orderby = 'snapshot_time DESC'
);

SELECT add_compression_policy('equity_snapshots', INTERVAL '30 days', if_not_exists => TRUE);

-- ============================================================================
-- 6. RISK & EXECUTION AUDIT LOGS
-- ============================================================================

CREATE TABLE risk_audit_logs (
    id                  BIGSERIAL PRIMARY KEY,
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bot_instance_id     UUID REFERENCES bot_instances(id) ON DELETE SET NULL,
    event_type          TEXT NOT NULL
                        CHECK (event_type IN (
                            'signal_generated', 'risk_approved', 'risk_rejected',
                            'order_submitted', 'order_filled', 'order_failed',
                            'sl_triggered', 'tp_triggered', 'trailing_updated',
                            'reconcile_mismatch', 'circuit_breaker_tripped',
                            'api_key_verified', 'api_key_rejected', 'bot_promoted_live'
                        )),
    severity            TEXT NOT NULL DEFAULT 'info'
                        CHECK (severity IN ('info', 'warn', 'critical')),
    summary             TEXT NOT NULL,
    payload_json        JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_logs_user_time ON risk_audit_logs(user_id, created_at DESC);
CREATE INDEX idx_audit_logs_bot_time ON risk_audit_logs(bot_instance_id, created_at DESC);

-- ============================================================================
-- 7. MARKET INTELLIGENCE (NEWS, SENTIMENT, FEAR & GREED, FUNDAMENTALS, TVL)
-- ============================================================================

CREATE TABLE news_articles (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    url_hash            TEXT NOT NULL UNIQUE,
    source              TEXT NOT NULL,
    title               TEXT NOT NULL,
    summary             TEXT,
    url                 TEXT NOT NULL,
    published_at        TIMESTAMPTZ NOT NULL,
    sentiment_label     TEXT NOT NULL DEFAULT 'neutral'
                        CHECK (sentiment_label IN ('bullish', 'neutral', 'bearish')),
    sentiment_score     NUMERIC(6, 4) NOT NULL DEFAULT 0,
    mentioned_coins     TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    catalysts           TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    ai_impact_note      TEXT,
    scored_by           TEXT NOT NULL DEFAULT 'lexicon',
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_news_published ON news_articles(published_at DESC);
CREATE INDEX idx_news_sentiment ON news_articles(sentiment_label, published_at DESC);

CREATE TABLE market_sentiment_snapshots (
    captured_at             TIMESTAMPTZ NOT NULL PRIMARY KEY,
    fear_greed_value        INTEGER,
    fear_greed_label        TEXT,
    total_market_cap_usd    NUMERIC(24, 2),
    total_volume_24h_usd    NUMERIC(24, 2),
    btc_dominance_pct       NUMERIC(8, 4),
    eth_dominance_pct       NUMERIC(8, 4),
    market_cap_change_24h   NUMERIC(8, 4),
    total_defi_tvl_usd      NUMERIC(24, 2),
    news_sentiment_score    NUMERIC(6, 4) NOT NULL DEFAULT 0,
    news_sentiment_label    TEXT NOT NULL DEFAULT 'neutral',
    top_chains_json         JSONB NOT NULL DEFAULT '[]'::JSONB,
    fng_history_json        JSONB NOT NULL DEFAULT '[]'::JSONB,
    ai_market_brief         TEXT,
    ai_brief_json           JSONB NOT NULL DEFAULT '{}'::JSONB
);

SELECT create_hypertable(
    'market_sentiment_snapshots',
    by_range('captured_at', INTERVAL '30 days'),
    if_not_exists => TRUE
);

CREATE TABLE coin_fundamentals (
    symbol                  TEXT PRIMARY KEY,
    coingecko_id            TEXT NOT NULL,
    name                    TEXT NOT NULL,
    price_usd               NUMERIC(24, 10) NOT NULL DEFAULT 0,
    market_cap_usd          NUMERIC(24, 2),
    fdv_usd                 NUMERIC(24, 2),
    mc_fdv_ratio            NUMERIC(8, 4),
    volume_24h_usd          NUMERIC(24, 2),
    circulating_supply      NUMERIC(28, 4),
    max_supply              NUMERIC(28, 4),
    price_change_24h_pct    NUMERIC(10, 4),
    price_change_7d_pct     NUMERIC(10, 4),
    ath_usd                 NUMERIC(24, 10),
    ath_change_pct          NUMERIC(10, 4),
    chain_tvl_usd           NUMERIC(24, 2),
    news_sentiment_score    NUMERIC(6, 4) NOT NULL DEFAULT 0,
    news_mentions_24h       INTEGER NOT NULL DEFAULT 0,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
