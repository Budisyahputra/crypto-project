"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Coins,
  ExternalLink,
  Flame,
  Gauge,
  Globe,
  Layers,
  Newspaper,
  RefreshCw,
  Sparkles,
  TrendingUp,
  Waves,
  X,
} from "lucide-react";
import {
  apiFetch,
  type CoinDeepDiveResponse,
  type CoinFundamentalItem,
  type IntelligenceOverview,
  type NewsArticleItem,
  type OnchainWhaleMetrics,
} from "@/lib/api";

const COIN_FILTERS = ["ALL", "BTC", "ETH", "SOL", "BNB", "XRP", "AVAX", "LINK", "SUI"];

function formatCompactUsd(val: number | null | undefined): string {
  if (val == null) return "-";
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${sign}$${(abs / 1e3).toFixed(1)}K`;
  return `${sign}$${abs.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
}

function sentimentBadge(label: string): string {
  if (label === "bullish")
    return "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30";
  if (label === "bearish")
    return "bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30";
  if (label === "cautious_accumulation")
    return "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30";
  return "bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700";
}

export default function IntelligencePage() {
  const [overview, setOverview] = useState<IntelligenceOverview | null>(null);
  const [whales, setWhales] = useState<OnchainWhaleMetrics | null>(null);
  const [fundamentals, setFundamentals] = useState<CoinFundamentalItem[]>([]);
  const [news, setNews] = useState<NewsArticleItem[]>([]);

  const [coinFilter, setCoinFilter] = useState<string>("ALL");
  const [sentFilter, setSentFilter] = useState<string>("");
  const [catalystFilter, setCatalystFilter] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  // Gemini 4 Hydrogen Deep-Dive Modal State
  const [deepDiveOpen, setDeepDiveOpen] = useState(false);
  const [deepDiveLoading, setDeepDiveLoading] = useState(false);
  const [deepDiveSymbol, setDeepDiveSymbol] = useState("BTC");
  const [deepDiveData, setDeepDiveData] = useState<CoinDeepDiveResponse | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams({ limit: "36" });
      if (coinFilter !== "ALL") qs.set("symbol", coinFilter);
      if (sentFilter) qs.set("sentiment", sentFilter);
      if (catalystFilter) qs.set("catalyst", catalystFilter);

      const [ov, wh, funds, articles] = await Promise.all([
        apiFetch<IntelligenceOverview>("/api/v1/intelligence/overview"),
        apiFetch<OnchainWhaleMetrics>("/api/v1/intelligence/onchain-whales"),
        apiFetch<CoinFundamentalItem[]>("/api/v1/intelligence/fundamentals"),
        apiFetch<NewsArticleItem[]>(`/api/v1/intelligence/news?${qs.toString()}`),
      ]);
      setOverview(ov);
      setWhales(wh);
      setFundamentals(funds);
      setNews(articles);
    } catch {
      // keep previous snapshot
    } finally {
      setLoading(false);
    }
  }, [coinFilter, sentFilter, catalystFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleForceRefresh = async () => {
    setRefreshing(true);
    try {
      await apiFetch("/api/v1/intelligence/refresh", { method: "POST" });
      await loadAll();
    } finally {
      setRefreshing(false);
    }
  };

  const openDeepDive = async (symbol: string, forceRefresh = false) => {
    setDeepDiveSymbol(symbol);
    setDeepDiveOpen(true);
    setDeepDiveLoading(true);
    try {
      const resp = await apiFetch<CoinDeepDiveResponse>("/api/v1/intelligence/deep-dive", {
        method: "POST",
        body: JSON.stringify({ symbol, exchange_id: "binance", force_refresh: forceRefresh }),
      });
      setDeepDiveData(resp);
    } catch {
      setDeepDiveData(null);
    } finally {
      setDeepDiveLoading(false);
    }
  };

  const structuredBrief = overview?.ai_brief_structured;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
            Market Intelligence, On-Chain Whales &amp; Gemini AI
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Powered by Gemini Structured Output · Fear &amp; Greed · Stablecoin Net Flows · Derivatives OI · Spot Orderbook Walls · Live News
          </p>
        </div>

        <button
          onClick={() => void handleForceRefresh()}
          disabled={refreshing}
          className="pill-btn-dark rounded-full text-xs"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
          {refreshing ? "Refreshing & AI Scoring..." : "Refresh Live Intel"}
        </button>
      </div>

      {/* Top 4 Macro & Sentiment Bento Cards */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl bg-gradient-to-br from-[#7BC0F8] to-[#5EA7F4] p-5 text-white shadow-soft">
          <div className="flex items-center justify-between text-xs text-white/90">
            <span className="flex items-center gap-1.5 font-medium">
              <Gauge className="h-4 w-4" /> Fear &amp; Greed
            </span>
            <span>14d</span>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="font-mono text-3xl font-bold">{overview?.fear_greed_value ?? "-"}</span>
            <span className="rounded-full bg-white/20 px-2 py-0.5 text-xs font-medium">
              {overview?.fear_greed_label || "..."}
            </span>
          </div>
          {overview?.fng_history && overview.fng_history.length > 0 && (
            <div className="mt-3 flex h-9 items-end gap-1">
              {overview.fng_history.slice(-14).map((pt) => (
                <div
                  key={pt.timestamp}
                  title={`${pt.value} (${pt.label})`}
                  className="flex-1 rounded-t bg-white/55"
                  style={{ height: `${Math.max(15, pt.value)}%` }}
                />
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl bg-gradient-to-br from-[#858DF7] to-[#6A73F2] p-5 text-white shadow-soft">
          <div className="flex items-center gap-1.5 text-xs font-medium text-white/90">
            <Globe className="h-4 w-4" /> Global Market Cap
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="font-mono text-3xl font-bold">
              {formatCompactUsd(overview?.total_market_cap_usd)}
            </span>
            {overview?.market_cap_change_24h != null && (
              <span className="rounded-full bg-white/20 px-2 py-0.5 font-mono text-xs font-semibold">
                {overview.market_cap_change_24h >= 0 ? "+" : ""}
                {overview.market_cap_change_24h.toFixed(1)}%
              </span>
            )}
          </div>
          <div className="mt-3 flex gap-2 text-xs text-white/90">
            <span>BTC {overview?.btc_dominance_pct?.toFixed(1) ?? "-"}%</span>
            <span>·</span>
            <span>ETH {overview?.eth_dominance_pct?.toFixed(1) ?? "-"}%</span>
          </div>
        </div>

        <div className="surface-card p-5">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
            <Layers className="h-4 w-4 text-indigo-500" /> On-Chain DeFi TVL
          </div>
          <div className="mt-2 font-mono text-2xl font-bold text-[#181C25] dark:text-white">
            {formatCompactUsd(overview?.total_defi_tvl_usd)}
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5 text-[11px]">
            {(overview?.top_chains || []).slice(0, 3).map((ch) => (
              <span
                key={ch.name}
                className="rounded-lg bg-slate-100 px-2 py-0.5 font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300"
              >
                {ch.name} {formatCompactUsd(ch.tvl_usd)}
              </span>
            ))}
          </div>
        </div>

        <div className="surface-card p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-400">
            <span className="flex items-center gap-1.5">
              <Newspaper className="h-4 w-4 text-sky-500" /> 48h News Sentiment
            </span>
            {(overview?.sentiment_breakdown?.ai_scored ?? 0) > 0 && (
              <span className="rounded-full bg-[#EEF0FF] px-2 py-0.5 text-[10px] font-bold text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300">
                Gemini AI
              </span>
            )}
          </div>
          <div className="mt-2 flex items-center gap-2">
            <span
              className={`rounded-full border px-2.5 py-0.5 text-xs font-bold uppercase ${sentimentBadge(
                overview?.news_sentiment_label || "neutral"
              )}`}
            >
              {overview?.news_sentiment_label || "neutral"}
            </span>
            <span className="font-mono text-xl font-bold text-[#181C25] dark:text-white">
              {overview ? `${overview.news_sentiment_score >= 0 ? "+" : ""}${overview.news_sentiment_score.toFixed(2)}` : "-"}
            </span>
          </div>
          {overview?.sentiment_breakdown && (
            <div className="mt-3 flex items-center justify-between text-xs font-medium">
              <span className="text-emerald-600 dark:text-emerald-400">Bull {overview.sentiment_breakdown.bullish}</span>
              <span className="text-slate-400">Neu {overview.sentiment_breakdown.neutral}</span>
              <span className="text-rose-600 dark:text-rose-400">Bear {overview.sentiment_breakdown.bearish}</span>
            </div>
          )}
        </div>
      </div>

      {/* Structured Gemini AI Swing Market Brief */}
      <div className="rounded-2xl border border-indigo-100 bg-gradient-to-r from-[#F6F7FF] via-white to-[#EEF6FF] p-6 shadow-soft dark:border-indigo-500/20 dark:from-indigo-950/35 dark:via-[#111827] dark:to-sky-950/30">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-[#4F56D9] dark:text-indigo-300" />
            <span className="text-xs font-bold uppercase tracking-wider text-[#4F56D9] dark:text-indigo-300">
              AI Swing Market Brief
            </span>
            {structuredBrief?.model_used && (
              <span className="rounded-full bg-[#181C25] px-2.5 py-0.5 font-mono text-[10px] font-semibold text-white dark:bg-indigo-500">
                {structuredBrief.model_used}
              </span>
            )}
          </div>
          {structuredBrief?.regime_verdict && (
            <span className="rounded-full bg-white px-3 py-1 text-xs font-semibold uppercase text-[#181C25] shadow-sm dark:bg-slate-800 dark:text-slate-100">
              Regime: {structuredBrief.regime_verdict.replace(/_/g, " ")}
            </span>
          )}
        </div>

        {structuredBrief?.headline && (
          <h2 className="mt-2.5 text-lg font-semibold text-[#181C25] dark:text-white">
            {structuredBrief.headline}
          </h2>
        )}

        <p className="mt-2 text-sm leading-relaxed text-slate-700 dark:text-slate-200">
          {structuredBrief?.executive_summary || overview?.ai_market_brief || "Collecting live AI synthesis..."}
        </p>

        {structuredBrief?.swing_stance && (
          <div className="mt-3 rounded-xl border border-indigo-100 bg-white/80 px-4 py-2.5 text-xs text-slate-700 dark:border-slate-800 dark:bg-slate-900/70 dark:text-slate-200">
            <b className="text-[#4F56D9] dark:text-indigo-300">Tactical Stance:</b> {structuredBrief.swing_stance}
          </div>
        )}

        {structuredBrief && (
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <div className="rounded-xl bg-white/80 p-4 dark:bg-slate-900/70">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-rose-600 dark:text-rose-400">
                <AlertTriangle className="h-3.5 w-3.5" /> Key Risks Today
              </div>
              <ul className="mt-2 space-y-1.5 text-xs text-slate-600 dark:text-slate-300">
                {(structuredBrief.key_risks || []).map((r, i) => (
                  <li key={i}>• {r}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-xl bg-white/80 p-4 dark:bg-slate-900/70">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                <CheckCircle2 className="h-3.5 w-3.5" /> Spot Swing Checklist
              </div>
              <ul className="mt-2 space-y-1.5 text-xs text-slate-600 dark:text-slate-300">
                {(structuredBrief.action_checklist || []).map((a, i) => (
                  <li key={i}>• {a}</li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {overview?.top_catalysts && overview.top_catalysts.length > 0 && (
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <span className="flex items-center gap-1 text-xs font-medium text-slate-500">
              <Flame className="h-3.5 w-3.5 text-amber-500" /> Catalysts:
            </span>
            {overview.top_catalysts.map((cat) => (
              <button
                key={cat.name}
                onClick={() => setCatalystFilter(catalystFilter === cat.name ? "" : cat.name)}
                className={`rounded-full border px-3 py-0.5 text-xs font-medium transition ${
                  catalystFilter === cat.name
                    ? "border-indigo-500 bg-[#EEF0FF] text-[#4F56D9] dark:bg-indigo-500/30 dark:text-indigo-200"
                    : "border-slate-200 bg-white text-slate-600 hover:border-indigo-300 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
                }`}
              >
                {cat.name} ({cat.count})
              </button>
            ))}
          </div>
        )}
      </div>

      {/* On-Chain Whale Liquidity, Derivatives OI & Spot Orderbook Imbalance */}
      {whales && (
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            <div className="surface-card p-4">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <Coins className="h-4 w-4 text-emerald-500" /> Stablecoin Supply &amp; 7d Flow
              </div>
              <div className="mt-1.5 font-mono text-xl font-bold text-[#181C25] dark:text-white">
                {formatCompactUsd(whales.total_stablecoin_mcap_usd)}
              </div>
              <div
                className={`mt-1 font-mono text-xs font-semibold ${
                  (whales.stablecoin_7d_change_usd ?? 0) >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"
                }`}
              >
                7d Net: {formatCompactUsd(whales.stablecoin_7d_change_usd)} ({(whales.stablecoin_7d_change_pct ?? 0) >= 0 ? "+" : ""}
                {(whales.stablecoin_7d_change_pct ?? 0).toFixed(2)}%)
              </div>
            </div>

            <div className="surface-card p-4">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <Waves className="h-4 w-4 text-sky-500" /> Global On-Chain DEX Vol (24h)
              </div>
              <div className="mt-1.5 font-mono text-xl font-bold text-[#181C25] dark:text-white">
                {formatCompactUsd(whales.dex_volume_24h_usd)}
              </div>
              <div className="mt-1 font-mono text-xs text-slate-500">
                7d Trend: {(whales.dex_volume_change_7d_pct ?? 0) >= 0 ? "+" : ""}
                {(whales.dex_volume_change_7d_pct ?? 0).toFixed(1)}%
              </div>
            </div>

            <div className="surface-card p-4">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <Activity className="h-4 w-4 text-indigo-500" /> Derivatives Open Interest
              </div>
              <div className="mt-1.5 font-mono text-xl font-bold text-[#181C25] dark:text-white">
                {whales.deriv_open_interest_btc
                  ? `${Math.round(whales.deriv_open_interest_btc).toLocaleString()} BTC`
                  : "-"}
              </div>
              <div className="mt-1 font-mono text-xs text-slate-500">
                24h Perp Vol: {whales.deriv_volume_24h_btc ? `${Math.round(whales.deriv_volume_24h_btc).toLocaleString()} BTC` : "-"}
              </div>
            </div>

            <div className="surface-card p-4">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <Flame className="h-4 w-4 text-amber-500" /> BTC On-Chain Mempool Fee
              </div>
              <div className="mt-1.5 font-mono text-xl font-bold text-[#181C25] dark:text-white">
                {whales.btc_mempool_fastest_sat ?? "-"} sat/vB
              </div>
              <div className="mt-1 text-xs text-slate-500">
                1-Hour Target: {whales.btc_mempool_hour_sat ?? "-"} sat/vB
              </div>
            </div>
          </div>

          {whales.orderbook_whales && whales.orderbook_whales.length > 0 && (
            <div className="surface-card p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-[#181C25] dark:text-white">
                  Live Spot Orderbook Whale Walls (Top-50 Depth Imbalance)
                </h2>
                <span className="text-[11px] text-slate-400">Green = Bid Wall Support · Rose = Ask Wall Resistance</span>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {whales.orderbook_whales.map((ob) => {
                  const bidPct = Math.round((ob.bid_depth_usd / Math.max(ob.bid_depth_usd + ob.ask_depth_usd, 1)) * 100);
                  return (
                    <div
                      key={ob.symbol}
                      className="rounded-xl border border-slate-100 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-slate-900/60"
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-[#181C25] dark:text-white">{ob.symbol}</span>
                        <span
                          className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                            ob.imbalance_pct >= 10
                              ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                              : ob.imbalance_pct <= -10
                              ? "bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300"
                              : "bg-slate-200/70 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                          }`}
                        >
                          {ob.imbalance_pct >= 0 ? "+" : ""}
                          {ob.imbalance_pct.toFixed(1)}%
                        </span>
                      </div>
                      <div className="mt-2 flex h-1.5 overflow-hidden rounded-full bg-rose-400/70">
                        <div className="bg-emerald-500" style={{ width: `${bidPct}%` }} />
                      </div>
                      <div className="mt-2 flex justify-between font-mono text-[10px] text-slate-500">
                        <span>Bid Wall ${ob.largest_bid_wall.price}</span>
                        <span>Ask Wall ${ob.largest_ask_wall.price}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Multi-Factor Coin Intelligence Table with Per-Coin Gemini Deep-Dive Action */}
      <div className="surface-card overflow-x-auto">
        <div className="border-b border-slate-100 px-5 py-3.5 dark:border-slate-800">
          <h2 className="text-sm font-semibold text-[#181C25] dark:text-white">
            Multi-Factor Coin Intelligence (Fundamentals · Tokenomics · Chain TVL · News · 4h TA · Gemini Deep-Dive)
          </h2>
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-100 bg-slate-50/70 text-[11px] uppercase tracking-wider text-slate-400 dark:border-slate-800 dark:bg-slate-900/60">
            <tr>
              <th className="px-5 py-3">Asset</th>
              <th className="px-3 py-3 text-right">Price</th>
              <th className="px-3 py-3 text-right">24h / 7d</th>
              <th className="px-3 py-3 text-right">Market Cap</th>
              <th className="px-3 py-3 text-right">MC / FDV</th>
              <th className="px-3 py-3 text-right">From ATH</th>
              <th className="px-3 py-3 text-right">Chain TVL</th>
              <th className="px-3 py-3 text-right">News Sent.</th>
              <th className="px-3 py-3">4h TA</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {fundamentals.map((f) => (
              <tr key={f.symbol} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                <td className="px-5 py-3">
                  <span className="font-bold text-[#181C25] dark:text-white">{f.symbol}</span>{" "}
                  <span className="text-slate-400">{f.name}</span>
                </td>
                <td className="px-3 py-3 text-right font-mono font-medium text-[#181C25] dark:text-slate-100">
                  ${f.price_usd.toLocaleString(undefined, { maximumFractionDigits: 4 })}
                </td>
                <td className="px-3 py-3 text-right font-mono">
                  <span className={(f.price_change_24h_pct ?? 0) >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}>
                    {f.price_change_24h_pct != null ? `${f.price_change_24h_pct >= 0 ? "+" : ""}${f.price_change_24h_pct.toFixed(1)}%` : "-"}
                  </span>
                  <span className="text-slate-300 dark:text-slate-600"> / </span>
                  <span className={(f.price_change_7d_pct ?? 0) >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}>
                    {f.price_change_7d_pct != null ? `${f.price_change_7d_pct >= 0 ? "+" : ""}${f.price_change_7d_pct.toFixed(1)}%` : "-"}
                  </span>
                </td>
                <td className="px-3 py-3 text-right font-mono text-slate-600 dark:text-slate-300">
                  {formatCompactUsd(f.market_cap_usd)}
                </td>
                <td className="px-3 py-3 text-right font-mono font-medium">
                  {f.mc_fdv_ratio != null ? (
                    <span className={f.mc_fdv_ratio < 0.5 ? "text-amber-600 dark:text-amber-300" : "text-emerald-600 dark:text-emerald-300"}>
                      {(f.mc_fdv_ratio * 100).toFixed(0)}%
                    </span>
                  ) : (
                    "-"
                  )}
                </td>
                <td className="px-3 py-3 text-right font-mono text-rose-500">
                  {f.ath_change_pct != null ? `${f.ath_change_pct.toFixed(1)}%` : "-"}
                </td>
                <td className="px-3 py-3 text-right font-mono text-indigo-600 dark:text-indigo-300">
                  {formatCompactUsd(f.chain_tvl_usd)}
                </td>
                <td className="px-3 py-3 text-right font-mono">
                  <span
                    className={
                      f.news_sentiment_score >= 0.15
                        ? "font-semibold text-emerald-600 dark:text-emerald-400"
                        : f.news_sentiment_score <= -0.15
                        ? "font-semibold text-rose-600 dark:text-rose-400"
                        : "text-slate-500"
                    }
                  >
                    {f.news_sentiment_score >= 0 ? "+" : ""}
                    {f.news_sentiment_score.toFixed(2)}
                  </span>
                  <span className="ml-1 text-[10px] text-slate-400">({f.news_mentions_24h})</span>
                </td>
                <td className="px-3 py-3">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      f.ta_4h_regime === "uptrend"
                        ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                        : f.ta_4h_regime === "downtrend"
                        ? "bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300"
                        : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                    }`}
                  >
                    {f.ta_4h_regime || "n/a"} {f.ta_4h_swing_score != null ? `(${f.ta_4h_swing_score.toFixed(0)})` : ""}
                  </span>
                </td>
                <td className="px-5 py-3 text-right">
                  <div className="inline-flex items-center gap-1.5">
                    <button
                      onClick={() => void openDeepDive(f.symbol)}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#EEF0FF] px-2.5 py-1 text-[11px] font-semibold text-[#4F56D9] hover:bg-indigo-100 dark:bg-indigo-500/20 dark:text-indigo-200"
                    >
                      <Sparkles className="h-3 w-3" /> AI Deep-Dive
                    </button>
                    <Link
                      href={`/dashboard/markets?symbol=${encodeURIComponent(`${f.symbol}/USDT`)}`}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:border-indigo-300 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                    >
                      <TrendingUp className="h-3 w-3" /> Chart
                    </Link>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Live News Feed Controls + 2-Col Cards */}
      <div className="space-y-4">
        <div className="surface-card flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="flex flex-wrap items-center gap-1.5">
            {COIN_FILTERS.map((coin) => (
              <button
                key={coin}
                onClick={() => setCoinFilter(coin)}
                className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
                  coinFilter === coin
                    ? "bg-[#181C25] text-white dark:bg-indigo-500"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-300"
                }`}
              >
                {coin}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            <select
              value={sentFilter}
              onChange={(e) => setSentFilter(e.target.value)}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
            >
              <option value="">All Sentiments</option>
              <option value="bullish">Bullish Only</option>
              <option value="neutral">Neutral Only</option>
              <option value="bearish">Bearish Only</option>
            </select>
            {catalystFilter && (
              <button
                onClick={() => setCatalystFilter("")}
                className="rounded-full bg-[#EEF0FF] px-3 py-1 text-xs font-semibold text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-200"
              >
                {catalystFilter} ✕
              </button>
            )}
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          {loading && news.length === 0 ? (
            <div className="surface-card col-span-2 p-8 text-center text-sm text-slate-400">
              Loading latest news articles...
            </div>
          ) : (
            news.map((item) => (
              <a
                key={item.id}
                href={item.url}
                target="_blank"
                rel="noopener noreferrer"
                className="surface-card group flex flex-col justify-between p-5 transition hover:-translate-y-0.5 hover:border-indigo-200 hover:shadow-card dark:hover:border-indigo-500/40"
              >
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-[#4F56D9] dark:text-indigo-400">{item.source}</span>
                      {item.scored_by && item.scored_by !== "lexicon" && (
                        <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-600 dark:bg-indigo-500/20 dark:text-indigo-300">
                          Gemini
                        </span>
                      )}
                      <span className="text-slate-400">{new Date(item.published_at).toLocaleString()}</span>
                    </div>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 font-semibold uppercase ${sentimentBadge(
                        item.sentiment_label
                      )}`}
                    >
                      {item.sentiment_label} ({item.sentiment_score >= 0 ? "+" : ""}
                      {item.sentiment_score.toFixed(2)})
                    </span>
                  </div>

                  <h3 className="mt-2.5 text-sm font-semibold leading-snug text-[#181C25] group-hover:text-[#4F56D9] dark:text-slate-100 dark:group-hover:text-indigo-300">
                    {item.title}
                    <ExternalLink className="ml-1.5 inline h-3 w-3 opacity-50" />
                  </h3>

                  {item.ai_impact_note ? (
                    <p className="mt-1.5 rounded-lg bg-[#F6F7FF] px-2.5 py-1.5 text-xs text-slate-700 dark:bg-indigo-950/30 dark:text-slate-200">
                      <Sparkles className="mr-1 inline h-3 w-3 text-indigo-500" />
                      {item.ai_impact_note}
                    </p>
                  ) : item.summary ? (
                    <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                      {item.summary}
                    </p>
                  ) : null}
                </div>

                <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
                  {item.mentioned_coins.map((c) => (
                    <span
                      key={c}
                      className="rounded-md bg-[#EEF0FF] px-2 py-0.5 font-mono text-[10px] font-bold text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300"
                    >
                      ${c}
                    </span>
                  ))}
                  {item.catalysts.map((cat) => (
                    <span
                      key={cat}
                      className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                    >
                      {cat}
                    </span>
                  ))}
                </div>
              </a>
            ))
          )}
        </div>
      </div>

      {/* Gemini 4 Hydrogen AI Coin Deep-Dive Research Modal */}
      {deepDiveOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm">
          <div className="surface-card max-h-[88vh] w-full max-w-2xl overflow-y-auto p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <Sparkles className="h-5 w-5 text-[#4F56D9]" />
                  <h3 className="text-lg font-bold text-[#181C25] dark:text-white">
                    AI Coin Deep-Dive: {deepDiveSymbol}/USDT
                  </h3>
                  {deepDiveData && (
                    <span className="rounded-full bg-[#181C25] px-2.5 py-0.5 font-mono text-[10px] font-semibold text-white dark:bg-indigo-500">
                      {deepDiveData.model_used}
                    </span>
                  )}
                </div>
                <p className="mt-0.5 text-xs text-slate-400">
                  Structured multi-factor synthesis across 4h/1d TA, Fundamentals, Chain TVL, Whale Orderbook &amp; News
                </p>
              </div>
              <button
                onClick={() => setDeepDiveOpen(false)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {deepDiveLoading ? (
              <div className="flex flex-col items-center justify-center py-14 text-sm text-slate-500">
                <RefreshCw className="mb-3 h-6 w-6 animate-spin text-indigo-500" />
                Generating structured Gemini research report for {deepDiveSymbol}...
              </div>
            ) : deepDiveData ? (
              <div className="mt-5 space-y-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#F6F7FF] p-4 dark:bg-indigo-950/35">
                  <div>
                    <div className="text-[11px] font-semibold uppercase text-slate-400">Thesis</div>
                    <div className="mt-0.5 text-sm font-semibold text-[#181C25] dark:text-white">
                      {deepDiveData.report.headline}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full border px-3 py-1 font-bold uppercase ${sentimentBadge(
                        deepDiveData.overall_bias
                      )}`}
                    >
                      {deepDiveData.overall_bias.replace(/_/g, " ")}
                    </span>
                    <span className="rounded-full bg-white px-3 py-1 font-mono font-bold text-[#181C25] shadow-sm dark:bg-slate-800 dark:text-white">
                      Conviction {deepDiveData.conviction_score}/100
                    </span>
                  </div>
                </div>

                <div className="grid gap-3 md:grid-cols-3">
                  <div className="rounded-xl border border-slate-100 p-3.5 dark:border-slate-800">
                    <div className="font-semibold text-[#181C25] dark:text-white">Technical (4h/1d)</div>
                    <p className="mt-1 leading-relaxed text-slate-600 dark:text-slate-300">
                      {deepDiveData.report.technical_summary}
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-100 p-3.5 dark:border-slate-800">
                    <div className="font-semibold text-[#181C25] dark:text-white">Fundamental &amp; Whales</div>
                    <p className="mt-1 leading-relaxed text-slate-600 dark:text-slate-300">
                      {deepDiveData.report.fundamental_onchain_summary}
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-100 p-3.5 dark:border-slate-800">
                    <div className="font-semibold text-[#181C25] dark:text-white">News &amp; Catalysts</div>
                    <p className="mt-1 leading-relaxed text-slate-600 dark:text-slate-300">
                      {deepDiveData.report.sentiment_catalyst_summary}
                    </p>
                  </div>
                </div>

                <div className="grid gap-3 md:grid-cols-2">
                  <div className="rounded-xl bg-emerald-50/70 p-3.5 dark:bg-emerald-950/25">
                    <div className="font-semibold text-emerald-700 dark:text-emerald-300">Bull Case Triggers</div>
                    <ul className="mt-1.5 space-y-1 text-slate-700 dark:text-slate-200">
                      {deepDiveData.report.bull_case.map((b, i) => (
                        <li key={i}>+ {b}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="rounded-xl bg-rose-50/70 p-3.5 dark:bg-rose-950/25">
                    <div className="font-semibold text-rose-700 dark:text-rose-300">Bear / Invalidation Risks</div>
                    <ul className="mt-1.5 space-y-1 text-slate-700 dark:text-slate-200">
                      {deepDiveData.report.bear_case.map((b, i) => (
                        <li key={i}>- {b}</li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200/80 bg-slate-50/80 p-3.5 dark:border-slate-800 dark:bg-slate-900/60">
                  <div className="font-semibold text-[#181C25] dark:text-white">Key Levels &amp; Suggested Swing Template</div>
                  <p className="mt-1 text-slate-600 dark:text-slate-300">{deepDiveData.report.key_levels_context}</p>
                  <p className="mt-1.5 font-medium text-[#4F56D9] dark:text-indigo-300">
                    {deepDiveData.report.suggested_swing_approach}
                  </p>
                </div>

                <div className="flex items-center justify-between pt-1">
                  <button
                    onClick={() => void openDeepDive(deepDiveSymbol, true)}
                    className="pill-btn-light text-xs"
                  >
                    <RefreshCw className="h-3.5 w-3.5" /> Regenerate Fresh Report
                  </button>
                  <Link
                    href={`/dashboard/backtest?symbol=${encodeURIComponent(`${deepDiveSymbol}/USDT`)}`}
                    className="pill-btn-dark text-xs"
                  >
                    Backtest {deepDiveSymbol}/USDT →
                  </Link>
                </div>
              </div>
            ) : (
              <div className="py-10 text-center text-sm text-rose-500">
                Could not generate Deep-Dive report. Please try again.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
