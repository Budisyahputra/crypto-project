# SwingPulse Crypto — Global Spot Intelligence & Swing Auto-Trading

Platform analisis cryptocurrency (*Multi-Factor Intelligence*) dan auto-trading **Spot Swing** (*non-custodial*) berbasis **Docker + Python (FastAPI, CCXT, TimescaleDB, Redis, `google-genai`) + Next.js (TradingView Lightweight Charts)** yang mendukung **Binance, Bybit, dan OKX Spot**.

Dirancang untuk pemakaian dan validasi pribadi terlebih dahulu (*dogfooding*), namun arsitektur & skema database sejak hari pertama sudah siap rilis menjadi **Global Freemium SaaS + Exchange Broker Rebate**.

---

## Fitur Utama

1. **Multi-Exchange Spot Data & Swing Screener (`Binance`, `Bybit`, `OKX`)**:
   - Ingestor otomatis backfill & live polling OHLCV (`15m`, `1h`, `4h`, `1d`) ke **PostgreSQL 16 + TimescaleDB** (*hypertables*, kompresi otomatis, dan *continuous aggregate* `ohlcv_4h_cagg`) serta cache ticker live di Redis.
   - Indikator TA vektorisasi (`EMA 20/50/200`, `RSI 14`, `MACD`, `ATR 14`, `ADX 14`, `Donchian 20`, `Bollinger Bands 20`, `Volume Ratio`) + klasifikasi regime (`uptrend`/`ranging`/`downtrend`) & **Swing Score (0–100)**.
2. **Market Intelligence, On-Chain Whales & Gemini AI (`google-genai` Interactions API)**:
   - **Fear & Greed Index (14d)**, **Global Market Cap & BTC/ETH Dominance**, **CoinGecko Fundamentals (`MC/FDV`, ATH drawdown)**, dan **DeFiLlama Chain TVL**.
   - **On-Chain Whale & Derivatives**: Stablecoin Supply & 7d Net Mint/Burn Flow, Global On-Chain DEX 24h Volume, Global Derivatives Open Interest (BTC), BTC Mempool Fee Pressure, serta **Live Spot Orderbook Whale Walls (Top-50 Depth Imbalance)**.
   - **Live News & Gemini Structured Output**: Agregasi RSS **CoinDesk, Cointelegraph, Decrypt** dengan batch scoring sentimen & katalis (`gemini-3.5-flash-lite`), **AI Swing Market Brief** terstruktur, dan **AI Coin Deep-Dive Report** per pair (`gemini-4-hydrogen` dengan failover otomatis).
3. **4 Template Strategi Spot Swing Bawaan** *(1 `BaseStrategy` deterministik untuk Backtest = Paper = Live)*:
   - **EMA Trend Pullback Swing** (`4h`/`1d`)
   - **Volatility Breakout Swing — Donchian + ADX + Macro EMA 200 Filter** (`4h`)
   - **Smart DCA Accumulation Swing** *(dengan konfirmasi reversal)* (`1d`/`4h`)
   - **Oversold Capitulation Bounce Swing** *(khusus relief-rally pasar downtrend)* (`4h`)
4. **Backtester, Paper Trading -> Live Promotion & TradingView Webhooks**:
   - Event-driven backtester dengan fee (`10 bps`) & slippage (`5 bps`) realistis, SL konservatif, serta metrik Sharpe, Sortino, Max Drawdown, Win Rate, dan Profit Factor.
   - **Paper Trading** real-time (live Bid/Ask + dompet virtual terisolasi) dan **Promosi Paper -> Live** melewati checklist keamanan wajib (2FA TOTP, Risk Disclaimer, verifikasi live *Withdrawals Disabled*) + opsi **Shadow Benchmark** paralel.
   - **TradingView Alert Webhook Executor** dengan verifikasi HMAC secret, deduplikasi burst 15 detik, dan validasi **7-Gate Risk Guard** + **Native Exchange SL Failsafe** + Reconciler 60 detik.
5. **UI Multi-Halaman Adaptif Light/Dark Mode**:
   - Landing Page (`/`), Auth (`/login`), Overview Hub (`/dashboard`), Market & Charts (`/dashboard/markets`), Swing Screener (`/dashboard/screener`), Intel & News (`/dashboard/intelligence`), Backtest Studio (`/dashboard/backtest`), Paper & Live Bots + TradingView Webhooks (`/dashboard/bots`), dan Exchanges & Security (`/dashboard/security`).

---

## Cara Menjalankan (Docker Compose)

1. **Salin konfigurasi environment**:
   ```bash
   cp .env.example .env
   ```
   *(Isi `JWT_SECRET_KEY`, `ENCRYPTION_MASTER_KEY`, `OWNER_PASSWORD`, serta opsional `GEMINI_API_KEY` dan `TELEGRAM_BOT_TOKEN` di `.env`. File `.env` otomatis diabaikan oleh `.gitignore`.)*

2. **Jalankan seluruh 7 service**:
   ```bash
   docker compose up -d --build
   ```

3. **Akses Aplikasi**:
   - **Landing Page & Web Dashboard**: `http://localhost:3000` (atau via Caddy di `https://localhost`)
   - **FastAPI OpenAPI / Swagger Docs**: `http://localhost:8000/docs`
   - **Default Personal Login (dev)**: `owner@localhost.dev` / `OwnerPass123!` *(sesuai `.env`)*

4. **Jalankan Unit Tests (di dalam Docker)**:
   ```bash
   docker compose exec -T api pytest -v
   ```

---

## Dokumentasi Arsitektur & Database

- Arsitektur Teknis & Desain Engine: [`docs/architecture.md`](docs/architecture.md)
- Skema PostgreSQL + TimescaleDB: [`docs/schema.sql`](docs/schema.sql)
- Migrasi Tambahan: [`docs/migrations/`](docs/migrations/)
