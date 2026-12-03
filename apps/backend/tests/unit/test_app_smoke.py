from __future__ import annotations

from app.main import app
from app.workers import engine_runner, ingestor_runner


def test_fastapi_app_openapi_and_workers_import_cleanly() -> None:
    schema = app.openapi()
    paths = set(schema["paths"].keys())

    assert "/health" in paths
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/exchanges" in paths
    assert "/api/v1/market/candles" in paths
    assert "/api/v1/analytics/screener" in paths
    assert "/api/v1/strategies" in paths
    assert "/api/v1/backtests" in paths
    assert "/api/v1/bots" in paths
    assert "/api/v1/bots/{bot_id}/promote-live" in paths
    assert "/api/v1/billing/broker-rebates/summary" in paths
    assert "/api/v1/intelligence/overview" in paths
    assert "/api/v1/intelligence/news" in paths
    assert "/api/v1/intelligence/fundamentals" in paths
    assert "/api/v1/intelligence/onchain-whales" in paths
    assert "/api/v1/intelligence/deep-dive" in paths
    assert "/api/v1/webhooks" in paths
    assert "/api/v1/webhooks/tradingview/{webhook_key}" in paths
    assert callable(ingestor_runner.main)
    assert callable(engine_runner.main)
