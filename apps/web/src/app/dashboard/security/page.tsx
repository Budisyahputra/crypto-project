"use client";

import { useEffect, useState } from "react";
import { AlertOctagon, CheckCircle2, KeyRound, ShieldAlert, Trash2 } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useApp } from "@/components/providers/AppProviders";

interface RebateSummary {
  total_volume_usd: number;
  total_estimated_rebate_usd: number;
}

export default function SecurityPage() {
  const { user, exchanges, refreshWorkspace } = useApp();
  const [exchangeId, setExchangeId] = useState<"binance" | "bybit" | "okx">("binance");
  const [label, setLabel] = useState("Main Spot Key");
  const [mode, setMode] = useState<"trade_only" | "read_only" | "testnet">("trade_only");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [passphrase, setPassphrase] = useState("");
  const [telegramChatId, setTelegramChatId] = useState(user?.telegram_chat_id || "");
  const [totpSecret, setTotpSecret] = useState<string | null>(null);
  const [totpCode, setTotpCode] = useState("");
  const [rebate, setRebate] = useState<RebateSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    setTelegramChatId(user?.telegram_chat_id || "");
    void apiFetch<RebateSummary>("/api/v1/billing/broker-rebates/summary")
      .then(setRebate)
      .catch(() => null);
  }, [user]);

  if (!user) return null;

  const handleAddExchange = async () => {
    setError(null);
    setNotice(null);
    try {
      await apiFetch("/api/v1/exchanges", {
        method: "POST",
        body: JSON.stringify({
          exchange_id: exchangeId,
          label,
          mode,
          api_key: apiKey,
          api_secret: apiSecret,
          passphrase: exchangeId === "okx" ? passphrase : null,
        }),
      });
      setApiKey("");
      setApiSecret("");
      setPassphrase("");
      setNotice(`Verified & AES-256-GCM encrypted ${exchangeId.toUpperCase()} API key.`);
      await refreshWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Exchange verification failed");
    }
  };

  const handleSetup2FA = async () => {
    setError(null);
    const resp = await apiFetch<{ secret: string }>("/api/v1/auth/2fa/setup", { method: "POST" });
    setTotpSecret(resp.secret);
  };

  const handleVerify2FA = async () => {
    setError(null);
    try {
      await apiFetch("/api/v1/auth/2fa/verify", {
        method: "POST",
        body: JSON.stringify({ code: totpCode }),
      });
      setTotpSecret(null);
      setTotpCode("");
      setNotice("2FA (TOTP) enabled on your account.");
      await refreshWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid TOTP code");
    }
  };

  const handleKillSwitch = async () => {
    await apiFetch("/api/v1/auth/kill-switch", {
      method: "POST",
      body: JSON.stringify({ enabled: !user.global_kill_switch }),
    });
    await refreshWorkspace();
  };

  const handleSaveTelegram = async () => {
    await apiFetch("/api/v1/auth/settings", {
      method: "PATCH",
      body: JSON.stringify({ telegram_chat_id: telegramChatId }),
    });
    setNotice("Telegram Chat ID saved.");
    await refreshWorkspace();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
          Exchanges, Security &amp; Risk Controls
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Non-custodial Trade-Only API enforcement, AES-256-GCM envelope encryption, 2FA, Telegram &amp; Broker Rebates
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-700 dark:border-rose-500/40 dark:bg-rose-950/40 dark:text-rose-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-sm text-emerald-700 dark:border-emerald-500/40 dark:bg-emerald-950/40 dark:text-emerald-300">
          {notice}
        </div>
      )}

      {/* Emergency Global Kill Switch */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-rose-200 bg-rose-50/80 p-5 dark:border-rose-500/30 dark:bg-rose-950/25">
        <div className="flex items-start gap-3">
          <AlertOctagon className="mt-0.5 h-6 w-6 text-rose-600 dark:text-rose-400" />
          <div>
            <h2 className="font-semibold text-[#181C25] dark:text-white">Emergency Global Kill Switch</h2>
            <p className="text-xs text-slate-600 dark:text-slate-300">
              Immediately halts all new Paper &amp; Live orders and pauses active bots across Binance, Bybit, and OKX.
            </p>
          </div>
        </div>
        <button
          onClick={() => void handleKillSwitch()}
          className={`rounded-xl px-5 py-2.5 text-xs font-bold text-white shadow-sm transition ${
            user.global_kill_switch
              ? "bg-emerald-600 hover:bg-emerald-500"
              : "bg-rose-600 hover:bg-rose-500"
          }`}
        >
          {user.global_kill_switch ? "Disable Kill Switch (Resume)" : "ACTIVATE KILL SWITCH"}
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Connect Exchange API */}
        <div className="surface-card space-y-3.5 p-6">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-[#4F56D9] dark:text-indigo-400" />
            <h2 className="font-semibold text-[#181C25] dark:text-white">
              Connect Global CEX API (Non-Custodial)
            </h2>
          </div>

          <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800 dark:border-amber-500/30 dark:bg-amber-950/30 dark:text-amber-200">
            <ShieldAlert className="mr-1 inline h-4 w-4" />
            Withdrawal permissions MUST be disabled. Every Trade-Only key is verified live before encryption.
          </div>

          <div className="grid grid-cols-2 gap-3 text-sm">
            <select
              value={exchangeId}
              onChange={(e) => setExchangeId(e.target.value as "binance" | "bybit" | "okx")}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            >
              <option value="binance">Binance Spot</option>
              <option value="bybit">Bybit Spot</option>
              <option value="okx">OKX Spot</option>
            </select>
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as "trade_only" | "read_only" | "testnet")}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            >
              <option value="trade_only">Trade-Only (No Withdraw)</option>
              <option value="testnet">Exchange Testnet</option>
              <option value="read_only">Read-Only</option>
            </select>
          </div>

          <input
            placeholder="Label (e.g. Binance Main Spot)"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
          />
          <input
            placeholder="API Key"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
          />
          <input
            type="password"
            placeholder="API Secret"
            value={apiSecret}
            onChange={(e) => setApiSecret(e.target.value)}
            className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
          />
          {exchangeId === "okx" && (
            <input
              type="password"
              placeholder="OKX Passphrase"
              value={passphrase}
              onChange={(e) => setPassphrase(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
          )}

          <button onClick={() => void handleAddExchange()} className="pill-btn-dark w-full py-2.5">
            Verify Permissions &amp; Encrypt Key
          </button>
        </div>

        {/* 2FA, Telegram & Broker Rebate Card */}
        <div className="space-y-5">
          <div className="surface-card space-y-5 p-6">
            <div>
              <h2 className="font-semibold text-[#181C25] dark:text-white">
                Two-Factor Authentication (TOTP 2FA)
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                Required before promoting Paper Bots to Live Spot execution.
              </p>
              {user.is_2fa_enabled ? (
                <div className="mt-3 flex items-center gap-2 text-sm font-medium text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="h-4 w-4" /> 2FA Authenticator is active.
                </div>
              ) : totpSecret ? (
                <div className="mt-3 space-y-2.5">
                  <div className="rounded-xl bg-[#F6F7FF] p-3 font-mono text-xs text-[#4F56D9] dark:bg-indigo-950/40 dark:text-indigo-200">
                    Secret: {totpSecret}
                  </div>
                  <div className="flex gap-2">
                    <input
                      placeholder="6-digit TOTP code"
                      value={totpCode}
                      onChange={(e) => setTotpCode(e.target.value)}
                      className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                    />
                    <button onClick={() => void handleVerify2FA()} className="pill-btn-dark text-xs">
                      Verify
                    </button>
                  </div>
                </div>
              ) : (
                <button onClick={() => void handleSetup2FA()} className="pill-btn-light mt-3 text-xs">
                  Enable 2FA Authenticator
                </button>
              )}
            </div>

            <div className="border-t border-slate-100 pt-4 dark:border-slate-800">
              <h2 className="font-semibold text-[#181C25] dark:text-white">Telegram Real-Time Alerts</h2>
              <p className="mt-1 text-xs text-slate-500">
                Instant alerts for Screener setups, fills, Trailing SL exits, and circuit breakers.
              </p>
              <div className="mt-3 flex gap-2">
                <input
                  placeholder="Telegram Chat ID"
                  value={telegramChatId}
                  onChange={(e) => setTelegramChatId(e.target.value)}
                  className="flex-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-[#181C25] dark:border-slate-700 dark:bg-slate-900 dark:text-white"
                />
                <button onClick={() => void handleSaveTelegram()} className="pill-btn-dark text-xs">
                  Save
                </button>
              </div>
            </div>
          </div>

          <div className="rounded-2xl bg-gradient-to-br from-[#858DF7] to-[#6FB8F8] p-5 text-white shadow-soft">
            <div className="text-xs font-medium text-white/85">
              Exchange Broker Rebate Volume (Live Filled Spot)
            </div>
            <div className="mt-2 flex items-baseline justify-between">
              <span className="font-mono text-2xl font-bold">
                ${(rebate?.total_volume_usd ?? 0).toLocaleString(undefined, { maximumFractionDigits: 2 })}
              </span>
              <span className="rounded-full bg-white/20 px-2.5 py-0.5 font-mono text-xs font-semibold">
                Est. Rebate ${(rebate?.total_estimated_rebate_usd ?? 0).toFixed(2)}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Connected Exchange Keys */}
      <div className="surface-card p-6">
        <h2 className="mb-3 text-sm font-semibold text-[#181C25] dark:text-white">
          Connected Exchange Keys
        </h2>
        {exchanges.length === 0 ? (
          <p className="text-xs text-slate-400">
            No API keys connected yet — Paper Trading works without API keys.
          </p>
        ) : (
          <div className="space-y-2.5">
            {exchanges.map((c) => (
              <div
                key={c.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50/80 px-4 py-3 text-sm dark:border-slate-800 dark:bg-slate-900/60"
              >
                <div>
                  <span className="font-bold uppercase text-[#4F56D9] dark:text-indigo-400">
                    {c.exchange_id}
                  </span>{" "}
                  <span className="font-medium text-[#181C25] dark:text-white">{c.label}</span>{" "}
                  <span className="font-mono text-xs text-slate-400">(****{c.api_key_last4})</span>
                </div>
                <div className="flex items-center gap-3 text-xs">
                  <span className="rounded-full bg-slate-200/70 px-2.5 py-0.5 font-medium uppercase text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                    {c.mode}
                  </span>
                  {c.withdraw_disabled_verified && (
                    <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                      Withdraw Disabled ✓
                    </span>
                  )}
                  <button
                    onClick={async () => {
                      await apiFetch(`/api/v1/exchanges/${c.id}`, { method: "DELETE" });
                      await refreshWorkspace();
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
    </div>
  );
}
