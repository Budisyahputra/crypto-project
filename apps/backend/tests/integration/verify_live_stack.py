"""End-to-end live stack smoke test (run inside `api` container against TimescaleDB & Redis)."""

from __future__ import annotations

import asyncio
import sys

import httpx
from sqlalchemy import text

from app.core.db import get_session_factory


async def verify() -> None:
    # 1. Verify TimescaleDB tables & hypertables
    session_factory = get_session_factory()
    async with session_factory() as db:
        tables = (
            await db.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public' ORDER BY table_name"
                )
            )
        ).scalars().all()
        hypertables = (
            await db.execute(
                text("SELECT hypertable_name FROM timescaledb_information.hypertables ORDER BY 1")
            )
        ).scalars().all()
        caggs = (
            await db.execute(
                text("SELECT view_name FROM timescaledb_information.continuous_aggregates")
            )
        ).scalars().all()

    print(f"Tables ({len(tables)}): {tables}")
    print(f"Hypertables ({len(hypertables)}): {hypertables}")
    print(f"Continuous Aggregates ({len(caggs)}): {caggs}")

    assert len(tables) >= 16, f"Expected >= 16 tables, got {len(tables)}"
    assert set(hypertables) == {"equity_snapshots", "ohlcv_candles", "screener_snapshots"}
    assert "ohlcv_4h_cagg" in caggs

    # 2. Verify live FastAPI endpoints
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=10.0) as client:
        health = (await client.get("/health")).json()
        print("Health:", health)
        assert health["status"] == "ok" and health["db"] is True and health["redis"] is True

        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "owner@localhost.dev", "password": "OwnerPass123!"},
        )
        assert login_resp.status_code == 200, login_resp.text
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        strats = (await client.get("/api/v1/strategies", headers=headers)).json()
        print("Seeded Strategies:", [s["slug"] for s in strats])
        assert len(strats) == 3

        plans = (await client.get("/api/v1/billing/plans")).json()
        print("SaaS Plans:", [p["id"] for p in plans])
        assert {p["id"] for p in plans} == {"free", "pro", "expert"}

        # Create + archive a smoke-test Paper Bot
        bot_resp = await client.post(
            "/api/v1/bots",
            headers=headers,
            json={
                "name": "Smoke Test Swing Bot",
                "strategy_id": strats[0]["id"],
                "exchange_id": "binance",
                "symbol": "BTC/USDT",
                "timeframe": "4h",
                "allocated_quote_usd": 1000,
                "stop_loss_pct": 5.0,
                "take_profit_pct": 12.0,
                "trailing_stop_pct": 4.0,
                "auto_start": False,
            },
        )
        assert bot_resp.status_code == 201, bot_resp.text
        bot_id = bot_resp.json()["id"]
        print("Created Paper Bot:", bot_id)

        arch_resp = await client.post(f"/api/v1/bots/{bot_id}/archive", headers=headers)
        assert arch_resp.status_code == 200

    print("ALL END-TO-END LIVE STACK CHECKS PASSED!")


if __name__ == "__main__":
    try:
        asyncio.run(verify())
    except Exception as exc:
        print(f"VERIFICATION FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
