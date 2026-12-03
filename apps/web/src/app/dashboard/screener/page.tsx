"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { FlaskConical, RefreshCw, TrendingUp } from "lucide-react";
import { apiFetch, type ScreenerRow } from "@/lib/api";

export default function ScreenerPage() {
  const [exchange, setExchange] = useState<string>("");
  const [timeframe, setTimeframe] = useState<"15m" | "1h" | "4h" | "1d">("4h");
  const [regime, setRegime] = useState<string>("");
  const [rows, setRows] = useState<ScreenerRow[]>([]);
  const [loading, setLoading] = useState(false);

  const loadScreener = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ timeframe });
      if (exchange) qs.set("exchange_id", exchange);
      if (regime) qs.set("trend_regime", regime);
      const data = await apiFetch<ScreenerRow[]>(`/api/v1/analytics/screener?${qs.toString()}`);
      setRows(data);
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [exchange, timeframe, regime]);

  useEffect(() => {
    void loadScreener();
  }, [loadScreener]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
            Multi-Exchange Swing Screener
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Real-time Trend Regime, RSI(14), ADX(14), Volume Expansion &amp; composite 0–100 Swing Score
          </p>
        </div>

        <button
          onClick={() => void loadScreener()}
          disabled={loading}
          className="pill-btn-dark rounded-full text-xs"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh Screener
        </button>
      </div>

      {/* Filter Bar */}
      <div className="surface-card flex flex-wrap items-center gap-3 p-4">
        <select
          value={exchange}
          onChange={(e) => setExchange(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
        >
          <option value="">All Exchanges (Binance, Bybit, OKX)</option>
          <option value="binance">Binance Spot</option>
          <option value="bybit">Bybit Spot</option>
          <option value="okx">OKX Spot</option>
        </select>

        <div className="flex rounded-xl border border-slate-200 bg-slate-50 p-1 text-xs dark:border-slate-700 dark:bg-slate-900">
          {(["15m", "1h", "4h", "1d"] as const).map((tf) => (
            <button
              key={tf}
              onClick={() => setTimeframe(tf)}
              className={`rounded-lg px-3 py-1 font-semibold transition ${
                timeframe === tf
                  ? "bg-[#181C25] text-white dark:bg-indigo-500"
                  : "text-slate-500 hover:text-[#181C25] dark:text-slate-400"
              }`}
            >
              {tf}
            </button>
          ))}
        </div>

        <select
          value={regime}
          onChange={(e) => setRegime(e.target.value)}
          className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
        >
          <option value="">All Regimes</option>
          <option value="uptrend">Uptrend</option>
          <option value="ranging">Ranging</option>
          <option value="downtrend">Downtrend</option>
        </select>
      </div>

      {/* Screener Table */}
      <div className="surface-card overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-slate-100 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:border-slate-800 dark:bg-slate-900/60">
            <tr>
              <th className="px-5 py-3.5">Spot Pair</th>
              <th className="px-4 py-3.5">Exchange</th>
              <th className="px-4 py-3.5 text-right">Last Price</th>
              <th className="px-4 py-3.5">Trend Regime</th>
              <th className="px-4 py-3.5 text-right">RSI(14)</th>
              <th className="px-4 py-3.5 text-right">ADX(14)</th>
              <th className="px-4 py-3.5 text-right">Vol Ratio</th>
              <th className="px-4 py-3.5">Swing Score</th>
              <th className="px-5 py-3.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
            {rows.length === 0 ? (
              <tr>
                <td colSpan={9} className="px-5 py-10 text-center text-sm text-slate-400">
                  No screener rows match the current filter.
                </td>
              </tr>
            ) : (
              rows.map((r) => (
                <tr
                  key={`${r.exchange_id}-${r.symbol}-${r.timeframe}`}
                  className="transition hover:bg-slate-50/80 dark:hover:bg-slate-800/40"
                >
                  <td className="px-5 py-3.5 font-semibold text-[#181C25] dark:text-white">
                    {r.symbol}
                  </td>
                  <td className="px-4 py-3.5">
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium uppercase text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                      {r.exchange_id}
                    </span>
                  </td>
                  <td className="px-4 py-3.5 text-right font-mono font-medium text-[#181C25] dark:text-slate-100">
                    ${r.close_price.toLocaleString(undefined, { maximumFractionDigits: 4 })}
                  </td>
                  <td className="px-4 py-3.5">
                    <span
                      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        r.trend_regime === "uptrend"
                          ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                          : r.trend_regime === "downtrend"
                          ? "bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300"
                          : "bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300"
                      }`}
                    >
                      {r.trend_regime || "n/a"}
                    </span>
                  </td>
                  <td className="px-4 py-3.5 text-right font-mono text-slate-600 dark:text-slate-300">
                    {r.rsi_14 != null ? r.rsi_14.toFixed(1) : "-"}
                  </td>
                  <td className="px-4 py-3.5 text-right font-mono text-slate-600 dark:text-slate-300">
                    {r.adx_14 != null ? r.adx_14.toFixed(1) : "-"}
                  </td>
                  <td className="px-4 py-3.5 text-right font-mono text-slate-600 dark:text-slate-300">
                    {r.volume_ratio_20 != null ? `${r.volume_ratio_20.toFixed(2)}x` : "-"}
                  </td>
                  <td className="px-4 py-3.5">
                    <div className="flex items-center gap-2.5">
                      <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-[#7BC0F8] to-[#747DF5]"
                          style={{ width: `${Math.min(100, Math.max(0, r.swing_score))}%` }}
                        />
                      </div>
                      <span className="font-mono text-xs font-bold text-[#181C25] dark:text-white">
                        {r.swing_score.toFixed(0)}
                      </span>
                    </div>
                  </td>
                  <td className="px-5 py-3.5 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <Link
                        href={`/dashboard/markets?symbol=${encodeURIComponent(r.symbol)}&exchange=${r.exchange_id}&tf=${r.timeframe}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:border-indigo-300 hover:text-indigo-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                      >
                        <TrendingUp className="h-3.5 w-3.5" /> Chart
                      </Link>
                      <Link
                        href={`/dashboard/backtest?symbol=${encodeURIComponent(r.symbol)}&exchange=${r.exchange_id}&tf=${r.timeframe}`}
                        className="inline-flex items-center gap-1 rounded-lg bg-[#EEF0FF] px-2.5 py-1 text-xs font-semibold text-[#4F56D9] hover:bg-indigo-100 dark:bg-indigo-500/20 dark:text-indigo-300"
                      >
                        <FlaskConical className="h-3.5 w-3.5" /> Test
                      </Link>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
