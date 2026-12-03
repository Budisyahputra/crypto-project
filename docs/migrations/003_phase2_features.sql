-- ============================================================================
-- Migration 003: Phase 2 Features
--   1. Gemini AI Structured Brief & Per-Coin Deep-Dive Reports
--   2. On-Chain Whale, Stablecoin Net Flows, Derivatives OI & Orderbook Imbalance
--   3. TradingView Alert Webhook Endpoints
--   4. Expanded strategy_type CHECK for Downtrend Mean-Reversion Oversold Swing
-- ============================================================================

-- 1. Allow 'mean_reversion_oversold_swing' strategy template
ALTER TABLE strategy_definitions
    DROP CONSTRAINT IF EXISTS strategy_definitions_strategy_type_check;

ALTER TABLE strategy_definitions
    ADD CONSTRAINT strategy_definitions_strategy_type_check
    CHECK (strategy_type IN (
        'ema_pullback_swing',
        'breakout_atr_swing',
        'smart_dca_spot',
        'mean_reversion_oversold_swing',
        'rsi_mean_reversion',
        'custom_rule'
    ));

-- 2. Extend market_sentiment_snapshots for structured Gemini AI Swing Brief
ALTER TABLE market_sentiment_snapshots
    ADD COLUMN IF NOT EXISTS ai_brief_json JSONB NOT NULL DEFAULT '{}'::JSONB;

-- 3. Extend news_articles for Gemini AI reasoning note & scoring engine flag
ALTER TABLE news_articles
    ADD COLUMN IF NOT EXISTS ai_impact_note TEXT,
    ADD COLUMN IF NOT EXISTS scored_by TEXT NOT NULL DEFAULT 'lexicon';

-- 4. Per-Coin Gemini Structured Deep-Dive Research Cache
CREATE TABLE IF NOT EXISTS ai_coin_reports (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    symbol              TEXT NOT NULL,
    exchange_id         TEXT NOT NULL DEFAULT 'binance',
    model_used          TEXT NOT NULL,
    overall_bias        TEXT NOT NULL CHECK (overall_bias IN ('bullish', 'neutral', 'bearish', 'cautious_accumulation')),
    conviction_score    INTEGER NOT NULL CHECK (conviction_score >= 0 AND conviction_score <= 100),
    report_json         JSONB NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_coin_reports_symbol_time
    ON ai_coin_reports(symbol, created_at DESC);

-- 5. On-Chain Whale, Stablecoin Flows, Derivatives OI & Orderbook Imbalance (Hypertable)
CREATE TABLE IF NOT EXISTS onchain_whale_snapshots (
    captured_at                 TIMESTAMPTZ NOT NULL PRIMARY KEY,
    total_stablecoin_mcap_usd   NUMERIC(24, 2),
    stablecoin_7d_change_usd    NUMERIC(24, 2),
    stablecoin_7d_change_pct    NUMERIC(10, 4),
    dex_volume_24h_usd          NUMERIC(24, 2),
    dex_volume_change_7d_pct    NUMERIC(10, 4),
    deriv_open_interest_btc     NUMERIC(24, 4),
    deriv_volume_24h_btc        NUMERIC(24, 4),
    btc_mempool_fastest_sat     INTEGER,
    btc_mempool_hour_sat        INTEGER,
    top_stablecoins_json        JSONB NOT NULL DEFAULT '[]'::JSONB,
    top_deriv_venues_json       JSONB NOT NULL DEFAULT '[]'::JSONB,
    orderbook_whales_json       JSONB NOT NULL DEFAULT '[]'::JSONB
);

SELECT create_hypertable(
    'onchain_whale_snapshots',
    by_range('captured_at', INTERVAL '30 days'),
    if_not_exists => TRUE
);

-- 6. TradingView Alert Webhook Endpoints (Per Bot, Secret-Verified)
CREATE TABLE IF NOT EXISTS webhook_endpoints (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    bot_instance_id     UUID NOT NULL REFERENCES bot_instances(id) ON DELETE CASCADE,
    label               TEXT NOT NULL,
    webhook_key         TEXT NOT NULL UNIQUE,           -- URL path token
    secret_token        TEXT NOT NULL,                  -- JSON payload secret verified via HMAC compare
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    trigger_count       INTEGER NOT NULL DEFAULT 0,
    last_triggered_at   TIMESTAMPTZ,
    last_payload_json   JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_webhooks_user ON webhook_endpoints(user_id);
CREATE INDEX IF NOT EXISTS idx_webhooks_bot ON webhook_endpoints(bot_instance_id);
