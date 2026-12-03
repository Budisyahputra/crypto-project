# Arsitektur Teknis & Skema Database MVP — Crypto Analysis & Spot Swing Auto-Trading

Dokumen ini merupakan cetak biru teknis untuk fase **MVP** pada repository `crypto-project`. Seluruh desain mengacu pada blueprint workflow & business model dengan parameter terkonfirmasi:

- **Konteks Pengembangan**: Solo developer (dipakai & divalidasi pribadi dahulu, namun arsitektur & skema database langsung siap rilis sebagai **Global Freemium SaaS + Exchange Broker Rebate**).
- **Pasar & Exchange**: Global CEX Spot (**Binance, Bybit, OKX**) via `CCXT`.
- **Gaya Trading**: **Spot + Swing Trading** (timeframe `15m`, `1h`, `4h`, `1d`).
- **Tech Stack Inti**: Docker Compose, Python 3.12 (FastAPI, CCXT, Polars/Pandas, TA-Lib/pandas-ta, VectorBT, ARQ), PostgreSQL 16 + TimescaleDB, Redis 7, Next.js (TypeScript) + TradingView Lightweight Charts, Caddy.

---

## 1. Arsitektur Sistem (Docker Compose Modular Monolith)

Untuk menjaga kecepatan pengembangan 1 orang tanpa mengorbankan reliabilitas produksi, backend dirancang sebagai **Modular Monolith** (1 codebase Python, 1 Docker image) yang dijalankan dalam **3 container terisolasi** berdasarkan beban kerjanya (`api`, `ingestor`, `engine`).

```mermaid
flowchart TD
    User["User Browser / Trader"] --> Proxy["Caddy Reverse Proxy (Auto HTTPS + WS)"]

    subgraph DockerHost ["Docker Compose Host (VPS Static IP untuk API Whitelisting)"]
        Proxy --> Web["web: Next.js + Tailwind + Lightweight Charts"]
        Proxy --> API["api: FastAPI REST + WebSocket Gateway"]

        Ingestor["ingestor: Python Async WS & OHLCV Backfill"]
        Engine["engine: Spot Swing Engine + Risk Guard + Reconciler"]

        DB[("db: PostgreSQL 16 + TimescaleDB")]
        Redis[("redis: Streams + ARQ Queue + Locks + Ticker Cache")]

        API --> DB
        API --> Redis
        Ingestor --> Redis
        Ingestor --> DB
        Redis --> Engine
        Engine --> DB
    end

    Ingestor -->|"WS Market Stream & REST OHLCV"| CEX["Global CEX (Binance, Bybit, OKX)"]
    Engine -->|"CCXT Trade-Only + Broker ID Tag"| CEX
    Engine -->|"Signal & Execution Alerts"| TG["Telegram Bot API"]
    API -->|"Phase 2 SaaS Billing"| Billing["Paddle / Lemon Squeezy / NOWPayments"]
```

### Pembagian Peran 7 Container MVP

| Container | Teknologi | Tanggung Jawab Utama |
| :--- | :--- | :--- |
| `proxy` | Caddy 2 | Terminasi SSL otomatis, routing `/api` & `/ws` ke `api`, dan UI ke `web`. |
| `web` | Next.js (TypeScript) | Dashboard analisis, Screener swing, Chart (TradingView Lightweight Charts dengan marker Entry/SL/TP), Wizard Bot, dan halaman analisis koin SEO-friendly untuk akuisisi SaaS global. |
| `api` | FastAPI + Uvicorn | REST API (Auth + 2FA, CRUD Exchange API Key, Screener query, Backtest trigger, Bot lifecycle) + WebSocket push harga & PnL ke frontend. |
| `ingestor` | Python `asyncio` + `ccxt` | Berlangganan WebSocket ticker & candle (`15m`) dari CEX global, backfill historis ke TimescaleDB, menyimpan harga live di Redis, dan mem-publish event `candle_closed` ke Redis Streams. |
| `engine` | Python `ARQ` + Event Loop | Menjalankan **Spot Swing Engine** (evaluasi strategi saat candle close), **7-Gate Risk Guard**, **Fast Tick SL/TP Monitor**, **Backtest Worker**, **Paper/Live Execution**, dan **Exchange Reconciler** tiap 60 detik. |
| `db` | TimescaleDB (PG 16) | Satu engine untuk data relasional (user, plans, bot, orders) sekaligus time-series (`ohlcv_candles`, `screener_snapshots`, `equity_snapshots` + Continuous Aggregates). |
| `redis` | Redis 7 | Event bus (`Redis Streams`), antrean job (`ARQ`), *distributed lock* anti double-order, dan cache orderbook/ticker live. |

