"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import {
  Activity,
  AlertOctagon,
  Bot,
  CandlestickChart,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Newspaper,
  Radar,
  Search,
  Shield,
  Sun,
  X,
} from "lucide-react";
import { useApp } from "@/components/providers/AppProviders";

const MENU_NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/dashboard/markets", label: "Market & Charts", icon: CandlestickChart },
  { href: "/dashboard/screener", label: "Swing Screener", icon: Radar },
  { href: "/dashboard/intelligence", label: "Intel & News", icon: Newspaper },
];

const TRADING_NAV = [
  { href: "/dashboard/backtest", label: "Backtest Studio", icon: FlaskConical },
  { href: "/dashboard/bots", label: "Paper & Live Bots", icon: Bot },
  { href: "/dashboard/security", label: "Exchanges & Security", icon: Shield },
];

export function DashboardShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, authReady, bots, theme, toggleTheme, logout } = useApp();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  useEffect(() => {
    if (authReady && !user) {
      router.replace("/login");
    }
  }, [authReady, user, router]);

  if (!authReady || !user) {
    return (
      <div className="bg-crystal-grid flex min-h-screen items-center justify-center">
        <div className="surface-card flex items-center gap-3 px-6 py-4 text-sm font-medium text-slate-600 dark:text-slate-300">
          <span className="h-2.5 w-2.5 animate-ping rounded-full bg-indigo-500" />
          Preparing SwingPulse Workspace...
        </div>
      </div>
    );
  }

  const initials = user.display_name
    .split(" ")
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const handleQuickSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const sym = searchQuery.trim().toUpperCase();
    if (!sym) return;
    const normalized = sym.includes("/") ? sym : `${sym}/USDT`;
    setSearchQuery("");
    router.push(`/dashboard/markets?symbol=${encodeURIComponent(normalized)}`);
  };

  const renderSidebarContent = () => (
    <div className="flex h-full flex-col justify-between">
      <div>
        {/* Brand Header */}
        <Link
          href="/"
          className="flex items-center gap-2.5 px-3 py-2 text-lg font-bold tracking-tight text-[#181C25] dark:text-white"
        >
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#181C25] text-white shadow-sm dark:bg-indigo-500">
            <Activity className="h-4 w-4" />
          </span>
          <span>SwingPulse</span>
        </Link>

        {/* Group 1: ANALYTICS */}
        <div className="mt-7">
          <p className="px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Analytics
          </p>
          <nav className="mt-2 space-y-1">
            {MENU_NAV.map((item) => {
              const active = pathname === item.href;
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                    active
                      ? "bg-[#EEF0FF] text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300"
                      : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-white"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Group 2: AUTOMATION */}
        <div className="mt-7">
          <p className="px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Auto Trading
          </p>
          <nav className="mt-2 space-y-1">
            {TRADING_NAV.map((item) => {
              const active = pathname === item.href;
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className={`flex items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                    active
                      ? "bg-[#EEF0FF] text-[#4F56D9] dark:bg-indigo-500/20 dark:text-indigo-300"
                      : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-white"
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{item.label}</span>
                  </span>
                  {item.href === "/dashboard/bots" && bots.length > 0 && (
                    <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[11px] font-semibold text-indigo-700 dark:bg-indigo-500/30 dark:text-indigo-200">
                      {bots.length}
                    </span>
                  )}
                </Link>
              );
            })}
          </nav>
        </div>
      </div>

      {/* Footer Theme Switch (inspired by Fynex sidebar footer) & Sign Out */}
      <div className="space-y-3 border-t border-slate-200/80 pt-4 dark:border-slate-800">
        <div className="flex items-center justify-between px-3">
          <span className="text-xs font-medium text-slate-500 dark:text-slate-400">Theme</span>
          <button
            type="button"
            onClick={toggleTheme}
            className="flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
          >
            {theme === "light" ? (
              <>
                <Sun className="h-3.5 w-3.5 text-amber-500" /> Light
              </>
            ) : (
              <>
                <Moon className="h-3.5 w-3.5 text-indigo-400" /> Dark
              </>
            )}
          </button>
        </div>

        <button
          type="button"
          onClick={() => {
            logout();
            router.push("/");
          }}
          className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium text-slate-500 transition hover:bg-rose-50 hover:text-rose-600 dark:text-slate-400 dark:hover:bg-rose-950/40 dark:hover:text-rose-400"
        >
          <LogOut className="h-4 w-4" /> Sign Out
        </button>
      </div>
    </div>
  );

  return (
    <div className="bg-crystal-grid min-h-screen w-full">
      <div className="flex min-h-screen w-full">
        {/* Desktop Sidebar */}
        <aside className="hidden w-64 shrink-0 border-r border-slate-200/80 bg-white/95 px-4 py-6 backdrop-blur dark:border-slate-800/80 dark:bg-[#0F1625]/95 lg:block">
          <div className="sticky top-6 h-[calc(100vh-3rem)]">{renderSidebarContent()}</div>
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div className="w-64 bg-white p-5 shadow-2xl dark:bg-[#0F1625]">
              <div className="mb-3 flex justify-end">
                <button
                  onClick={() => setMobileOpen(false)}
                  className="rounded-lg p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              <div className="h-[calc(100vh-5rem)]">{renderSidebarContent()}</div>
            </div>
            <div className="flex-1 bg-slate-900/40 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          </div>
        )}

        {/* Main Workspace Area */}
        <div className="flex min-w-0 flex-1 flex-col">
          {/* Top Bar (inspired by Crypto Crystal & Fynex clean header) */}
          <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/70 bg-white/80 px-5 py-3.5 backdrop-blur-md dark:border-slate-800/80 dark:bg-[#0B101B]/85 lg:px-8">
            <div className="flex items-center gap-3">
              <button
                onClick={() => setMobileOpen(true)}
                className="rounded-xl border border-slate-200 bg-white p-2 text-slate-600 lg:hidden dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
              >
                <Menu className="h-4 w-4" />
              </button>

              <div className="hidden items-center gap-2 rounded-full border border-slate-200/80 bg-slate-50/90 px-3 py-1 text-xs font-medium text-slate-600 sm:flex dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
                <span className="h-2 w-2 rounded-full bg-emerald-500" />
                <span>Spot Global · Binance · Bybit · OKX</span>
              </div>

              {user.global_kill_switch && (
                <Link
                  href="/dashboard/security"
                  className="flex items-center gap-1.5 rounded-full bg-rose-600 px-3 py-1 text-xs font-semibold text-white shadow-sm"
                >
                  <AlertOctagon className="h-3.5 w-3.5" /> KILL SWITCH ACTIVE
                </Link>
              )}
            </div>

            <div className="flex items-center gap-3">
              <form onSubmit={handleQuickSearch} className="relative hidden md:block">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Jump to pair (e.g. SOL)..."
                  className="w-56 rounded-full border border-slate-200 bg-slate-50/80 py-1.5 pl-8 pr-3 text-xs text-slate-700 outline-none transition focus:border-indigo-400 focus:bg-white dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                />
              </form>

              <Link
                href="/dashboard/backtest"
                className="pill-btn-dark hidden rounded-full px-4 py-1.5 text-xs sm:inline-flex"
              >
                Run Backtest
              </Link>

              <Link
                href="/dashboard/security"
                title={user.email}
                className="flex h-9 w-9 items-center justify-center rounded-full bg-[#EEF0FF] text-xs font-bold text-[#4F56D9] ring-1 ring-indigo-200/80 transition hover:ring-indigo-400 dark:bg-indigo-500/20 dark:text-indigo-200 dark:ring-indigo-500/40"
              >
                {initials}
              </Link>
            </div>
          </header>

          <main className="w-full flex-1 p-5 lg:px-8 lg:py-7 xl:px-10">{children}</main>
        </div>
      </div>
    </div>
  );
}
