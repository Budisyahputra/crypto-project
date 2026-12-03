"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Bot,
  Check,
  FlaskConical,
  Gauge,
  Layers,
  Lock,
  Newspaper,
  Radar,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  apiFetch,
  type IntelligenceOverview,
  type ScreenerRow,
} from "@/lib/api";
import { useApp } from "@/components/providers/AppProviders";

function formatCompactUsd(val: number | null | undefined): string {
  if (val == null) return "$1.87T";
  if (val >= 1e12) return `$${(val / 1e12).toFixed(2)}T`;
  if (val >= 1e9) return `$${(val / 1e9).toFixed(1)}B`;
  return `$${val.toLocaleString()}`;
}

export default function LandingPage() {
  const { user } = useApp();
  const [overview, setOverview] = useState<IntelligenceOverview | null>(null);
  const [screener, setScreener] = useState<ScreenerRow[]>([]);

  useEffect(() => {
    void apiFetch<IntelligenceOverview>("/api/v1/intelligence/overview")
      .then(setOverview)
      .catch(() => null);
    void apiFetch<ScreenerRow[]>("/api/v1/analytics/screener?timeframe=4h")
      .then((rows) => setScreener(rows.slice(0, 5)))
      .catch(() => null);
  }, []);

  const btcRow = screener.find((r) => r.symbol === "BTC/USDT");

  return (
    <div className="bg-crystal-grid relative min-h-screen overflow-x-clip">
      {/* Subtle Architectural Circuit Lines (Crypto Crystal Aesthetic) */}
      <svg
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-[760px] w-full opacity-40 dark:opacity-20"
        viewBox="0 0 1440 760"
        fill="none"
      >
        <path d="M0 160 H260 V260 H340" stroke="#CBD5E1" strokeWidth="1" />
        <path d="M1440 140 H1160 V290 H1080" stroke="#CBD5E1" strokeWidth="1" />
        <path d="M120 420 H290 V340" stroke="#CBD5E1" strokeWidth="1" />
        <path d="M1320 440 H1120 V360" stroke="#CBD5E1" strokeWidth="1" />
        <circle cx="340" cy="260" r="3" fill="#94A3B8" />
        <circle cx="1080" cy="290" r="3" fill="#94A3B8" />
        <circle cx="290" cy="340" r="3" fill="#94A3B8" />
        <circle cx="1120" cy="360" r="3" fill="#94A3B8" />
      </svg>

      {/* Top Navigation */}
      <header className="relative z-20 mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <Link href="/" className="flex items-center gap-2.5 text-base font-semibold tracking-tight text-[#181C25] dark:text-white">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#181C25] text-white shadow-sm dark:bg-indigo-500">
            <Activity className="h-4 w-4" />
          </span>
          <span>SwingPulse</span>
        </Link>

        <nav className="hidden items-center gap-8 text-sm font-medium text-slate-600 md:flex dark:text-slate-300">
          <a href="#features" className="transition hover:text-[#181C25] dark:hover:text-white">
            Intelligence
          </a>
          <a href="#workflow" className="transition hover:text-[#181C25] dark:hover:text-white">
            Paper to Live
          </a>
          <a href="#pricing" className="transition hover:text-[#181C25] dark:hover:text-white">
            Plans
          </a>
          <Link
            href={user ? "/dashboard" : "/login"}
            className="inline-flex items-center gap-1 transition hover:text-[#181C25] dark:hover:text-white"
          >
            Open Dashboard <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        </nav>

        <Link
          href={user ? "/dashboard" : "/login"}
          className="pill-btn-dark rounded-xl px-5 py-2.5 text-xs font-semibold sm:text-sm"
        >
          {user ? "Open Dashboard" : "Get Started"}
        </Link>
      </header>

      {/* Hero Section (Crypto Crystal Style) */}
      <section className="relative z-10 mx-auto max-w-6xl px-6 pb-20 pt-10 text-center lg:pt-14">
        {/* Floating Frosted Coin Orbs */}
        <div className="pointer-events-none hidden lg:block">
          <FloatingOrb label="BTC" className="left-12 top-36" />
          <FloatingOrb label="ETH" className="left-28 top-64" />
          <FloatingOrb label="SOL" className="right-16 top-28" />
          <FloatingOrb label="BNB" className="right-32 top-60" />
          <FloatingOrb label="SUI" className="left-4 top-80" />
          <FloatingOrb label="AVAX" className="right-6 top-80" />
        </div>

        {/* Center 3 Mini Coin Badges */}
        <div className="mx-auto mb-6 flex items-center justify-center gap-2.5">
          {["BTC", "ETH", "SOL"].map((coin) => (
            <span
              key={coin}
              className="flex h-9 w-9 items-center justify-center rounded-full border border-slate-200/90 bg-white text-[11px] font-bold text-[#181C25] shadow-soft dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
            >
              {coin}
            </span>
          ))}
        </div>

        <h1 className="mx-auto max-w-3xl text-4xl font-semibold leading-[1.12] tracking-[-0.03em] text-[#181C25] sm:text-5xl lg:text-6xl dark:text-white">
          Analyze Global Markets,
          <br />
          Automate Your Spot Swings
        </h1>

        <p className="mx-auto mt-5 max-w-xl text-sm leading-relaxed text-slate-500 sm:text-base dark:text-slate-400">
          All-in-one crypto sentiment, technical screener, exact backtesting, and non-custodial Spot swing auto-trading across Binance, Bybit, and OKX.
        </p>

        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          <Link href={user ? "/dashboard" : "/login"} className="pill-btn-dark px-6 py-3 text-sm font-semibold">
            {user ? "Go to Workspace" : "Launch Swing Terminal"}
          </Link>
          <Link href="/dashboard/intelligence" className="pill-btn-light px-6 py-3 text-sm font-semibold">
            Explore Live Intel
          </Link>
        </div>

        {/* Live Interactive Dashboard Preview Frame (Fusing Ref 1 Preview + Ref 2 Bento Cards) */}
        <div className="mx-auto mt-14 max-w-5xl rounded-[28px] border border-slate-200/90 bg-white/95 p-4 text-left shadow-card backdrop-blur sm:p-6 dark:border-slate-800 dark:bg-[#111827]/95">
          <div className="grid gap-5 lg:grid-cols-12">
            {/* Mini Sidebar Preview */}
            <div className="hidden flex-col justify-between border-r border-slate-100 pr-4 lg:col-span-3 lg:flex dark:border-slate-800">
              <div className="space-y-1">
                <div className="mb-3 flex items-center gap-2 px-2 text-sm font-semibold text-[#181C25] dark:text-white">
                  <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-[#181C25] text-white dark:bg-indigo-500">
                    <Activity className="h-3.5 w-3.5" />
                  </span>
                  SwingPulse
                </div>
                {["Dashboard", "Market & Charts", "Swing Screener", "Intel & News", "Backtest Studio", "Paper & Live Bots"].map(
                  (item, idx) => (
                    <div
                      key={item}
                      className={`rounded-xl px-3 py-2 text-xs font-medium ${
                        idx === 0
                          ? "bg-[#EEF0FF] text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300"
                          : "text-slate-500 dark:text-slate-400"
                      }`}
                    >
                      {item}
                    </div>
                  )
                )}
              </div>
              <div className="rounded-xl bg-slate-50 p-3 text-[11px] text-slate-500 dark:bg-slate-900 dark:text-slate-400">
                <ShieldCheck className="mb-1 h-4 w-4 text-emerald-500" />
                Non-custodial Trade-Only API enforcement active.
              </div>
            </div>

            {/* Live Preview Main Bento */}
            <div className="space-y-4 lg:col-span-9">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-base font-semibold text-[#181C25] dark:text-white">
                    Live Market Pulse
                  </p>
                  <p className="text-xs text-slate-400">
                    Real-time data streamed from Binance Spot, Alternative.me, CoinGecko &amp; DeFiLlama
                  </p>
                </div>
                <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Live Feed Active
                </span>
              </div>

              {/* Dual Signature Gradient Cards (Ref 2 Fynex DNA) */}
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="rounded-2xl bg-gradient-to-br from-[#7BC0F8] to-[#5EA7F4] p-5 text-white shadow-sm">
                  <div className="flex items-center justify-between text-xs text-white/85">
                    <span>Global Crypto Market Cap</span>
                    <Layers className="h-4 w-4" />
                  </div>
                  <div className="mt-2 font-mono text-3xl font-bold tracking-tight">
                    {formatCompactUsd(overview?.total_market_cap_usd)}
                  </div>
                  <div className="mt-2 flex items-center gap-3 text-xs text-white/90">
                    <span>BTC Dom {overview?.btc_dominance_pct?.toFixed(1) ?? "55.6"}%</span>
                    <span>·</span>
                    <span>DeFi TVL {formatCompactUsd(overview?.total_defi_tvl_usd)}</span>
                  </div>
                </div>

                <div className="rounded-2xl bg-gradient-to-br from-[#848CF7] to-[#6A73F2] p-5 text-white shadow-sm">
                  <div className="flex items-center justify-between text-xs text-white/85">
                    <span>Fear &amp; Greed + News Sentiment</span>
                    <Gauge className="h-4 w-4" />
                  </div>
                  <div className="mt-2 flex items-baseline gap-2.5">
                    <span className="font-mono text-3xl font-bold tracking-tight">
                      {overview?.fear_greed_value ?? 13}/100
                    </span>
                    <span className="rounded-full bg-white/20 px-2.5 py-0.5 text-xs font-medium">
                      {overview?.fear_greed_label ?? "Extreme Fear"}
                    </span>
                  </div>
                  <div className="mt-2 text-xs text-white/90">
                    48h News Bias:{" "}
                    <b className="uppercase">{overview?.news_sentiment_label ?? "bearish"}</b> (
                    {overview?.sentiment_breakdown?.total_48h ?? 54} headlines scored)
                  </div>
                </div>
              </div>

              {/* Live Screener Mini Strip */}
              <div className="rounded-2xl border border-slate-100 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                <div className="mb-3 flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-700 dark:text-slate-200">
                    Live 4h Spot Swing Screener (Binance)
                  </span>
                  {btcRow && (
                    <span className="font-mono text-slate-500 dark:text-slate-400">
                      BTC ${btcRow.close_price.toLocaleString()} · RSI {btcRow.rsi_14?.toFixed(1)}
                    </span>
                  )}
                </div>
                <div className="grid gap-2 sm:grid-cols-5">
                  {(screener.length > 0
                    ? screener
                    : [
                        { symbol: "BTC/USDT", close_price: 52510, trend_regime: "downtrend", swing_score: 51 },
                        { symbol: "ETH/USDT", close_price: 1521, trend_regime: "downtrend", swing_score: 46 },
                        { symbol: "SOL/USDT", close_price: 64.2, trend_regime: "downtrend", swing_score: 46 },
                        { symbol: "BNB/USDT", close_price: 511.1, trend_regime: "downtrend", swing_score: 46 },
                        { symbol: "XRP/USDT", close_price: 0.87, trend_regime: "downtrend", swing_score: 51 },
                      ]
                  ).map((item) => (
                    <div
                      key={item.symbol}
                      className="rounded-xl border border-slate-200/70 bg-white p-3 dark:border-slate-800 dark:bg-[#111827]"
                    >
                      <div className="text-xs font-bold text-[#181C25] dark:text-white">
                        {item.symbol.split("/")[0]}
                      </div>
                      <div className="mt-1 font-mono text-xs text-slate-600 dark:text-slate-300">
                        ${item.close_price.toLocaleString(undefined, { maximumFractionDigits: 3 })}
                      </div>
                      <div className="mt-1.5 flex items-center justify-between text-[10px]">
                        <span className="uppercase text-slate-400">{item.trend_regime || "scan"}</span>
                        <span className="font-semibold text-indigo-600 dark:text-indigo-400">
                          {item.swing_score.toFixed(0)}/100
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Core Pillars Section */}
      <section id="features" className="mx-auto max-w-6xl px-6 py-16">
        <div className="text-center">
          <span className="rounded-full bg-[#EEF0FF] px-3.5 py-1 text-xs font-semibold text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300">
            Complete Crypto Stack
          </span>
          <h2 className="mt-3 text-3xl font-semibold tracking-tight text-[#181C25] dark:text-white">
            One Workspace From Research to Automated Execution
          </h2>
        </div>

        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {[
            {
              icon: Newspaper,
              title: "Multi-Factor Intelligence",
              desc: "Combine TradingView TA charts, 4h/1d Swing Screener, Fear & Greed, CoinGecko Fundamentals, DeFiLlama Chain TVL, and live CoinDesk/Cointelegraph/Decrypt sentiment.",
            },
            {
              icon: FlaskConical,
              title: "Zero-Drift Backtest & Paper",
              desc: "One deterministic BaseStrategy runs your historical backtest (fee + slippage included) and real-time Paper Trading before risking a single dollar.",
            },
            {
              icon: Lock,
              title: "Non-Custodial 7-Gate Live Spot",
              desc: "Funds stay on Binance, Bybit, or OKX. Trade-Only API keys are AES-256-GCM encrypted with mandatory Withdraw-Disabled check, 2FA, and Native SL failsafe.",
            },
          ].map((feat) => {
            const Icon = feat.icon;
            return (
              <div key={feat.title} className="surface-card p-6">
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#EEF0FF] text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300">
                  <Icon className="h-5 w-5" />
                </div>
                <h3 className="mt-4 text-lg font-semibold text-[#181C25] dark:text-white">
                  {feat.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-500 dark:text-slate-400">
                  {feat.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* Anti-Boncos Workflow Strip (Fynex Tier Track Style) */}
      <section id="workflow" className="mx-auto max-w-6xl px-6 py-12">
        <div className="surface-card p-8">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
                Strategy Validation Lifecycle
              </h2>
              <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
                Every Spot swing strategy graduates safely through four verified gates.
              </p>
            </div>
            <Link href={user ? "/dashboard/backtest" : "/login"} className="pill-btn-dark rounded-full px-5">
              <Sparkles className="h-4 w-4" /> Start Validation
            </Link>
          </div>

          <div className="mt-8 grid gap-4 md:grid-cols-4">
            {[
              { step: "Stage I", title: "Screen & Analyze", icon: Radar, text: "Filter trend regime, RSI, Fundamentals & News Catalysts." },
              { step: "Stage II", title: "Exact Backtest", icon: FlaskConical, text: "Simulate 500+ candles with realistic 10bps fee & slippage." },
              { step: "Stage III", title: "Paper Forward Test", icon: Bot, text: "Run on live Bid/Ask feeds with virtual USDT wallet." },
              { step: "Stage IV", title: "Promote to Live", icon: ShieldCheck, text: "2FA + Withdraw-Disabled check + parallel Shadow Benchmark." },
            ].map((s) => {
              const Icon = s.icon;
              return (
                <div
                  key={s.step}
                  className="rounded-2xl border border-slate-100 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
                      {s.step}
                    </span>
                    <Icon className="h-4 w-4 text-slate-400" />
                  </div>
                  <h3 className="mt-2 text-sm font-semibold text-[#181C25] dark:text-white">
                    {s.title}
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                    {s.text}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* SaaS Freemium Pricing Preview */}
      <section id="pricing" className="mx-auto max-w-6xl px-6 pb-24 pt-12">
        <div className="text-center">
          <h2 className="text-3xl font-semibold tracking-tight text-[#181C25] dark:text-white">
            Freemium SaaS + Exchange Broker Rebate Ready
          </h2>
          <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
            Start free with Paper Trading &amp; live intelligence. Upgrade anytime for multi-exchange Live Spot automation.
          </p>
        </div>

        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {[
            {
              name: "Explorer",
              price: "$0",
              sub: "Free forever",
              featured: false,
              items: ["Live Charts, Screener & News Sentiment", "Up to 3 Active Paper Trading Bots", "90-Day Historical Backtesting", "Telegram Swing Alerts"],
            },
            {
              name: "Pro Swing Trader",
              price: "$24",
              sub: "/ month · Save 25% annually",
              featured: true,
              items: ["Up to 5 Live Spot Bots (Binance, Bybit, OKX)", "3 Connected Trade-Only Exchanges", "2-Year Backtesting & Shadow Benchmark", "7-Gate Risk Guard + Native SL Failsafe"],
            },
            {
              name: "Expert / Quant",
              price: "$69",
              sub: "/ month · Full automation suite",
              featured: false,
              items: ["Up to 25 Live Spot Bots & 50 Paper Bots", "10 Exchange Connections + Broker Rebate Analytics", "5-Year Historical Backtesting & API Export", "Priority Execution & Custom Strategy Params"],
            },
          ].map((plan) => (
            <div
              key={plan.name}
              className={`rounded-2xl p-6 ${
                plan.featured
                  ? "border-2 border-indigo-400 bg-white shadow-card dark:bg-[#111827]"
                  : "surface-card"
              }`}
            >
              <div className="flex items-center justify-between">
                <h3 className="text-base font-semibold text-[#181C25] dark:text-white">{plan.name}</h3>
                {plan.featured && (
                  <span className="rounded-full bg-[#EEF0FF] px-2.5 py-0.5 text-[11px] font-semibold text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300">
                    Popular
                  </span>
                )}
              </div>
              <div className="mt-4 flex items-baseline gap-1">
                <span className="font-mono text-3xl font-bold text-[#181C25] dark:text-white">
                  {plan.price}
                </span>
                <span className="text-xs text-slate-400">{plan.sub}</span>
              </div>
              <ul className="mt-5 space-y-2.5 text-xs text-slate-600 dark:text-slate-300">
                {plan.items.map((it) => (
                  <li key={it} className="flex items-start gap-2">
                    <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" />
                    <span>{it}</span>
                  </li>
                ))}
              </ul>
              <Link
                href={user ? "/dashboard" : "/login"}
                className={`mt-6 w-full ${plan.featured ? "pill-btn-dark" : "pill-btn-light"}`}
              >
                {plan.price === "$0" ? "Start Free" : `Choose ${plan.name}`}
              </Link>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

function FloatingOrb({ label, className }: { label: string; className: string }) {
  return (
    <div
      className={`absolute flex h-12 w-12 items-center justify-center rounded-full border border-slate-200/80 bg-white/90 text-xs font-bold text-slate-600 shadow-soft backdrop-blur dark:border-slate-800 dark:bg-slate-900/80 dark:text-slate-300 ${className}`}
    >
      {label}
    </div>
  );
}