---

## 2. Struktur Folder Monorepo

Struktur ini dirancang agar kode strategi, indikator, dan risk guard dipakai ulang secara konsisten oleh **Backtest**, **Paper Trading**, dan **Live Trading** tanpa duplikasi logika.

```text
crypto-project/
├── docker-compose.yml                  # Orkestrasi 7 service inti
├── docker-compose.override.yml         # Hot-reload untuk development lokal
├── .env.example                        # Template env (DB, Redis, Master Key, Broker IDs, Telegram)
├── Makefile                            # Shortcut: make up, make migrate, make test, make seed
├── docs/
│   ├── architecture.md                 # Dokumen arsitektur teknis ini
│   └── schema.sql                      # DDL lengkap PostgreSQL + TimescaleDB
├── infra/
│   ├── caddy/
│   │   └── Caddyfile                   # Reverse proxy & Auto-HTTPS config
│   └── postgres/
│       └── init.sql                    # Extension timescaledb & pgcrypto
├── apps/
│   ├── web/                            # Next.js App Router + TypeScript + Tailwind + shadcn/ui
│   │   ├── Dockerfile
│   │   ├── package.json
│   │   └── src/
│   │       ├── app/
│   │       │   ├── (marketing)/        # Landing page & halaman SEO analisis koin (/coins/btc-usdt)
│   │       │   ├── (auth)/             # Login, Register, 2FA Setup
│   │       │   └── (dashboard)/        # Overview, Screener, Chart, Backtest, Bots, Settings
│   │       ├── components/
│   │       │   ├── charts/             # TradingView Lightweight Charts + Bot Entry/SL/TP overlays
│   │       │   ├── screener/           # Multi-factor Swing Screener table & filter bar
│   │       │   ├── bots/               # Bot Builder, Backtest Report, Paper-to-Live Promotion Modal
│   │       │   └── ui/                 # shadcn/ui primitives
│   │       ├── hooks/                  # useTickerStream, useBots, useBacktest
│   │       └── lib/                    # Typed API client, auth helpers, number formatters
│   └── backend/                        # Python 3.12 Modular Monolith (API + Ingestor + Engine)
│       ├── Dockerfile
│       ├── pyproject.toml              # Dependency management (uv / pip)
│       ├── alembic/                    # Database migrations (SQLAlchemy 2.0 async)
│       ├── app/
│       │   ├── main.py                 # Entrypoint container `api` (FastAPI)
│       │   ├── config.py               # Pydantic Settings (Broker IDs, Encryption Keys, Limits)
│       │   ├── core/
│       │   │   ├── db.py               # Async SQLAlchemy + asyncpg engine
│       │   │   ├── redis.py            # Redis client, Streams helper, Distributed Lock
│       │   │   ├── security.py         # Argon2, JWT, TOTP 2FA (pyotp), AES-256-GCM Envelope
│       │   │   └── circuit_breaker.py  # Global kill switch & bad-tick price sanity checker
│       │   ├── modules/
│       │   │   ├── auth/               # Users, 2FA verification, Risk Disclaimer consent
│       │   │   ├── billing/            # Plans, Entitlement guard, Paddle/LemonSqueezy webhooks
│       │   │   ├── exchanges/          # CCXT Spot client, Withdraw-Disabled verifier, Broker Tagger
│       │   │   ├── market_data/        # OHLCV backfill, WS stream ingestion, pair metadata sync
│       │   │   ├── analytics/          # TA indicators, Swing Screener scorer, Alert evaluator
│       │   │   ├── strategies/         # BaseStrategy contract + 3 built-in Spot Swing strategies
│       │   │   ├── backtest/           # VectorBT research runner + Event-driven exact simulator
│       │   │   ├── execution/          # Orchestrator, 7-Gate RiskGuard, PaperAdapter, LiveAdapter, Reconciler
│       │   │   └── notifications/      # Telegram Bot dispatcher & WebSocket broadcaster
│       │   └── workers/
│       │       ├── ingestor_runner.py  # Entrypoint container `ingestor`
│       │       └── engine_runner.py    # Entrypoint container `engine`
│       └── tests/
│           ├── unit/                   # RiskGuard, Strategy determinism, Paper fills, AES-GCM
│           └── integration/            # TimescaleDB queries, CCXT testnet / mocked exchange
```

