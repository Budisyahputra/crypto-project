"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  Bot,
  Gauge,
  Layers,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Wallet,
} from "lucide-react";
import {
  apiFetch,
  type BacktestResult,
  type IntelligenceOverview,
  type ScreenerRow,
} from "@/lib/api";
import { useApp } from "@/components/providers/AppProviders";

function formatCompactUsd(val: number | null | undefined): string {
  if (val == null) return "-";
  if (val >= 1e12) return `$${(val / 1e12).toFixed(2)}T`;
  if (val >= 1e9) return `$${(val / 1e9).toFixed(1)}B`;
  if (val >= 1e6) return `$${(val / 1e6).toFixed(1)}M`;
  return `$${val.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
}

export default function DashboardOverviewPage() {
  const { user, bots, exchanges } = useApp();
  const [overview, setOverview] = useState<IntelligenceOverview | null>(null);
  const [screener, setScreener] = useState<ScreenerRow[]>([]);
  const [backtests, setBacktests] = useState<BacktestResult[]>([]);

  useEffect(() => {
    void apiFetch<IntelligenceOverview>("/api/v1/intelligence/overview")
      .then(setOverview)
      .catch(() => null);
    void apiFetch<ScreenerRow[]>("/api/v1/analytics/screener?timeframe=4h")
      .then(setScreener)
      .catch(() => null);
    void apiFetch<BacktestResult[]>("/api/v1/backtests")
      .then(setBacktests)
      .catch(() => null);
  }, []);

  const paperBots = bots.filter((b) => b.execution_mode === "paper");
  const liveBots = bots.filter((b) => b.execution_mode === "live");
  const runningPaper = paperBots.filter((b) => b.lifecycle_status === "paper_running").length;
  const runningLive = liveBots.filter((b) => b.lifecycle_status === "live_running").length;
  const totalAllocated = bots.reduce((acc, b) => acc + b.allocated_quote_usd, 0);
  const totalRealizedPnl = bots.reduce((acc, b) => acc + b.realized_pnl_usd, 0);

  // Real Strategy Validation Tier Progress (Fynex-style Milestone Track)
  const completedSteps = [
    true, // Stage 1: Account & Market Live
    backtests.length > 0, // Stage 2: Backtested Strategy
    paperBots.length > 0, // Stage 3: Paper Bot Deployed
    Boolean(user?.is_2fa_enabled && exchanges.length > 0), // Stage 4: 2FA + Trade-Only API
    liveBots.length > 0, // Stage 5: Live Spot Active
  ];
  const progressCount = completedSteps.filter(Boolean).length;
  const progressPct = Math.round(((progressCount - 1) / 4) * 100);

  const fngPoints = overview?.fng_history?.slice(-14) || [];
  const todayStr = new Date().toLocaleDateString("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  });

  return (
    <div className="space-y-6">
      {/* Greeting Header (Fynex Style) */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#181C25] sm:text-3xl dark:text-white">
            Hey, {user?.display_name || "Trader"} 👋
          </h1>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{todayStr}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Link href="/dashboard/intelligence" className="pill-btn-light rounded-full text-xs">
            <Gauge className="h-3.5 w-3.5 text-indigo-500" />
            Fear &amp; Greed: {overview?.fear_greed_value ?? "-"} ({overview?.fear_greed_label ?? "..."})
          </Link>
          <Link href="/dashboard/bots" className="pill-btn-dark rounded-full text-xs">
            <Bot className="h-3.5 w-3.5" /> Manage Bots
          </Link>
        </div>
      </div>

      {/* Main Bento Grid: Left (Gradient KPIs + Bot Fleet) | Right (14d Sentiment & Macro Chart) */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-5">
          {/* 2 Signature Gradient Cards (Fynex Sky Blue & Periwinkle Indigo) */}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-2xl bg-gradient-to-br from-[#7BC0F8] to-[#5EA7F4] p-5 text-white shadow-soft">
              <div className="flex items-center gap-2 text-xs font-medium text-white/90">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-white/20">
                  <Wallet className="h-3.5 w-3.5" />
                </span>
                Allocated Capital
              </div>
              <div className="mt-4 font-mono text-3xl font-bold tracking-tight">
                ${totalAllocated.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              </div>
              <p className="mt-1 text-xs text-white/85">
                Realized PnL: {totalRealizedPnl >= 0 ? "+" : ""}${totalRealizedPnl.toFixed(2)}
              </p>
            </div>

            <div className="rounded-2xl bg-gradient-to-br from-[#858DF7] to-[#6A73F2] p-5 text-white shadow-soft">
              <div className="flex items-center gap-2 text-xs font-medium text-white/90">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-white/20">
                  <Layers className="h-3.5 w-3.5" />
                </span>
                Global Market
              </div>
              <div className="mt-4 font-mono text-3xl font-bold tracking-tight">
                {formatCompactUsd(overview?.total_market_cap_usd)}
              </div>
              <p className="mt-1 text-xs text-white/85">
                BTC Dom {overview?.btc_dominance_pct?.toFixed(1) ?? "-"}% · TVL {formatCompactUsd(overview?.total_defi_tvl_usd)}
              </p>
            </div>
          </div>

          {/* Bot Fleet Status Card (Mirroring Fynex "Node Status" Card) */}
          <div className="surface-card p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#181C25] dark:text-white">
                Bot &amp; Engine Status
              </h2>
              <Link
                href="/dashboard/bots"
                className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-200"
              >
                Manage <ArrowRight className="h-3 w-3" />
              </Link>
            </div>

            <div className="mt-4 grid grid-cols-3 gap-2 border-b border-slate-100 pb-2 text-[11px] font-medium text-slate-400 dark:border-slate-800">
              <span>Engine Layer</span>
              <span className="text-center">Paper Mode</span>
              <span className="text-center">Live Spot</span>
            </div>
            <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
              <div className="grid grid-cols-3 items-center py-3">
                <span className="font-medium text-slate-600 dark:text-slate-300">Total Bots</span>
                <span className="text-center font-mono text-base font-semibold text-[#181C25] dark:text-white">
                  {paperBots.length}
                </span>
                <span className="text-center font-mono text-base font-semibold text-[#181C25] dark:text-white">
                  {liveBots.length}
                </span>
              </div>
              <div className="grid grid-cols-3 items-center py-3">
                <span className="font-medium text-slate-600 dark:text-slate-300">Running Now</span>
                <span className="text-center font-mono text-base font-semibold text-emerald-600 dark:text-emerald-400">
                  {runningPaper}
                </span>
                <span className="text-center font-mono text-base font-semibold text-indigo-600 dark:text-indigo-400">
                  {runningLive}
                </span>
              </div>
              <div className="grid grid-cols-3 items-center py-2.5 text-[11px]">
                <span className="text-slate-500">Exchange Keys</span>
                <span className="col-span-2 text-right font-medium text-slate-700 dark:text-slate-300">
                  {exchanges.length} verified · 7-Gate Risk Guard ON
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Right Column: Market Sentiment Trend Area Chart + Executive Brief */}
        <div className="surface-card flex flex-col justify-between p-6 lg:col-span-7">
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold text-[#181C25] dark:text-white">
                  Sentiment &amp; Market Intelligence Trend
                </h2>
                <p className="text-xs text-slate-400">
                  14-day Crypto Fear &amp; Greed Index + 48h News Polarity ({overview?.sentiment_breakdown?.total_48h ?? 0} headlines)
                </p>
              </div>
              <span
                className={`rounded-full px-3 py-1 text-xs font-semibold uppercase ${
                  overview?.news_sentiment_label === "bullish"
                    ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                    : overview?.news_sentiment_label === "bearish"
                    ? "bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300"
                    : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                }`}
              >
                News: {overview?.news_sentiment_label || "neutral"} (
                {overview ? `${overview.news_sentiment_score >= 0 ? "+" : ""}${overview.news_sentiment_score.toFixed(2)}` : "0.00"})
              </span>
            </div>

            {/* Smooth Pastel SVG Area Chart (Fynex "Earning Statistics" Style) */}
            <div className="mt-5 rounded-2xl bg-slate-50/70 p-4 dark:bg-slate-900/50">
              <FearGreedAreaChart points={fngPoints} />
            </div>
          </div>

          <div className="mt-4 rounded-xl border border-indigo-100 bg-[#F6F7FF] p-4 dark:border-indigo-500/20 dark:bg-indigo-950/25">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-[#4F56D9] dark:text-indigo-300">
              <Sparkles className="h-3.5 w-3.5" /> Executive Market Brief
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
              {overview?.ai_market_brief || "Collecting real-time sentiment, macro, and news catalysts..."}
            </p>
          </div>
        </div>
      </div>

      {/* Bottom Row: Strategy Validation Progress Track (Fynex Achievement Tiers) + Frosted CTA Card */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="surface-card p-6 lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-[#181C25] dark:text-white">
                Strategy Validation Progress
              </h2>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                Anti-Boncos Lifecycle · {progressCount}/5 stages completed
              </p>
            </div>
            <Link href="/dashboard/security" className="pill-btn-dark rounded-full px-4 py-1.5 text-xs">
              <ShieldCheck className="h-3.5 w-3.5" /> Safety Checklist
            </Link>
          </div>

          {/* Progress Bar Track */}
          <div className="mt-7">
            <div className="relative h-2.5 w-full rounded-full bg-slate-100 dark:bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-[#7BC0F8] to-[#747DF5] transition-all duration-500"
                style={{ width: `${Math.max(8, progressPct)}%` }}
              />
            </div>

            <div className="mt-4 grid grid-cols-5 gap-2 text-center">
              {[
                { tier: "Stage I", label: "Live Feeds", done: completedSteps[0] },
                { tier: "Stage II", label: "Backtest", done: completedSteps[1] },
                { tier: "Stage III", label: "Paper Bot", done: completedSteps[2] },
                { tier: "Stage IV", label: "2FA & API", done: completedSteps[3] },
                { tier: "Stage V", label: "Live Spot", done: completedSteps[4] },
              ].map((s) => (
                <div key={s.tier}>
                  <div
                    className={`text-xs font-semibold ${
                      s.done ? "text-[#4F56D9] dark:text-indigo-300" : "text-slate-400"
                    }`}
                  >
                    {s.tier}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
                    {s.label}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Frosted Lavender/Sky Promo Card (Mirroring Fynex "Feeling Adventurous?") */}
        <div className="relative flex flex-col items-center justify-center overflow-hidden rounded-2xl border border-indigo-100 bg-gradient-to-br from-[#EEF2FF] via-[#F5F7FF] to-[#E6F2FF] p-6 text-center shadow-soft lg:col-span-4 dark:border-indigo-500/20 dark:from-indigo-950/60 dark:via-slate-900 dark:to-sky-950/50">
          <h3 className="text-lg font-semibold text-[#181C25] dark:text-white">
            Test a Swing <span className="text-[#5B63E6] dark:text-indigo-400">Strategy?</span>
          </h3>
          <p className="mt-1.5 max-w-xs text-xs text-slate-500 dark:text-slate-300">
            Backtest 3 Spot swing templates on 500 live Binance candles with real fees &amp; slippage in seconds.
          </p>
          <Link
            href="/dashboard/backtest"
            className="pill-btn-dark mt-5 w-full max-w-[220px] rounded-full py-2.5 text-xs font-semibold"
          >
            Open Backtest Studio ✨
          </Link>
        </div>
      </div>

      {/* Top 4h Screener Quick Watch Strip */}
      {screener.length > 0 && (
        <div className="surface-card p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#181C25] dark:text-white">
              Top 4h Spot Swing Opportunities
            </h2>
            <Link
              href="/dashboard/screener"
              className="text-xs font-semibold text-[#4F56D9] hover:underline dark:text-indigo-400"
            >
              Full Screener →
            </Link>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {screener.slice(0, 4).map((r) => (
              <Link
                key={`${r.exchange_id}-${r.symbol}`}
                href={`/dashboard/markets?symbol=${encodeURIComponent(r.symbol)}&exchange=${r.exchange_id}&tf=${r.timeframe}`}
                className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50/70 p-3.5 transition hover:border-indigo-200 hover:bg-white dark:border-slate-800 dark:bg-slate-900/60 dark:hover:border-indigo-500/40"
              >
                <div>
                  <div className="text-sm font-bold text-[#181C25] dark:text-white">{r.symbol}</div>
                  <div className="mt-0.5 font-mono text-xs text-slate-500">
                    ${r.close_price.toLocaleString(undefined, { maximumFractionDigits: 4 })} · RSI {r.rsi_14?.toFixed(1) ?? "-"}
                  </div>
                </div>
                <div className="text-right">
                  <div className="inline-flex items-center gap-1 rounded-full bg-[#EEF0FF] px-2.5 py-0.5 font-mono text-xs font-semibold text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300">
                    <TrendingUp className="h-3 w-3" /> {r.swing_score.toFixed(0)}
                  </div>
                  <div className="mt-1 text-[10px] uppercase text-slate-400">{r.trend_regime}</div>
                </div>
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function FearGreedAreaChart({
  points,
}: {
  points: { timestamp: number; value: number; label: string }[];
}) {
  if (points.length < 2) {
    return (
      <div className="flex h-36 items-center justify-center text-xs text-slate-400">
        Loading 14-day sentiment curve...
      </div>
    );
  }

  const width = 560;
  const height = 135;
  const padX = 12;
  const padY = 12;
  const stepX = (width - padX * 2) / (points.length - 1);

  const coords = points.map((p, i) => ({
    x: padX + i * stepX,
    y: height - padY - (Math.min(100, Math.max(0, p.value)) / 100) * (height - padY * 2),
    value: p.value,
    date: new Date(p.timestamp * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric" }),
  }));

  const linePath = coords
    .map((c, i) => `${i === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(" ");
  const areaPath = `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${height - padY} L ${coords[0].x.toFixed(1)} ${height - padY} Z`;

  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} className="h-36 w-full overflow-visible">
        <defs>
          <linearGradient id="fngGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#747DF5" stopOpacity="0.34" />
            <stop offset="100%" stopColor="#7BC0F8" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        <path d={areaPath} fill="url(#fngGrad)" />
        <path d={linePath} fill="none" stroke="#6E78F7" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
        {coords.map((c, idx) => (
          <circle
            key={idx}
            cx={c.x}
            cy={c.y}
            r={idx === coords.length - 1 ? 4.5 : 2.5}
            fill={idx === coords.length - 1 ? "#4F56D9" : "#94A3B8"}
          >
            <title>{`${c.date}: ${c.value}/100`}</title>
          </circle>
        ))}
      </svg>
      <div className="mt-1 flex justify-between text-[10px] text-slate-400">
        <span>{coords[0].date}</span>
        <span>{coords[Math.floor(coords.length / 2)].date}</span>
        <span>{coords[coords.length - 1].date} (Now: {coords[coords.length - 1].value})</span>
      </div>
    </div>
  );
}
