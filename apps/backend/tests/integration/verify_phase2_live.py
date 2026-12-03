"""Live End-to-End Phase 2 Verification:
1. Gemini 3.5 Flash-Lite batch news sentiment & Gemini 4 Hydrogen Swing Brief + BTC Deep-Dive
2. On-Chain Whales, Stablecoin 7d Flows, DEX Vol, Derivatives OI & Spot Orderbook Imbalance
3. Downtrend-optimized 4-strategy real-market backtest benchmark
4. TradingView Alert Webhook -> 7-Gate Risk Guard -> Paper Execution (BUY + SELL + 401 bad secret)
"""

from __future__ import annotations

import asyncio
import httpx


async def main() -> None:
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", timeout=90.0) as api:
        # Authenticate as Owner
        login = await api.post(
            "/api/v1/auth/login",
            json={"email": "owner@localhost.dev", "password": "OwnerPass123!"},
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # 1. Trigger Live Intelligence Refresh (Gemini Structured Output + On-Chain Whales)
        print("=== 1. GEMINI AI + LIVE INTELLIGENCE REFRESH ===")
        ref = await api.post("/api/v1/intelligence/refresh", headers=headers)
        assert ref.status_code == 200, ref.text
        print("Refresh Summary:", ref.json())

        ov = (await api.get("/api/v1/intelligence/overview")).json()
        sb = ov.get("ai_brief_structured") or {}
        print("AI Brief Model:", sb.get("model_used"))
        print("AI Brief Headline:", sb.get("headline"))
        print("AI Regime Verdict:", sb.get("regime_verdict"))
        print("AI News Scored Count:", (ov.get("sentiment_breakdown") or {}).get("ai_scored"))

        # Test Per-Coin Gemini 4 Hydrogen Deep-Dive Report for BTC
        dd = await api.post(
            "/api/v1/intelligence/deep-dive",
            headers=headers,
            json={"symbol": "BTC", "exchange_id": "binance", "force_refresh": True},
        )
        assert dd.status_code == 200, dd.text
        dd_data = dd.json()
        print(
            "BTC Deep-Dive:",
            dd_data["model_used"],
            "| bias=", dd_data["overall_bias"],
            "| conviction=", dd_data["conviction_score"],
            "| headline=", dd_data["report"]["headline"],
        )

        # 2. Verify On-Chain Whale, Stablecoin Flow, Derivatives OI & Orderbook Imbalance
        print("\n=== 2. ON-CHAIN WHALES, STABLECOINS & DERIVATIVES ===")
        wh = (await api.get("/api/v1/intelligence/onchain-whales")).json()
        print(
            f"Stablecoins: ${wh['total_stablecoin_mcap_usd']:,.0f} (7d: {wh['stablecoin_7d_change_pct']:+.2f}%) | "
            f"DEX 24h: ${wh['dex_volume_24h_usd']:,.0f} | "
            f"Deriv OI: {wh['deriv_open_interest_btc']:,.0f} BTC | "
            f"BTC Mempool: {wh['btc_mempool_fastest_sat']} sat/vB"
        )
        print("Orderbook Whales scanned:", len(wh.get("orderbook_whales", [])))
        for ob in (wh.get("orderbook_whales") or [])[:4]:
            print(
                f"  {ob['symbol']:10s} | imbalance={ob['imbalance_pct']:+6.2f}% ({ob['pressure']}) | "
                f"BidWall=${ob['largest_bid_wall']['price']} | AskWall=${ob['largest_ask_wall']['price']}"
            )

        # 3. 4-Strategy Real-Market Backtest Benchmark (Including Downtrend Bounce & Macro Filter)
        print("\n=== 3. 4-STRATEGY REAL-MARKET BACKTEST BENCHMARK (BTC/ETH/SOL 4h) ===")
        strats = (await api.get("/api/v1/strategies", headers=headers)).json()
        print("Seeded templates:", [s["slug"] for s in strats])
        assert len(strats) >= 4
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
                    f"  {sym:9s} | {s['slug']:29s} | Ret={r['total_return_pct']:+7.2f}% | "
                    f"DD=-{r['max_drawdown_pct']:5.2f}% | WR={r['win_rate_pct']:5.1f}% | "
                    f"PF={r['profit_factor']:5.2f} | Trades={r['total_trades']}"
                )

        # 4. TradingView Alert Webhook End-to-End Test
        print("\n=== 4. TRADINGVIEW ALERT WEBHOOK EXECUTOR TEST ===")
        bot_resp = await api.post(
            "/api/v1/bots",
            headers=headers,
            json={
                "name": "TV Webhook Smoke Bot",
                "strategy_id": strats[0]["id"],
                "exchange_id": "binance",
                "symbol": "BTC/USDT",
                "timeframe": "4h",
                "allocated_quote_usd": 1000.0,
                "stop_loss_pct": 5.0,
                "take_profit_pct": 10.0,
                "trailing_stop_pct": 3.0,
                "auto_start": True,
            },
        )
        assert bot_resp.status_code == 201, bot_resp.text
        bot_id = bot_resp.json()["id"]

        wh_resp = await api.post(
            "/api/v1/webhooks",
            headers=headers,
            json={"bot_instance_id": bot_id, "label": "TV Pine Smoke"},
        )
        assert wh_resp.status_code == 201, wh_resp.text
        wh_data = wh_resp.json()
        wh_path = wh_data["webhook_path"]
        secret = wh_data["secret_token"]

        # Bad secret MUST be 401
        bad = await api.post(wh_path, json={"secret": "wrong", "action": "buy", "symbol": "BTC/USDT"})
        assert bad.status_code == 401

        # Valid BUY alert -> 7-Gate Risk Guard -> Paper Fill
        buy_res = await api.post(
            wh_path,
            json={"secret": secret, "action": "buy", "symbol": "BTC/USDT", "comment": "TV Bounce Buy"},
        )
        assert buy_res.status_code == 200, buy_res.text
        print("TV BUY Result:", buy_res.json())
        assert buy_res.json()["status"] == "executed"

        # Valid SELL alert -> 7-Gate Risk Guard -> Paper Exit
        sell_res = await api.post(
            wh_path,
            json={"secret": secret, "action": "sell", "symbol": "BTC/USDT", "comment": "TV Bounce TP"},
        )
        assert sell_res.status_code == 200, sell_res.text
        print("TV SELL Result:", sell_res.json())
        assert sell_res.json()["status"] == "executed"

        # Cleanup smoke-test webhook & bot
        await api.delete(f"/api/v1/webhooks/{wh_data['id']}", headers=headers)
        await api.post(f"/api/v1/bots/{bot_id}/archive", headers=headers)

        print("\nALL PHASE 2 LIVE VERIFICATION CHECKS PASSED!")


if __name__ == "__main__":
    asyncio.run(main())