---

## 3. Skema Database TimescaleDB / PostgreSQL

Skema DDL lengkap siap eksekusi tersimpan di [schema.sql](./schema.sql). Seluruh tabel dirancang mengikuti 5 aturan inti:
1. **Multi-tenant sejak Hari ke-1**: Setiap tabel milik pengguna wajib memiliki `user_id` dan terhubung ke `plans` / `subscriptions` agar transisi dari pemakaian pribadi ke Global SaaS tanpa migrasi destruktif.
2. **Presisi Keuangan Mutlak**: Semua harga, saldo, fee, dan PnL menggunakan `NUMERIC(24, 10)` / `NUMERIC(28, 12)` — **bukan `FLOAT`**.
3. **Non-Custodial di Level Database**: `exchange_connections` memiliki constraint `CHECK (mode <> 'trade_only' OR withdraw_disabled_verified = TRUE)`.
4. **Idempotency & Broker Rebate Ledger**: Tabel `orders` menggunakan `client_order_id UNIQUE` (mencegah order ganda saat retry jaringan) serta menyimpan `broker_id_used`, `is_broker_tagged`, `notional_quote_usd`, dan `estimated_rebate_usd`.
5. **Single-DB Time-Series**: `ohlcv_candles`, `screener_snapshots`, dan `equity_snapshots` adalah **TimescaleDB Hypertables** dengan kompresi otomatis (> 30 hari) dan Continuous Aggregate (`ohlcv_4h_cagg` dari candle `15m`).

### Entity-Relationship Diagram (ERD Inti)

```mermaid
erDiagram
    users ||--o{ subscriptions : "has"
    plans ||--o{ subscriptions : "defines_limits"
    users ||--o{ exchange_connections : "connects_non_custodial"
    users ||--o{ alert_rules : "configures"
    users ||--o{ strategy_definitions : "owns_custom"
    users ||--o{ backtest_runs : "runs"
    users ||--o{ bot_instances : "deploys"
    users ||--o{ risk_audit_logs : "audited_in"

    strategy_definitions ||--o{ backtest_runs : "tested_by"
    strategy_definitions ||--o{ bot_instances : "instantiated_as"
    exchange_connections ||--o{ bot_instances : "executes_on_live"
    backtest_runs ||--o{ bot_instances : "validates"
    bot_instances ||--o| bot_instances : "promoted_from_paper"

    bot_instances ||--o{ paper_balances : "holds_virtual_funds"
    bot_instances ||--o{ positions : "manages_swings"
    bot_instances ||--o{ orders : "places_idempotent"
    positions ||--o{ orders : "filled_by"
```

### Ringkasan 16 Tabel Berdasarkan Domain

| Domain | Tabel | Peran Spesifik dalam Workflow & Business Model |
| :--- | :--- | :--- |
| **Auth & SaaS** | `users`, `plans`, `subscriptions` | Autentikasi + 2FA, `global_kill_switch`, serta batasan tier Freemium (`free`, `pro`, `expert`) seperti `max_live_bots` & `allow_live_trading`. |
| **Exchange Security** | `exchange_connections` | Penyimpanan API Key dengan *Envelope Encryption* (`api_key_enc`, `api_secret_enc`, `data_key_enc`) + verifikasi wajib `withdraw_disabled_verified`. |
| **Market & Analytics** | `market_pairs`, `ohlcv_candles` *(Hypertable)*, `ohlcv_4h_cagg` *(Continuous Agg)*, `screener_snapshots` *(Hypertable)*, `alert_rules` | Metadata *lot/step/tick size* exchange, penyimpanan OHLCV terkompresi, skor screener swing multi-indikator, dan aturan alert Telegram/Web. |
| **Strategy & Lifecycle** | `strategy_definitions`, `backtest_runs`, `bot_instances` | Template strategi swing, metrik hasil backtest (Sharpe, Max Drawdown, Profit Factor), serta mesin status bot (`draft` -> `paper_running` -> `live_running` -> `paused`) lengkap dengan parameter risk guardrails dan referensi `promoted_from_bot_id`. |
| **Execution & Ledger** | `paper_balances`, `positions`, `orders`, `equity_snapshots` *(Hypertable)* | Dompet virtual paper trading, pelacakan posisi swing (termasuk `highest_price_seen` untuk Trailing Stop), order idempotent + **atribusi Exchange Broker Rebate**, dan kurva ekuitas historis. |
| **Audit & Trust** | `risk_audit_logs` | Jejak audit permanen untuk setiap sinyal, penolakan Risk Guard, trigger SL/TP, mismatch rekonsiliasi, hingga aktivasi Circuit Breaker. |

