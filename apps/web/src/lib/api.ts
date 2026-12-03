const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

export const WS_BASE =
  process.env.NEXT_PUBLIC_WS_URL?.replace(/\/$/, "") || "ws://localhost:8000";

const TOKEN_STORAGE_KEY = "swingpulse_access_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof body?.detail === "string"
        ? body.detail
        : `Request failed with status ${res.status}`;
    throw new Error(detail);
  }
  return body as T;
}

export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  role: string;
  is_2fa_enabled: boolean;
  global_kill_switch: boolean;
  telegram_chat_id: string | null;
  risk_disclaimer_at: string | null;
}

export interface CandlePoint {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema_20?: number | null;
  ema_50?: number | null;
  ema_200?: number | null;
  rsi_14?: number | null;
  macd_hist?: number | null;
  atr_14?: number | null;
}

export interface ScreenerRow {
  computed_at: string;
  exchange_id: string;
  symbol: string;
  timeframe: string;
  close_price: number;
  rsi_14: number | null;
  ema_20: number | null;
  ema_50: number | null;
  ema_200: number | null;
  macd_hist: number | null;
  atr_pct: number | null;
  adx_14: number | null;
  volume_ratio_20: number | null;
  trend_regime: "uptrend" | "downtrend" | "ranging" | null;
  swing_score: number;
}

export interface StrategyTemplate {
  id: string;
  slug: string;
  name: string;
  description: string;
  strategy_type: string;
  default_timeframe: string;
  default_params_json: Record<string, number>;
}

export interface BacktestTradeItem {
  entry_time: string;
  exit_time: string;
  entry_price: number;
  exit_price: number;
  quantity: number;
  pnl_usd: number;
  pnl_pct: number;
  fees_usd: number;
  hold_hours: number;
  close_reason: string;
}

export interface BacktestResult {
  id: string;
  strategy_id: string;
  exchange_id: string;
  symbols: string[];
  timeframe: string;
  initial_capital_usd: number;
  total_return_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  profit_factor: number;
  total_trades: number;
  avg_hold_hours: number;
  params_snapshot: Record<string, unknown>;
  created_at: string;
  report?: {
    final_equity_usd: number;
    equity_curve: { time: number; equity: number }[];
    trades: BacktestTradeItem[];
  };
}

export interface BotSummary {
  id: string;
  name: string;
  strategy_id: string;
  exchange_id: string;
  symbol: string;
  timeframe: string;
  execution_mode: "paper" | "live";
  lifecycle_status: string;
  promoted_from_bot_id: string | null;
  allocated_quote_usd: number;
  stop_loss_pct: number;
  take_profit_pct: number | null;
  trailing_stop_pct: number | null;
  max_daily_loss_pct: number;
  max_drawdown_pct: number;
  realized_pnl_usd: number;
  closed_trades: number;
  has_open_position: boolean;
  open_position: {
    entry_price_avg: number;
    quantity: number;
    stop_loss_price: number | null;
    take_profit_price: number | null;
  } | null;
  pause_reason: string | null;
  started_at: string | null;
  created_at: string;
}

export interface ExchangeConnectionItem {
  id: string;
  exchange_id: "binance" | "bybit" | "okx";
  label: string;
  mode: "read_only" | "trade_only" | "testnet";
  api_key_last4: string;
  withdraw_disabled_verified: boolean;
  ip_whitelist_verified: boolean;
  status: string;
  last_verified_at: string | null;
  created_at: string;
}

export interface AISwingBriefStructured {
  headline: string;
  regime_verdict: string;
  swing_stance: string;
  executive_summary: string;
  key_risks: string[];
  action_checklist: string[];
  model_used?: string;
}

