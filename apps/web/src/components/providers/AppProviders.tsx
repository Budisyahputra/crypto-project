"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import {
  apiFetch,
  getStoredToken,
  setStoredToken,
  type BotSummary,
  type ExchangeConnectionItem,
  type StrategyTemplate,
  type UserProfile,
} from "@/lib/api";

interface AppContextValue {
  theme: "light" | "dark";
  toggleTheme: () => void;
  user: UserProfile | null;
  authReady: boolean;
  strategies: StrategyTemplate[];
  bots: BotSummary[];
  exchanges: ExchangeConnectionItem[];
  refreshWorkspace: () => Promise<void>;
  logout: () => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProviders({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [strategies, setStrategies] = useState<StrategyTemplate[]>([]);
  const [bots, setBots] = useState<BotSummary[]>([]);
  const [exchanges, setExchanges] = useState<ExchangeConnectionItem[]>([]);

  useEffect(() => {
    const saved = window.localStorage.getItem("swingpulse_theme");
    const nextTheme = saved === "dark" ? "dark" : "light";
    setTheme(nextTheme);
    document.documentElement.classList.toggle("dark", nextTheme === "dark");
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "light" ? "dark" : "light";
      window.localStorage.setItem("swingpulse_theme", next);
      document.documentElement.classList.toggle("dark", next === "dark");
      return next;
    });
  }, []);

  const refreshWorkspace = useCallback(async () => {
    if (!getStoredToken()) {
      setUser(null);
      setAuthReady(true);
      return;
    }
    try {
      const [me, strats, botList, exchList] = await Promise.all([
        apiFetch<UserProfile>("/api/v1/auth/me"),
        apiFetch<StrategyTemplate[]>("/api/v1/strategies"),
        apiFetch<BotSummary[]>("/api/v1/bots"),
        apiFetch<ExchangeConnectionItem[]>("/api/v1/exchanges"),
      ]);
      setUser(me);
      setStrategies(strats);
      setBots(botList);
      setExchanges(exchList);
    } catch {
      setStoredToken(null);
      setUser(null);
    } finally {
      setAuthReady(true);
    }
  }, []);

  useEffect(() => {
    void refreshWorkspace();
  }, [refreshWorkspace]);

  const logout = useCallback(() => {
    setStoredToken(null);
    setUser(null);
    setBots([]);
    setExchanges([]);
  }, []);

  return (
    <AppContext.Provider
      value={{
        theme,
        toggleTheme,
        user,
        authReady,
        strategies,
        bots,
        exchanges,
        refreshWorkspace,
        logout,
      }}
    >
      {children}
    </AppContext.Provider>
  );
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppProviders");
  return ctx;
}