---

## 4. Arsitektur Spot Swing Engine

Masalah paling umum pada bot retail adalah hasil backtest berbeda jauh dari live (*look-ahead bias*, lupa fee/slippage, atau *repainting*). Spot Swing Engine mengatasi ini lewat **2 prinsip utama**:

1. **Shared Deterministic Strategy Contract**: Kelas `BaseStrategy` yang sama persis dipakai oleh Backtest Event-Driven, Paper Trading, dan Live Execution — hanya menerima candle yang **sudah tutup (`is_closed = True`)**.
2. **Two-Speed Execution Loop**: Evaluasi *entry/exit* sinyal dilakukan lambat sesuai penutupan candle swing (`15m`/`1h`/`4h`/`1d`), sedangkan proteksi *Stop-Loss / Trailing Stop* dipantau cepat tiap 2–5 detik dari live ticker agar aman saat *flash crash*.

### Alur Internal Spot Swing Engine

```mermaid
flowchart LR
    subgraph Triggers ["Two-Speed Trigger"]
        T1["Slow Loop: Candle Close Event (15m / 1h / 4h / 1d)"]
        T2["Fast Loop: Live Ticker Monitor (Tiap 2-5 Detik)"]
        T3["Reconciler Cron (Tiap 60 Detik - Live Only)"]
    end

    subgraph Core ["Shared Strategy & Risk Core"]
        S["BaseStrategy.evaluate (Closed Candles Only)"]
        SL["Trailing Stop & SL/TP Evaluator"]
        RG["7-Gate Risk Guard Engine"]
    end

    subgraph Adapters ["Execution Abstraction"]
        Lock["Redis Distributed Lock + Idempotency Key"]
        Paper["PaperExecutionAdapter (Live Bid/Ask + Fee + Slippage)"]
        Live["LiveCCXTAdapter (Decrypt In-Memory + Broker ID Tag)"]
    end

    subgraph Outputs ["State & Protection"]
        DB[("Positions, Orders & Audit Log")]
        CEX["Exchange Spot + Native OCO/SL Failsafe"]
        Notif["Telegram & WebSocket Push"]
    end

    T1 --> S
    S -->|"SignalIntent (BUY/SELL)"| RG
    T2 --> SL
    SL -->|"ExitIntent (SL/TP/Trailing)"| RG

    RG -->|"Rejected"| DB
    RG -->|"Rejected"| Notif
    RG -->|"Approved + Position Size"| Lock

    Lock -->|"execution_mode = paper"| Paper
    Lock -->|"execution_mode = live"| Live

    Paper --> DB
    Live --> CEX
    CEX --> DB
    T3 --> CEX
    T3 --> DB
    DB --> Notif
```

### 3 Template Strategi Spot Swing Bawaan (MVP)

| Strategi | Timeframe Utama | Logika Inti (Spot Only — Long & Cash) | Mekanisme Exit & Proteksi |
| :--- | :--- | :--- | :--- |
| **1. EMA Trend Pullback Swing** | `4h`, `1d` | Filter tren `Close > EMA 200` & `EMA 20 > EMA 50`. Entry saat harga pullback menyentuh zona `EMA 20` diikuti momentum rebound `RSI(14)` naik menembus `45`. | Initial SL di `Entry - 2.0 * ATR(14)`, aktifkan Trailing Stop saat profit > `1.5R`, atau exit jika close di bawah `EMA 50`. |
| **2. Volatility Breakout Swing** | `4h` | Entry saat close menembus *Donchian High 20* dengan konfirmasi `Volume > 1.5x MA20` dan kekuatan tren `ADX(14) > 20`. | Initial SL berbasis `ATR`, *partial take-profit* (opsional) + Trailing Stop hingga tren melemah. |
| **3. Smart DCA Accumulation Swing** | `1d`, `4h` | Membagi modal menjadi beberapa *tranche* pembelian bertahap saat zona oversold (`RSI < 35` atau deviasi di bawah `EMA 50`) dengan jarak minimum antar order (anti tangkap pisau jatuh). | Auto Take-Profit pada target swing (`+8%` hingga `+20%`) dengan *Trailing TP* untuk memaksimalkan rally. |

