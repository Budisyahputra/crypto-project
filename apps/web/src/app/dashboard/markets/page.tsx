"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { FlaskConical, RefreshCw } from "lucide-react";
import { apiFetch, type CandlePoint, type ScreenerRow } from "@/lib/api";
import { SwingCandleChart } from "@/components/charts/SwingCandleChart";

const SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT", "AVAX/USDT", "LINK/USDT", "SUI/USDT"];

function MarketsContent() {
  const params = useSearchParams();
  const [exchangeId, setExchangeId] = useState<"binance" | "bybit" | "okx">(
    (params.get("exchange") as "binance" | "bybit" | "okx") || "binance"
  );
  const [symbol, setSymbol] = useState(params.get("symbol") || "BTC/USDT");
  const [timeframe, setTimeframe] = useState<"15m" | "1h" | "4h" | "1d">(
    (params.get("tf") as "15m" | "1h" | "4h" | "1d") || "4h"
  );
  const [candles, setCandles] = useState<CandlePoint[]>([]);
  const [watchlist, setWatchlist] = useState<ScreenerRow[]>([]);
  const [loading, setLoading] = useState(false);

  const loadCandles = useCallback(async () => {
    setLoading(true);
    try {
      const [cResp, sResp] = await Promise.all([
        apiFetch<{ candles: CandlePoint[] }>(
          `/api/v1/market/candles?exchange_id=${exchangeId}&symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}&limit=280`
        ),
        apiFetch<ScreenerRow[]>(`/api/v1/analytics/screener?timeframe=${timeframe}`),
      ]);
      setCandles(cResp.candles);
      setWatchlist(sResp);
    } catch {
      setCandles([]);
    } finally {
      setLoading(false);
    }
  }, [exchangeId, symbol, timeframe]);

  useEffect(() => {
    void loadCandles();
  }, [loadCandles]);

  const latest = candles[candles.length - 1];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
            Market &amp; Swing Charts
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Interactive TradingView Lightweight Charts with EMA 20/50/200 &amp; multi-timeframe analysis
          </p>
        </div>

        <Link
          href={`/dashboard/backtest?symbol=${encodeURIComponent(symbol)}&exchange=${exchangeId}&tf=${timeframe}`}
          className="pill-btn-dark rounded-full text-xs"
        >
          <FlaskConical className="h-3.5 w-3.5" /> Backtest {symbol}
        </Link>
      </div>

      {/* Filter Toolbar */}
      <div className="surface-card flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={exchangeId}
            onChange={(e) => setExchangeId(e.target.value as "binance" | "bybit" | "okx")}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
          >
            <option value="binance">Binance Spot</option>
            <option value="bybit">Bybit Spot</option>
            <option value="okx">OKX Spot</option>
          </select>

          <select
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-semibold text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
          >
            {SYMBOLS.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <div className="flex rounded-xl border border-slate-200 bg-slate-50 p-1 text-xs dark:border-slate-700 dark:bg-slate-900">
            {(["15m", "1h", "4h", "1d"] as const).map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                className={`rounded-lg px-3 py-1 font-semibold transition ${
                  timeframe === tf
                    ? "bg-[#181C25] text-white dark:bg-indigo-500"
                    : "text-slate-500 hover:text-[#181C25] dark:text-slate-400 dark:hover:text-white"
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs">
          {latest && (
            <>
              <div>
                <span className="text-slate-400">Close: </span>
                <span className="font-mono font-bold text-[#181C25] dark:text-white">
                  ${latest.close.toLocaleString(undefined, { maximumFractionDigits: 4 })}
                </span>
              </div>
              <div>
                <span className="text-slate-400">RSI(14): </span>
                <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                  {latest.rsi_14?.toFixed(1) ?? "-"}
                </span>
              </div>
              <div>
                <span className="text-slate-400">ATR(14): </span>
                <span className="font-mono text-slate-600 dark:text-slate-300">
                  {latest.atr_14?.toFixed(2) ?? "-"}
                </span>
              </div>
            </>
          )}
          <button
            onClick={() => void loadCandles()}
            className="pill-btn-light rounded-xl px-3 py-1.5 text-xs"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
          </button>
        </div>
      </div>

      {/* Chart + Live Watchlist Split */}
      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-9">
          <SwingCandleChart candles={candles} height={580} />
        </div>

        <div className="surface-card p-4 lg:col-span-3">
          <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Spot Watchlist ({timeframe})
          </h2>
          <div className="space-y-1.5">
            {SYMBOLS.map((sym) => {
              const row = watchlist.find((w) => w.symbol === sym);
              const active = sym === symbol;
              return (
                <button
                  key={sym}
                  onClick={() => setSymbol(sym)}
                  className={`flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-left transition ${
                    active
                      ? "bg-[#EEF0FF] ring-1 ring-indigo-200 dark:bg-indigo-500/20 dark:ring-indigo-500/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/60"
                  }`}
                >
                  <div>
                    <div className="text-xs font-bold text-[#181C25] dark:text-white">{sym}</div>
                    <div className="text-[11px] uppercase text-slate-400">
                      {row?.trend_regime || "spot"} · RSI {row?.rsi_14?.toFixed(0) ?? "-"}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-mono text-xs font-semibold text-[#181C25] dark:text-slate-100">
                      {row ? `$${row.close_price.toLocaleString(undefined, { maximumFractionDigits: 3 })}` : "-"}
                    </div>
                    <div className="text-[10px] font-semibold text-indigo-600 dark:text-indigo-400">
                      Score {row?.swing_score?.toFixed(0) ?? "-"}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function MarketsPage() {
  return (
    <Suspense fallback={<div className="surface-card p-8 text-center text-sm text-slate-400">Loading chart workspace...</div>}>
      <MarketsContent />
    </Suspense>
  );
}
