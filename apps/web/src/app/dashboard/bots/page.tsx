"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowUpRight, Bot, Copy, Pause, Play, ShieldCheck, Trash2, Webhook } from "lucide-react";
import { apiFetch, type BotSummary, type WebhookEndpointItem } from "@/lib/api";
import { useApp } from "@/components/providers/AppProviders";

interface AuditLogItem {
  id: number;
  event_type: string;
  severity: string;
  summary: string;
  created_at: string;
}

export default function BotsPage() {
  const { bots, exchanges, refreshWorkspace } = useApp();
  const [promoteTarget, setPromoteTarget] = useState<BotSummary | null>(null);
  const [selectedConnId, setSelectedConnId] = useState<string>("");
  const [liveAllocUsd, setLiveAllocUsd] = useState<number>(250);
  const [keepShadow, setKeepShadow] = useState<boolean>(true);
  const [overrideDays, setOverrideDays] = useState<boolean>(true);
  const [acceptDisclaimer, setAcceptDisclaimer] = useState<boolean>(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [webhooks, setWebhooks] = useState<WebhookEndpointItem[]>([]);
  const [whBotId, setWhBotId] = useState<string>("");
  const [whLabel, setWhLabel] = useState("TradingView 4h Alert");
  const [createdWebhook, setCreatedWebhook] = useState<{
    webhook_path: string;
    secret_token: string;
    sample_tradingview_json: Record<string, string>;
  } | null>(null);

  useEffect(() => {
    void apiFetch<AuditLogItem[]>("/api/v1/bots/audit-logs")
      .then((logs) => setAuditLogs(logs.slice(0, 10)))
      .catch(() => null);
    void apiFetch<WebhookEndpointItem[]>("/api/v1/webhooks")
      .then(setWebhooks)
      .catch(() => null);
    if (!whBotId && bots.length > 0) {
      setWhBotId(bots[0].id);
    }
  }, [bots, whBotId]);

  const handleCreateWebhook = async () => {
    if (!whBotId) return;
    setError(null);
    try {
      const resp = await apiFetch<{
        webhook_path: string;
        secret_token: string;
        sample_tradingview_json: Record<string, string>;
      }>("/api/v1/webhooks", {
        method: "POST",
        body: JSON.stringify({ bot_instance_id: whBotId, label: whLabel }),
      });
      setCreatedWebhook(resp);
      const updated = await apiFetch<WebhookEndpointItem[]>("/api/v1/webhooks");
      setWebhooks(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create webhook");
    }
  };

  const handleAction = async (botId: string, action: "start" | "pause" | "archive") => {
    setBusyId(botId);
    setError(null);
    try {
      await apiFetch(`/api/v1/bots/${botId}/${action}`, { method: "POST" });
      await refreshWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Action ${action} failed`);
    } finally {
      setBusyId(null);
    }
  };

  const handlePromoteSubmit = async () => {
    if (!promoteTarget || !selectedConnId) return;
    setBusyId(promoteTarget.id);
    setError(null);
    setFeedback(null);
    try {
      await apiFetch(`/api/v1/bots/${promoteTarget.id}/promote-live`, {
        method: "POST",
        body: JSON.stringify({
          exchange_connection_id: selectedConnId,
          allocated_quote_usd: liveAllocUsd,
          keep_paper_shadow: keepShadow,
          override_min_paper_days: overrideDays,
          accept_live_risk_disclaimer: acceptDisclaimer,
        }),
      });
      setFeedback(`Promoted "${promoteTarget.name}" to LIVE Spot trading!`);
      setPromoteTarget(null);
      await refreshWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Live promotion blocked by safety gate");
    } finally {
      setBusyId(null);
    }
  };

  const matchingConnections = promoteTarget
    ? exchanges.filter(
        (c) => c.exchange_id === promoteTarget.exchange_id && c.mode !== "read_only" && c.status === "active"
      )
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
            Paper &amp; Live Auto-Trading Bots
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Two-speed Spot Swing engine with 7-Gate Risk Guard, Shadow Benchmarking &amp; Native Exchange SL
          </p>
        </div>

        <Link href="/dashboard/backtest" className="pill-btn-dark rounded-full text-xs">
          + New Bot via Backtest Studio
        </Link>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-700 dark:border-rose-500/40 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}
      {feedback && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-sm text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-950/40 dark:text-emerald-300">
          {feedback}
        </div>
      )}

      {bots.length === 0 ? (
        <div className="surface-card flex flex-col items-center justify-center p-12 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#EEF0FF] text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300">
            <Bot className="h-6 w-6" />
          </div>
          <h2 className="mt-4 text-base font-semibold text-[#181C25] dark:text-white">
            No active Paper or Live bots yet
          </h2>
          <p className="mt-1 max-w-md text-xs text-slate-500 dark:text-slate-400">
            Validate a template strategy in Backtest Studio first, then deploy it to Paper Trading with one click.
          </p>
          <Link href="/dashboard/backtest" className="pill-btn-dark mt-5 rounded-full text-xs">
            Open Backtest Studio
          </Link>
        </div>
      ) : (
        <div className="grid gap-5 md:grid-cols-2">
          {bots.map((bot) => {
            const isRunning =
              bot.lifecycle_status === "paper_running" || bot.lifecycle_status === "live_running";
            return (
              <div key={bot.id} className="surface-card p-5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase ${
                          bot.execution_mode === "live"
                            ? "bg-rose-50 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300"
                            : "bg-[#EEF0FF] text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300"
                        }`}
                      >
                        {bot.execution_mode}
                      </span>
                      <span className="text-xs font-medium uppercase text-slate-400">
                        {bot.exchange_id} · {bot.symbol} · {bot.timeframe}
                      </span>
                    </div>
                    <h3 className="mt-1.5 text-base font-semibold text-[#181C25] dark:text-white">
                      {bot.name}
                    </h3>
                  </div>

                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      isRunning
                        ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                        : "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400"
                    }`}
                  >
                    {bot.lifecycle_status}
                  </span>
                </div>

                <div className="mt-4 grid grid-cols-3 gap-3 rounded-xl bg-slate-50/90 p-3.5 text-xs dark:bg-slate-900/70">
                  <div>
                    <div className="text-slate-400">Allocated</div>
                    <div className="mt-0.5 font-mono font-bold text-[#181C25] dark:text-white">
                      ${bot.allocated_quote_usd.toFixed(0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Realized PnL</div>
                    <div
                      className={`mt-0.5 font-mono font-bold ${
                        bot.realized_pnl_usd >= 0
                          ? "text-emerald-600 dark:text-emerald-400"
                          : "text-rose-600 dark:text-rose-400"
                      }`}
                    >
                      {bot.realized_pnl_usd >= 0 ? "+" : ""}${bot.realized_pnl_usd.toFixed(2)}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Risk Guard</div>
                    <div className="mt-0.5 font-mono font-medium text-slate-700 dark:text-slate-200">
                      SL {bot.stop_loss_pct}% · DD {bot.max_drawdown_pct}%
                    </div>
                  </div>
                </div>

                {bot.pause_reason && (
                  <p className="mt-2.5 text-xs text-amber-600 dark:text-amber-300">
                    Note: {bot.pause_reason}
                  </p>
                )}

                <div className="mt-4 flex flex-wrap items-center gap-2">
                  {isRunning ? (
                    <button
                      onClick={() => void handleAction(bot.id, "pause")}
                      disabled={busyId === bot.id}
                      className="pill-btn-light rounded-xl px-3 py-1.5 text-xs"
                    >
                      <Pause className="h-3.5 w-3.5 text-amber-500" /> Pause
                    </button>
                  ) : (
                    <button
                      onClick={() => void handleAction(bot.id, "start")}
                      disabled={busyId === bot.id}
                      className="pill-btn-light rounded-xl px-3 py-1.5 text-xs"
                    >
                      <Play className="h-3.5 w-3.5 text-emerald-500" /> Resume
                    </button>
                  )}

                  {bot.execution_mode === "paper" && (
                    <button
                      onClick={() => {
                        setPromoteTarget(bot);
                        setLiveAllocUsd(Math.min(bot.allocated_quote_usd, 250));
                        setSelectedConnId("");
                        setAcceptDisclaimer(false);
                      }}
                      className="pill-btn-dark rounded-xl px-3.5 py-1.5 text-xs"
                    >
                      <ArrowUpRight className="h-3.5 w-3.5" /> Promote to Live
                    </button>
                  )}

                  <button
                    onClick={() => void handleAction(bot.id, "archive")}
                    disabled={busyId === bot.id}
                    className="ml-auto inline-flex items-center gap-1 rounded-xl px-2.5 py-1.5 text-xs text-slate-400 hover:bg-rose-50 hover:text-rose-600 dark:hover:bg-rose-950/30 dark:hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Archive
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* TradingView Alert Webhooks Manager */}
      <div className="surface-card space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Webhook className="h-4 w-4 text-[#4F56D9] dark:text-indigo-400" />
            <h2 className="text-sm font-semibold text-[#181C25] dark:text-white">
              TradingView Alert Webhooks (Routed via 7-Gate Risk Guard)
            </h2>
          </div>
          <span className="text-[11px] text-slate-400">HMAC Secret Verified · 15s Burst Dedup</span>
        </div>

        <div className="grid gap-3 md:grid-cols-3">
          <select
            value={whBotId}
            onChange={(e) => setWhBotId(e.target.value)}
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
          >
            <option value="">Select target Paper/Live bot...</option>
            {bots.map((b) => (
              <option key={b.id} value={b.id}>
                [{b.execution_mode.toUpperCase()}] {b.name} ({b.symbol})
              </option>
            ))}
          </select>
          <input
            value={whLabel}
            onChange={(e) => setWhLabel(e.target.value)}
            placeholder="Webhook Label"
            className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
          />
          <button
            onClick={() => void handleCreateWebhook()}
            disabled={!whBotId}
            className="pill-btn-dark text-xs"
          >
            Generate TradingView Webhook
          </button>
        </div>

        {createdWebhook && (
          <div className="rounded-xl border border-indigo-200 bg-[#F6F7FF] p-4 text-xs dark:border-indigo-500/30 dark:bg-indigo-950/30">
            <div className="flex items-center justify-between font-semibold text-[#4F56D9] dark:text-indigo-300">
              <span>New Webhook Ready (Copy Secret Now)</span>
              <button
                onClick={() =>
                  void navigator.clipboard.writeText(JSON.stringify(createdWebhook.sample_tradingview_json, null, 2))
                }
                className="inline-flex items-center gap-1 rounded bg-white px-2 py-0.5 text-[11px] text-slate-700 shadow-sm dark:bg-slate-800 dark:text-slate-200"
              >
                <Copy className="h-3 w-3" /> Copy Alert JSON
              </button>
            </div>
            <div className="mt-2 font-mono text-[11px] text-slate-700 dark:text-slate-200">
              POST {createdWebhook.webhook_path}
            </div>
            <pre className="mt-2 overflow-x-auto rounded-lg bg-white p-2.5 font-mono text-[11px] text-slate-700 dark:bg-slate-950 dark:text-slate-200">
              {JSON.stringify(createdWebhook.sample_tradingview_json, null, 2)}
            </pre>
          </div>
        )}

        {webhooks.length > 0 && (
          <div className="divide-y divide-slate-100 text-xs dark:divide-slate-800">
            {webhooks.map((w) => (
              <div key={w.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div>
                  <span className="font-semibold text-[#181C25] dark:text-white">{w.label}</span>{" "}
                  <span className="text-slate-400">→ {w.bot_name} ({w.symbol})</span>
                  <div className="font-mono text-[11px] text-slate-400">{w.webhook_path}</div>
                </div>
                <div className="flex items-center gap-3">
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                    Triggers: {w.trigger_count}
                  </span>
                  <button
                    onClick={async () => {
                      await apiFetch(`/api/v1/webhooks/${w.id}`, { method: "DELETE" });
                      setWebhooks((prev) => prev.filter((x) => x.id !== w.id));
                    }}
                    className="text-slate-400 hover:text-rose-600"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Risk & Execution Audit Log */}
      <div className="surface-card p-5">
        <h2 className="text-sm font-semibold text-[#181C25] dark:text-white">
          Recent Risk Guard &amp; Execution Audit Trail
        </h2>
        {auditLogs.length === 0 ? (
          <p className="mt-2 text-xs text-slate-400">
            All signal triggers, Risk Guard rejections, order fills, and reconciliations will appear here.
          </p>
        ) : (
          <div className="mt-3 divide-y divide-slate-100 text-xs dark:divide-slate-800">
            {auditLogs.map((log) => (
              <div key={log.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                      log.severity === "critical"
                        ? "bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300"
                        : log.severity === "warn"
                        ? "bg-amber-100 text-amber-700 dark:bg-amber-500/20 dark:text-amber-300"
                        : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                    }`}
                  >
                    {log.event_type}
                  </span>
                  <span className="text-slate-700 dark:text-slate-200">{log.summary}</span>
                </div>
                <span className="text-[11px] text-slate-400">
                  {new Date(log.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Promote to Live Safety Modal */}
      {promoteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm">
          <div className="surface-card w-full max-w-lg p-6 shadow-2xl">
            <div className="flex items-center gap-2 text-emerald-600 dark:text-emerald-400">
              <ShieldCheck className="h-5 w-5" />
              <h3 className="text-lg font-semibold text-[#181C25] dark:text-white">
                Promote Paper Bot to Live Spot
              </h3>
            </div>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              Non-custodial Spot execution on {promoteTarget.exchange_id.toUpperCase()} ({promoteTarget.symbol}).
              System re-verifies 2FA and confirms Withdrawals are DISABLED before activation.
            </p>

            <div className="mt-4 space-y-3.5 text-sm">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-500">
                  Verified Trade-Only Exchange Key ({promoteTarget.exchange_id.toUpperCase()})
                </label>
                <select
                  value={selectedConnId}
                  onChange={(e) => setSelectedConnId(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                >
                  <option value="">Select verified API key...</option>
                  {matchingConnections.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} ({c.mode}, ...{c.api_key_last4})
                    </option>
                  ))}
                </select>
                {matchingConnections.length === 0 && (
                  <p className="mt-1 text-xs text-amber-600 dark:text-amber-300">
                    Connect a Trade-Only {promoteTarget.exchange_id.toUpperCase()} key in Exchanges &amp; Security first.
                  </p>
                )}
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-500">Live Capital Cap (USDT)</label>
                <input
                  type="number"
                  value={liveAllocUsd}
                  onChange={(e) => setLiveAllocUsd(Number(e.target.value))}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 font-mono text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                />
              </div>

              <label className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-300">
                <input type="checkbox" checked={keepShadow} onChange={(e) => setKeepShadow(e.target.checked)} className="mt-0.5" />
                Keep Paper Bot running in parallel as a Shadow Benchmark (measures real slippage)
              </label>

              <label className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-300">
                <input type="checkbox" checked={overrideDays} onChange={(e) => setOverrideDays(e.target.checked)} className="mt-0.5" />
                Override 7-day Paper Trading minimum runtime guardrail
              </label>

              <label className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-950/30 dark:text-amber-200">
                <input type="checkbox" checked={acceptDisclaimer} onChange={(e) => setAcceptDisclaimer(e.target.checked)} className="mt-0.5" />
                I understand SwingPulse is non-custodial automation software, does not guarantee profits, and all Spot risk remains solely mine.
              </label>
            </div>

            <div className="mt-6 flex justify-end gap-2">
              <button onClick={() => setPromoteTarget(null)} className="pill-btn-light text-xs">
                Cancel
              </button>
              <button
                onClick={() => void handlePromoteSubmit()}
                disabled={!selectedConnId || !acceptDisclaimer || busyId === promoteTarget.id}
                className="pill-btn-dark text-xs"
              >
                Confirm &amp; Activate Live Bot
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