### 7-Gate Risk Guard (Wajib Lulus Sebelum Order Dikirim)

Setiap `SignalIntent` atau `ExitIntent` wajib melewati 7 gerbang secara berurutan. Jika ada 1 gerbang gagal, order diblokir dan dicatat di `risk_audit_logs`:

1. **Kill Switch & Lifecycle Gate**: Cek `users.global_kill_switch == FALSE` dan status bot sedang `paper_running` / `live_running`.
2. **Plan Entitlement Gate**: Verifikasi kuota SaaS aktif (`allow_live_trading`, `max_live_bots`).
3. **Lock & Cooldown Gate**: Acquire Redis lock `lock:bot:{bot_id}:{candle_ts}` (cegah duplikasi eksekusi) + cek apakah bot masih dalam masa `cooldown_candles` pasca Stop-Loss.
4. **Daily Loss & Max Drawdown Circuit Breaker**: Hitung realized + unrealized PnL harian & drawdown dari *High-Water Mark*. Jika melewati `max_daily_loss_pct` atau `max_drawdown_pct` -> **auto-pause bot** + kirim peringatan kritis ke Telegram.
5. **Spot Balance & Exchange Filter Gate**: Pastikan saldo `USDT` (untuk BUY) atau saldo koin (untuk SELL) tersedia (tanpa margin/short) dan memenuhi `min_notional_quote` & `step_size` dari tabel `market_pairs`.
6. **Position Sizing Gate**: Hitung ukuran order aman (berdasarkan `allocated_quote_usd * max_position_pct` atau *risk-based sizing* dari jarak SL).
7. **Market Sanity Gate (Bad-Tick Guard)**: Cek umur harga terakhir di Redis (< 30 detik) dan pastikan tidak ada lonjakan harga anomali/spread ekstrem sebelum mengeksekusi order pasar.

### Desain Khusus Exchange Broker Rebate & Rekonsiliasi
- **Broker ID Attribution**: `LiveCCXTAdapter` otomatis menyisipkan *Broker ID* sesuai format resmi masing-masing exchange ke `clientOrderId` / parameter order (contoh format prefix Binance Link `x-<BROKER_ID>...`, Bybit `referer`, OKX `tag`). Nilai `notional_quote_usd` dan estimasi rebate dicatat langsung pada tabel `orders`.
- **Two-Layer Stop-Loss (Live Mode)**: Setelah order BUY *filled*, `LiveCCXTAdapter` memasang **Native Exchange Stop-Loss / OCO** sebagai proteksi lapis pertama (tetap aman bahkan jika VPS Anda restart/down), sementara Fast Loop menjadi proteksi lapis kedua untuk menggeser Trailing Stop.
- **Reconciliation Worker (Tiap 60 Detik)**: Menyinkronkan posisi & open orders di DB dengan realita akun exchange via CCXT. Jika Anda menjual koin secara manual di aplikasi Binance/Bybit, bot otomatis mendeteksinya (`close_reason = 'reconciled_external'`), menutup catatan posisi, dan mengirim notifikasi Telegram.

---

## 5. Alur Paper Trading -> Live Promotion

Untuk mewujudkan **Strategy Validation Lifecycle** (*Anti-Boncos Workflow*), sistem memisahkan secara tegas antara lingkungan simulasi dan modal nyata namun membuat proses promosinya mulus (1 klik setelah validasi lulus).

