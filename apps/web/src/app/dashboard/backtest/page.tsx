"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { FlaskConical, Play, Rocket } from "lucide-react";
import { apiFetch, type BacktestResult, type CandlePoint } from "@/lib/api";
import { useApp } from "@/components/providers/AppProviders";
import { SwingCandleChart } from "@/components/charts/SwingCandleChart";

const SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT", "AVAX/USDT", "LINK/USDT", "SUI/USDT"];

function BacktestContent() {
  const router = useRouter();
  const params = useSearchParams();
  const { strategies, refreshWorkspace } = useApp();

  const [strategyId, setStrategyId] = useState<string>("");
  const [exchangeId, setExchangeId] = useState<"binance" | "bybit" | "okx">(
    (params.get("exchange") as "binance" | "bybit" | "okx") || "binance"
  );
  const [symbol, setSymbol] = useState(params.get("symbol") || "BTC/USDT");
  const [timeframe, setTimeframe] = useState<"15m" | "1h" | "4h" | "1d">(
    (params.get("tf") as "15m" | "1h" | "4h" | "1d") || "4h"
  );
  const [capital, setCapital] = useState(1000);
  const [stopLossPct, setStopLossPct] = useState(5.0);
  const [takeProfitPct, setTakeProfitPct] = useState(12.0);
  const [trailingStopPct, setTrailingStopPct] = useState(4.0);
  const [running, setRunning] = useState(false);
  const [deploying, setDeploying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [candles, setCandles] = useState<CandlePoint[]>([]);

  useEffect(() => {
    if (!strategyId && strategies.length > 0) {
      setStrategyId(strategies[0].id);
    }
  }, [strategies, strategyId]);

  const activeTemplate = strategies.find((s) => s.id === strategyId);

  const handleRunBacktest = async () => {
    if (!strategyId) return;
    setRunning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<BacktestResult>("/api/v1/backtests", {
        method: "POST",
        body: JSON.stringify({
          strategy_id: strategyId,
          exchange_id: exchangeId,
          symbol,
          timeframe,
          candle_limit: 500,
          initial_capital_usd: capital,
          fee_bps: 10,
          slippage_bps: 5,
          stop_loss_pct: stopLossPct,
          take_profit_pct: takeProfitPct,
          trailing_stop_pct: trailingStopPct,
        }),
      });
      setResult(res);
      const candleResp = await apiFetch<{ candles: CandlePoint[] }>(
        `/api/v1/market/candles?exchange_id=${exchangeId}&symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}&limit=450`
      );
      setCandles(candleResp.candles);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backtest failed");
    } finally {
      setRunning(false);
    }
  };

  const handleDeployPaper = async () => {
    if (!result) return;
    setDeploying(true);
    setError(null);
    try {
      await apiFetch("/api/v1/bots", {
        method: "POST",
        body: JSON.stringify({
          name: `${activeTemplate?.name || "Swing Bot"} — ${symbol} (${timeframe})`,
          strategy_id: strategyId,
          exchange_id: exchangeId,
          symbol,
          timeframe,
          source_backtest_id: result.id,
          allocated_quote_usd: capital,
          stop_loss_pct: stopLossPct,
          take_profit_pct: takeProfitPct,
          trailing_stop_pct: trailingStopPct,
          max_daily_loss_pct: 5.0,
          max_drawdown_pct: 15.0,
          auto_start: true,
        }),
      });
      await refreshWorkspace();
      setNotice("Paper Trading bot deployed! Opening Bots workspace...");
      setTimeout(() => router.push("/dashboard/bots"), 800);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to deploy Paper Bot");
    } finally {
      setDeploying(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
          Backtest Studio
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Deterministic event-driven Spot Swing simulation (10 bps fee + 5 bps slippage, zero look-ahead bias)
        </p>
      </div>

      {/* Config Surface */}
      <div className="surface-card space-y-4 p-6">
        <div className="grid gap-4 md:grid-cols-4">
          <div className="md:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-500">
              Spot Swing Template
            </label>
            <select
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            >
              {strategies.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.default_timeframe})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-500">Exchange</label>
            <select
              value={exchangeId}
              onChange={(e) => setExchangeId(e.target.value as "binance" | "bybit" | "okx")}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            >
              <option value="binance">Binance Spot</option>
              <option value="bybit">Bybit Spot</option>
              <option value="okx">OKX Spot</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-500">Spot Pair</label>
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-semibold text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            >
              {SYMBOLS.map((sym) => (
                <option key={sym} value={sym}>
                  {sym}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-500">Timeframe</label>
            <select
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value as "15m" | "1h" | "4h" | "1d")}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            >
              <option value="15m">15m</option>
              <option value="1h">1h</option>
              <option value="4h">4h (Swing Core)</option>
              <option value="1d">1d (Macro Swing)</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-500">Initial Capital (USDT)</label>
            <input
              type="number"
              value={capital}
              onChange={(e) => setCapital(Number(e.target.value))}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-mono font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-500">
              Stop-Loss % / Trailing %
            </label>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="number"
                step="0.5"
                value={stopLossPct}
                onChange={(e) => setStopLossPct(Number(e.target.value))}
                className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm font-mono text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
              />
              <input
                type="number"
                step="0.5"
                value={trailingStopPct}
                onChange={(e) => setTrailingStopPct(Number(e.target.value))}
                className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm font-mono text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-500">Take-Profit %</label>
            <input
              type="number"
              step="1"
              value={takeProfitPct}
              onChange={(e) => setTakeProfitPct(Number(e.target.value))}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm font-mono text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
          </div>
        </div>

        {activeTemplate && (
          <div className="rounded-xl bg-[#F6F7FF] px-4 py-3 text-xs text-slate-600 dark:bg-indigo-950/30 dark:text-slate-300">
            <b className="text-[#4F56D9] dark:text-indigo-300">{activeTemplate.name}:</b>{" "}
            {activeTemplate.description}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <button
            onClick={() => void handleRunBacktest()}
            disabled={running}
            className="pill-btn-dark px-5 py-2.5"
          >
            <FlaskConical className="h-4 w-4" />
            {running ? "Running 500-Bar Simulation..." : "Run Exact Backtest"}
          </button>

          {result && (
            <button
              onClick={() => void handleDeployPaper()}
              disabled={deploying}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#6E78F7] to-[#5EA7F4] px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:opacity-95 disabled:opacity-50"
            >
              <Play className="h-4 w-4" />
              {deploying ? "Deploying..." : "Stage III: Deploy to Paper Trading"}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-700 dark:border-rose-500/40 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-sm text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-950/40 dark:text-emerald-300">
          <Rocket className="h-4 w-4" /> {notice}
        </div>
      )}

      {result && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
            <MetricTile
              label="Total Return"
              value={`${result.total_return_pct >= 0 ? "+" : ""}${result.total_return_pct.toFixed(2)}%`}
              good={result.total_return_pct >= 0}
            />
            <MetricTile label="Sharpe Ratio" value={result.sharpe_ratio.toFixed(2)} good={result.sharpe_ratio >= 1} />
            <MetricTile label="Max Drawdown" value={`-${result.max_drawdown_pct.toFixed(2)}%`} good={result.max_drawdown_pct <= 15} />
            <MetricTile label="Win Rate" value={`${result.win_rate_pct.toFixed(1)}%`} good={result.win_rate_pct >= 45} />
            <MetricTile label="Profit Factor" value={result.profit_factor.toFixed(2)} good={result.profit_factor >= 1.2} />
            <MetricTile label="Trades" value={`${result.total_trades}`} good />
          </div>

          <SwingCandleChart candles={candles} trades={result.report?.trades || []} height={420} />
        </div>
      )}
    </div>
  );
}

function MetricTile({ label, value, good }: { label: string; value: string; good: boolean }) {
  return (
    <div className="surface-card p-4">
      <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">{label}</div>
      <div
        className={`mt-1.5 font-mono text-xl font-bold ${
          good ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"
        }`}
      >
        {value}
      </div>
    </div>
  );
}

export default function BacktestPage() {
  return (
    <Suspense fallback={<div className="surface-card p-8 text-center text-sm text-slate-400">Loading Backtest Studio...</div>}>
      <BacktestContent />
    </Suspense>
  );
}
