"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Activity, ArrowLeft, ShieldCheck } from "lucide-react";
import { apiFetch, setStoredToken } from "@/lib/api";
import { useApp } from "@/components/providers/AppProviders";

export default function LoginPage() {
  const router = useRouter();
  const { user, refreshWorkspace } = useApp();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("owner@localhost.dev");
  const [password, setPassword] = useState("OwnerPass123!");
  const [displayName, setDisplayName] = useState("Swing Trader");
  const [totpCode, setTotpCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      router.replace("/dashboard");
    }
  }, [user, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const path = mode === "login" ? "/api/v1/auth/login" : "/api/v1/auth/register";
      const body =
        mode === "login"
          ? { email, password, totp_code: totpCode || null }
          : { email, password, display_name: displayName };
      const resp = await apiFetch<{ access_token: string }>(path, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setStoredToken(resp.access_token);
      await refreshWorkspace();
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="bg-crystal-grid flex min-h-screen flex-col items-center justify-center px-4 py-10">
      <div className="mb-6 w-full max-w-md">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 transition hover:text-[#181C25] dark:text-slate-400 dark:hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to SwingPulse Home
        </Link>
      </div>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="surface-card w-full max-w-md space-y-5 p-8 shadow-card"
      >
        <div className="text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#181C25] text-white shadow-sm dark:bg-indigo-500">
            <Activity className="h-5 w-5" />
          </div>
          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-[#181C25] dark:text-white">
            {mode === "login" ? "Welcome back" : "Create Explorer account"}
          </h1>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            Non-custodial Spot Swing Analytics &amp; Auto-Trading Workspace
          </p>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700 dark:border-rose-500/40 dark:bg-rose-950/40 dark:text-rose-300">
            {error}
          </div>
        )}

        <div className="space-y-3.5">
          {mode === "register" && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                Display Name
              </label>
              <input
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm text-[#181C25] outline-none transition focus:border-indigo-400 focus:bg-white dark:border-slate-700 dark:bg-slate-900 dark:text-white"
              />
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              Email Address
            </label>
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm text-[#181C25] outline-none transition focus:border-indigo-400 focus:bg-white dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
              Password
            </label>
            <input
              required
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm text-[#181C25] outline-none transition focus:border-indigo-400 focus:bg-white dark:border-slate-700 dark:bg-slate-900 dark:text-white"
            />
          </div>

          {mode === "login" && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                2FA Authenticator Code <span className="text-slate-400">(optional)</span>
              </label>
              <input
                placeholder="6-digit TOTP if enabled"
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-sm text-[#181C25] outline-none transition focus:border-indigo-400 focus:bg-white dark:border-slate-700 dark:bg-slate-900 dark:text-white"
              />
            </div>
          )}
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="pill-btn-dark w-full py-2.5 text-sm font-semibold"
        >
          {submitting
            ? "Signing in..."
            : mode === "login"
            ? "Sign In to Dashboard"
            : "Create Free Account"}
        </button>

        <div className="flex items-center justify-center gap-1.5 rounded-xl bg-slate-50 px-3 py-2 text-[11px] text-slate-500 dark:bg-slate-900 dark:text-slate-400">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
          Encrypted AES-256-GCM · Non-Custodial API Architecture
        </div>

        <button
          type="button"
          onClick={() => setMode(mode === "login" ? "register" : "login")}
          className="w-full text-center text-xs font-medium text-[#4F56D9] hover:underline dark:text-indigo-400"
        >
          {mode === "login"
            ? "Don't have an account? Register for Explorer Free"
            : "Already have an account? Sign in"}
        </button>
      </form>
    </div>
  );
}