```mermaid
sequenceDiagram
    autonumber
    participant U as User / Trader
    participant API as FastAPI Backend
    participant BT as Backtest Worker
    participant Eng as Spot Swing Engine
    participant DB as TimescaleDB / PG
    participant CEX as Global CEX (CCXT)

    Note over U,BT: Tahap 1 - Backtesting Historis
    U->>API: Jalankan Backtest (Strategi + Pair + 1 Tahun + Fee & Slippage)
    API->>BT: Antrekan Job via ARQ (Redis)
    BT->>DB: Ambil Candle Historis & Simpan Metrik (Sharpe, DD, PF)
    BT-->>U: Tampilkan Laporan Backtest & Kurva Ekuitas

    Note over U,Eng: Tahap 2 - Forward Test di Paper Trading
    U->>API: Klik "Deploy Paper Bot" (Modal Virtual misal 1,000 USDT)
    API->>DB: Buat bot_instances (mode='paper', status='paper_running') + paper_balances
    loop Setiap Candle Close & Price Tick Live
        Eng->>Eng: Evaluasi Strategi + 7-Gate Risk Guard
        Eng->>DB: Eksekusi via PaperExecutionAdapter (Live Bid/Ask + Fee + Slippage)
        Eng-->>U: Push Update Chart, PnL & Alert Telegram
    end

    Note over U,CEX: Tahap 3 - Pre-Live Safety Checklist & Promotion
    U->>API: Klik "Promote to Live" pada Paper Bot
    API->>DB: Cek Entitlement SaaS, Status 2FA & Persetujuan Risk Disclaimer
    API->>CEX: Verifikasi Live API Key (mode='trade_only' & enableWithdrawals == false)

    alt Ada Syarat Keamanan Gagal
        API-->>U: Tolak Promosi + Detail Syarat yang Harus Diperbaiki
    else Semua Syarat Lulus
        API->>DB: Clone ke bot_instances Baru (mode='live', promoted_from_bot_id=paper_id)
        API->>DB: Catat Event 'bot_promoted_live' di risk_audit_logs
        Note over Eng,DB: Opsional: Paper Bot tetap berjalan sebagai Shadow Benchmark
        Eng->>CEX: Mulai Eksekusi Live Spot + Broker ID Tag + Native SL Failsafe
        API-->>U: Bot Live Aktif + Link Monitoring Real-Time
    end
```

### Checklist Wajib Sebelum Promosi Paper -> Live

| Kategori | Syarat Verifikasi | Jenis Enforcement |
| :--- | :--- | :--- |
| **Validasi Strategi** | Bot Paper telah berjalan minimal 7 hari atau menghasilkan minimal 3 siklus sinyal/trade, serta *drift* terhadap backtest masih wajar. | *Soft Warning* (user bisa override dengan konfirmasi eksplisit di mode pribadi, namun dicatat di audit log). |
| **Keamanan Akun** | 2FA (TOTP) aktif dan Risk Disclaimer telah disetujui (`users.risk_disclaimer_at IS NOT NULL`). | **Hard Block** (wajib). |
| **Keamanan API Exchange** | Re-verifikasi live ke exchange bahwa API Key memiliki izin Spot Trade dan **izin Withdraw NONAKTIF**. | **Hard Block** (wajib, ditegakkan juga oleh DB constraint). |
| **Risk Guardrails** | `allocated_quote_usd`, `stop_loss_pct`, `max_daily_loss_pct`, dan `max_drawdown_pct` wajib terisi dalam rentang aman. | **Hard Block** (wajib). |
| **Shadow Benchmark (Opsional)** | Membiarkan Paper Bot asal tetap jalan paralel dengan Live Bot untuk mengukur *real-world slippage* antara simulasi vs order nyata di exchange. | Fitur rekomendasi (*default ON* untuk tier Pro/Expert & mode pribadi). |

---

## 6. Kesiapan Transisi: Pemakaian Pribadi -> Global SaaS

Karena desain di atas memisahkan kebijakan bisnis dari mesin trading, transisi dari fase pribadi ke rilis publik hanya memerlukan 3 langkah tambahan tanpa mengubah core engine:

1. **Aktivasi Billing Webhook**: Mengaktifkan endpoint webhook Paddle / Lemon Squeezy (dan opsional NOWPayments) di `modules/billing` untuk mengubah `subscriptions.plan_id` otomatis.
2. **Enforce Entitlement Flag**: Mengaktifkan pengecekan `plans.allow_live_trading` & `plans.max_live_bots` pada *Risk Guard Gate #2* (pada fase pribadi, akun Anda langsung di-seed ke plan `expert`).
3. **KMS Upgrade**: Memindahkan *Master Encryption Key* dari environment/Docker Secret ke AWS KMS / GCP KMS / HashiCorp Vault saat jumlah pengguna eksternal mulai tumbuh (kolom `key_version` & `data_key_enc` sudah siap untuk rotasi kunci tanpa downtime).
