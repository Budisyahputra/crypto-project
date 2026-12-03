-- ============================================================================
-- Migration 002: Market Intelligence (News, Sentiment, Fear & Greed, Fundamentals, On-Chain TVL)
-- Safe to run idempotently on an existing TimescaleDB instance.
-- ============================================================================

CREATE TABLE IF NOT EXISTS news_articles (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    url_hash            TEXT NOT NULL UNIQUE,
    source              TEXT NOT NULL,              -- 'CoinDesk', 'Cointelegraph', 'Decrypt'
    title               TEXT NOT NULL,
    summary             TEXT,
    url                 TEXT NOT NULL,
    published_at        TIMESTAMPTZ NOT NULL,
    sentiment_label     TEXT NOT NULL DEFAULT 'neutral'
                        CHECK (sentiment_label IN ('bullish', 'neutral', 'bearish')),
    sentiment_score     NUMERIC(6, 4) NOT NULL DEFAULT 0,   -- -1.0000 to +1.0000
    mentioned_coins     TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    catalysts           TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_news_published ON news_articles(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_news_sentiment ON news_articles(sentiment_label, published_at DESC);

CREATE TABLE IF NOT EXISTS market_sentiment_snapshots (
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
    ai_market_brief         TEXT
);

SELECT create_hypertable(
    'market_sentiment_snapshots',
    by_range('captured_at', INTERVAL '30 days'),
    if_not_exists => TRUE
);

CREATE TABLE IF NOT EXISTS coin_fundamentals (
    symbol                  TEXT PRIMARY KEY,       -- 'BTC', 'ETH', 'SOL', ...
    coingecko_id            TEXT NOT NULL,
    name                    TEXT NOT NULL,
    price_usd               NUMERIC(24, 10) NOT NULL DEFAULT 0,
    market_cap_usd          NUMERIC(24, 2),
    fdv_usd                 NUMERIC(24, 2),
    mc_fdv_ratio            NUMERIC(8, 4),          -- Lower ratio = higher future token unlock dilution risk
    volume_24h_usd          NUMERIC(24, 2),
    circulating_supply      NUMERIC(28, 4),
    max_supply              NUMERIC(28, 4),
    price_change_24h_pct    NUMERIC(10, 4),
    price_change_7d_pct     NUMERIC(10, 4),
    ath_usd                 NUMERIC(24, 10),
    ath_change_pct          NUMERIC(10, 4),
    chain_tvl_usd           NUMERIC(24, 2),         -- DeFiLlama chain TVL for L1 networks
    news_sentiment_score    NUMERIC(6, 4) NOT NULL DEFAULT 0,
    news_mentions_24h       INTEGER NOT NULL DEFAULT 0,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