export interface IntelligenceOverview {
  captured_at: string;
  fear_greed_value: number | null;
  fear_greed_label: string | null;
  fng_history: { timestamp: number; value: number; label: string }[];
  total_market_cap_usd: number | null;
  total_volume_24h_usd: number | null;
  btc_dominance_pct: number | null;
  eth_dominance_pct: number | null;
  market_cap_change_24h: number | null;
  total_defi_tvl_usd: number | null;
  top_chains: { name: string; token_symbol: string | null; tvl_usd: number }[];
  news_sentiment_score: number;
  news_sentiment_label: "bullish" | "neutral" | "bearish";
  sentiment_breakdown: {
    bullish: number;
    neutral: number;
    bearish: number;
    total_48h: number;
    ai_scored?: number;
  };
  top_catalysts: { name: string; count: number }[];
  ai_market_brief: string | null;
  ai_brief_structured?: AISwingBriefStructured | null;
}

export interface NewsArticleItem {
  id: string;
  source: string;
  title: string;
  summary: string | null;
  url: string;
  published_at: string;
  sentiment_label: "bullish" | "neutral" | "bearish";
  sentiment_score: number;
  mentioned_coins: string[];
  catalysts: string[];
  ai_impact_note?: string | null;
  scored_by?: string;
}

export interface OnchainWhaleMetrics {
  captured_at: string;
  total_stablecoin_mcap_usd: number | null;
  stablecoin_7d_change_usd: number | null;
  stablecoin_7d_change_pct: number | null;
  dex_volume_24h_usd: number | null;
  dex_volume_change_7d_pct: number | null;
  deriv_open_interest_btc: number | null;
  deriv_volume_24h_btc: number | null;
  btc_mempool_fastest_sat: number | null;
  btc_mempool_hour_sat: number | null;
  top_stablecoins: {
    symbol: string;
    name: string;
    supply_usd: number;
    change_7d_usd: number;
    change_7d_pct: number;
  }[];
  top_deriv_venues: {
    name: string;
    open_interest_btc: number;
    volume_24h_btc: number;
    perpetual_pairs: number;
  }[];
  orderbook_whales: {
    symbol: string;
    bid_depth_usd: number;
    ask_depth_usd: number;
    imbalance_pct: number;
    pressure: "bid_wall_support" | "ask_wall_resistance" | "balanced";
    largest_bid_wall: { price: number; notional_usd: number };
    largest_ask_wall: { price: number; notional_usd: number };
  }[];
}

export interface CoinDeepDiveResponse {
  id: string;
  symbol: string;
  model_used: string;
  overall_bias: "bullish" | "neutral" | "bearish" | "cautious_accumulation";
  conviction_score: number;
  cached: boolean;
  created_at: string;
  report: {
    symbol: string;
    overall_bias: string;
    conviction_score: number;
    headline: string;
    technical_summary: string;
    fundamental_onchain_summary: string;
    sentiment_catalyst_summary: string;
    bull_case: string[];
    bear_case: string[];
    key_levels_context: string;
    suggested_swing_approach: string;
  };
}

export interface WebhookEndpointItem {
  id: string;
  bot_instance_id: string;
  bot_name: string;
  symbol: string;
  exchange_id: string;
  execution_mode: string;
  label: string;
  webhook_key: string;
  webhook_path: string;
  secret_preview: string;
  is_active: boolean;
  trigger_count: number;
  last_triggered_at: string | null;
  created_at: string;
}

export interface CoinFundamentalItem {
  symbol: string;
  name: string;
  price_usd: number;
  market_cap_usd: number | null;
  fdv_usd: number | null;
  mc_fdv_ratio: number | null;
  volume_24h_usd: number | null;
  price_change_24h_pct: number | null;
  price_change_7d_pct: number | null;
  ath_usd: number | null;
  ath_change_pct: number | null;
  chain_tvl_usd: number | null;
  news_sentiment_score: number;
  news_mentions_24h: number;
  ta_4h_regime: string | null;
  ta_4h_rsi: number | null;
  ta_4h_swing_score: number | null;
  updated_at: string;
}
