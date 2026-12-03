"""Run a live Screener + 3-Template Swing Backtest benchmark on real Binance OHLCV data."""

from __future__ import annotations

import asyncio
import httpx


async def main() -> None:
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=30.0) as api:
        # 1. Check Next.js frontend container reachability
        async with httpx.AsyncClient(timeout=10.0) as web:
            web_resp = await web.get("http://web:3000")
            print(f"WEB_STATUS: {web_resp.status_code}")
            assert web_resp.status_code == 200

        # 2. Authenticate as Owner
        login = await api.post(
            "/api/v1/auth/login",
            json={"email": "owner@localhost.dev", "password": "OwnerPass123!"},
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # 3. Inspect live 4h Swing Screener
        screener = (await api.get("/api/v1/analytics/screener?timeframe=4h")).json()
        print("\n=== LIVE 4H SWING SCREENER (BINANCE SPOT) ===")
        for row in screener[:8]:
            print(
                f"{row['symbol']:10s} | px={row['close_price']:10.4f} | "
                f"regime={str(row['trend_regime']):9s} | RSI={row['rsi_14']:5.1f} | "
                f"ADX={row['adx_14']:5.1f} | Score={row['swing_score']:5.1f}"
            )

        # 4. Run real-market backtest across all 3 Spot Swing templates on BTC/USDT & SOL/USDT
        strats = (await api.get("/api/v1/strategies", headers=headers)).json()
        print("\n=== REAL-MARKET BACKTEST BENCHMARK (500 x 4h Candles, Fee 10bps + Slip 5bps) ===")
        for sym in ("BTC/USDT", "ETH/USDT", "SOL/USDT"):
            for s in strats:
                resp = await api.post(
                    "/api/v1/backtests",
                    headers=headers,
                    json={
                        "strategy_id": s["id"],
                        "exchange_id": "binance",
                        "symbol": sym,
                        "timeframe": "4h",
                        "candle_limit": 500,
                        "initial_capital_usd": 1000.0,
                        "fee_bps": 10.0,
                        "slippage_bps": 5.0,
                        "stop_loss_pct": 5.0,
                        "take_profit_pct": 12.0,
                        "trailing_stop_pct": 4.0,
                    },
                )
                assert resp.status_code == 201, resp.text
                r = resp.json()
                print(
                    f"{sym:9s} | {s['slug']:27s} | Ret={r['total_return_pct']:+7.2f}% | "
                    f"DD=-{r['max_drawdown_pct']:5.2f}% | WR={r['win_rate_pct']:5.1f}% | "
                    f"PF={r['profit_factor']:5.2f} | Trades={r['total_trades']}"
                )


if __name__ == "__main__":
    asyncio.run(main())
