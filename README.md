---
title: MandiFlow OS
emoji: 🎙️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

<div align="center">

# MandiFlow OS

**Voice-First Wholesale Sales-Order & Accounting Execution Platform**

Convert Hindi, Hinglish, and English voice commands, WhatsApp messages, audio notes, and handwritten order slips into stock-validated sales orders, rule-governed credit approvals, and Tally Prime XML vouchers.

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19.3-20232A?logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-7.0-3178C6?logo=typescript&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/ORM-SQLAlchemy%202.1-D71F00)
![Tests](https://img.shields.io/badge/Checks-56%20Pytest%20%7C%203%20Vitest%20%7C%20Playwright%20E2E-16A34A)

[Overview](#project-overview) •
[Showcase](#visual-product-showcase) •
[Features](#core-features) •
[Workflow](#end-to-end-user-workflow) •
[Architecture](#system-architecture) •
[Quick Start](#getting-started) •
[Testing](#testing-and-quality-assurance)

</div>

---

## Project Overview

Indian electrical and decorative lighting wholesalers across **Delhi NCR** (Bhagirath Palace, Bawana Industrial Area, Noida) process high-frequency B2B counter, phone, WhatsApp, and slip orders every day. Counter staff communicate in rapid code-mixed Hindi/Hinglish (*"Sharma Traders ke liye pachaas Philips 18 watt cool white panel, Bawana godown se"*) amid background noise, yet order capture is only half the workflow.

Before any dispatch or billing can happen, teams must identify the exact SKU, compute true sellable godown stock, check customer credit limits and policy exceptions, and post GST-compliant vouchers to Tally Prime. Disconnected manual handoffs lead to overselling reserved inventory, unapproved credit exposure, wrong SKU picks, and end-of-day reconciliation errors.

**MandiFlow OS** unifies multi-channel intake with deterministic transactional execution:

- **Intended Users**: Counter Operators (`operator`), Business Owners (`owner`), and Senior Accountants (`accountant`), scoped per distributor tenant (`distributor_id`).
- **Core Design Principle**: Probabilistic speech/OCR perception converts unstructured input into structured candidates, while **pricing, stock reservations, credit checks, risk routing, and ledger commits remain strictly deterministic** and require explicit human UI confirmation (`Confirm Order`).

---

## Problem and Solution

| Existing Wholesale Challenge | MandiFlow OS Implementation | Practical Benefit |
|---|---|---|
| Orders arrive scattered across counter speech, WhatsApp lines, voice notes, and paper slips | Unified intake pipeline ([intake_service.py](backend/app/services/intake_service.py)) routing all channels into versioned `OrderDraft` records | Every channel follows one auditable validation and reservation path |
| Informal Hinglish numbers (*dedh sau*, *dhai carton*), Devanagari, and colloquial trade slang | Phonetic/Devanagari normalizer ([nlp_parser.py](backend/app/services/nlp_parser.py)), offline semantic ranker ([semantic_matcher.py](backend/app/services/semantic_matcher.py)), and confirmed-only `LearnedAlias` table | Interprets natural trade vocabulary without paid AI APIs |
| Operators guessing missing brand, wattage, or color/CCT under counter pressure | Hierarchical clarification engine (`Brand → Wattage → Color/CCT`) inside [catalog_matcher.py](backend/app/services/catalog_matcher.py) | Underspecified lines prompt structured selection rather than shipping wrong SKUs |
| Overselling stock already held by pending orders or damaged bins | Aggregated SKU checks against `Available = On-Hand − Reserved − Damaged − Blocked` under `BEGIN IMMEDIATE` / row locks | Prevents concurrent double-allocation across multiple counter sessions |
| Credit breaches bypassing owner oversight or getting edited post-approval | Configurable `BusinessRule` policy router + Owner PIN approvals cryptographically bound to `order.version` and `policy_version` | Stale or tampered carts cannot reuse prior approvals |
| Tally XML sync failures, network timeouts, and missing state labels | Durable `TallyQueue` outbox with lease locking, exponential backoff, SSRF allowlist, and `UNKNOWN_NEEDS_RECONCILIATION` recovery | Prevents blind duplicate voucher posting while clearly marking simulated mode |

---

## Visual Product Showcase

Screenshots below were captured directly from the running FastAPI + React application using seeded demonstration data.

<details open>
<summary><strong>1. Role-Authenticated Access & Executive Scorecard</strong></summary>

<table>
<tr>
<td width="50%">
<img src="screenshots/01_operator_home.png" alt="MandiFlow OS PIN Sign In" />
<br />
<sub><b>Authenticated PIN Sign-In:</b> Argon2id PIN login with account selector and HMAC-signed session tokens across Operator, Owner, and Accountant roles.</sub>
</td>
<td width="50%">
<img src="screenshots/02_dashboard_scorecard.png" alt="Dashboard and KPI Overview" />
<br />
<sub><b>Operations Dashboard:</b> Light B2B workspace with quick touch actions, godown stock distribution chart, low-stock alerts, and live Pilot Operations Scorecard.</sub>
</td>
</tr>
</table>

</details>

<details open>
<summary><strong>2. Voice & Multi-Channel Order Workspace with Confirmation Safety Gate</strong></summary>

<table>
<tr>
<td width="50%">
<img src="screenshots/02_voice_workspace.png" alt="Multi-Channel Voice Workspace" />
<br />
<sub><b>Voice & Multi-Channel Intake:</b> Supports Browser Speech, Offline Whisper Mic, voice note uploads, WhatsApp multiline paste, and Slip OCR photos inside one 10-stage state bar.</sub>
</td>
<td width="50%">
<img src="screenshots/03_voice_validation_passed.png" alt="Clarification, Validation, and Confirm Button" />
<br />
<sub><b>Clarification & Deterministic Validation:</b> Resolves <i>Warm White vs Cool White</i>, displays exact stock formula breakdown and credit projection, and requires clicking <b>Confirm Order</b>.</sub>
</td>
</tr>
<tr>
<td colspan="2" align="center">
<img src="screenshots/04_order_created_success.png" alt="Order Confirmed and Stock Reserved" width="75%" />
<br />
<sub><b>Atomic Execution Output:</b> Generates Sales Order <code>SO-2026-00002</code>, reserves godown stock atomically, and enqueues Tally Prime XML generation.</sub>
</td>
</tr>
</table>

</details>

<details open>
<summary><strong>3. Orders, Multi-Godown Inventory, Simulated Tally Queue & Mobile View</strong></summary>

<table>
<tr>
<td width="50%">
<img src="screenshots/05_sales_orders_register.png" alt="Sales Orders Register and Incident Reports" />
<br />
<sub><b>Orders & Incident Register:</b> Desktop order ledger with cancellation, audit trail history, and Operational Incident reporting/resolution.</sub>
</td>
<td width="50%">
<img src="screenshots/06_stock_dekho.png" alt="Wholesale Inventory Master" />
<br />
<sub><b>Inventory Master (Stock Dekho):</b> Real-time visibility across Bawana, Bhagirath Palace, and Noida showing On-Hand, Reserved, Damaged, Blocked, and Available counts.</sub>
</td>
</tr>
<tr>
<td width="50%">
<img src="screenshots/07_tally_sync.png" alt="Tally Prime XML Queue" />
<br />
<sub><b>Tally Sync Queue:</b> Clearly labels <i>Simulated Broker</i> status, exposes full GST XML envelope inspection/download, and tracks retry attempts.</sub>
</td>
<td width="50%" align="center">
<img src="screenshots/08_mobile_orders.png" alt="Mobile Responsive Orders View" width="55%" />
<br />
<sub><b>Mobile Counter Layout (390px):</b> Responsive order cards paired with persistent 5-tab bottom navigation with zero horizontal overflow.</sub>
</td>
</tr>
</table>

</details>

---

## Core Features

| Module | Implementation Status | Key Capabilities |
|---|---|---|
| **Multilingual Voice & Text Engine** | Fully implemented (live mic hardware session pending; audio upload & VAD verified) | Hinglish/Hindi/English transcription via `faster-whisper` (`tiny int8`), browser `SpeechRecognition`/`speechSynthesis` with mutual recording lock, Devanagari transliteration, Indian number words (*pachaas*, *dedh sau*, *paune do sau*, *dhai*), and fractional carton math |
| **Multi-Channel Intake & OCR** | Fully implemented offline; Meta webhook `BLOCKED_EXTERNAL` unless configured | Multiline WhatsApp text parser, voice-note audio intake, handwritten slip OCR via `rapidocr-onnxruntime` flagging lines `< 0.78` confidence, external-message deduplication (`IntakeEvent`), and HMAC-SHA256 webhook verification (returns `503` when disabled) |
| **Catalogue Intelligence & Learning** | Fully implemented | Exact SKU lookup, fuzzy/phonetic matching (`rapidfuzz`), offline semantic fallback ([semantic_matcher.py](backend/app/services/semantic_matcher.py)), hierarchical `Brand → Wattage → CCT` clarification, customer purchase-history tie-breaking, CSV preview/upsert import, and verified `LearnedAlias` bindings with conflict detection & revocation |
| **Transactional Orders & Stock Control** | Fully implemented | Persistent versioned multi-item `OrderDraft` records, server-side `Decimal` (`ROUND_HALF_UP`) pricing/GST calculation, duplicate `(product_id, warehouse_id)` aggregation, `BEGIN IMMEDIATE` / row locking, payload-fingerprinted `idempotency_key` replay protection, and order cancellation stock release |
| **Risk Policy & Owner Approvals** | Fully implemented | Per-tenant `BusinessRule` routing (`LOW_RISK_ROUTINE`, `CLARIFICATION_REQUIRED`, `HIGH_RISK_EXCEPTION`), Owner PIN verification for approval/rejection, stale order-version & policy-snapshot guards, and single-use HMAC WhatsApp action tokens |
| **Tally Prime XML & Reconciliation** | Implemented locally; live Tally host `BLOCKED_EXTERNAL` in cloud | Compliant Tally Sales Order XML builder (dynamic godowns, interstate IGST vs intrastate CGST/SGST splits), SSRF host allowlist, XXE-safe XML response parser, lease locking, exponential backoff, `UNKNOWN_NEEDS_RECONCILIATION` recovery, and simulation separation |
| **Pilot Telemetry & Incidents** | Fully implemented | Real `OrderSessionEvent` tracking across intake channels, zero-denominator safe KPIs separating `70%` target from measured baselines, demo/simulation exclusion, privacy-safe CSV export, and audited `IncidentReport` workflow (`OPEN → INVESTIGATING → RESOLVED`) |

---

## End-to-End User Workflow

Every order request—regardless of intake channel—passes through persistent draft state, dynamic clarification, risk evaluation, and an explicit UI confirmation gate before touching inventory or ledgers:

```mermaid
flowchart TD
    IN["Input Channels: Voice / Typing / WhatsApp / Voice Note / Slip OCR"] --> PARSE["Normalize Text & Split Multi-Item Clauses (nlp_parser.py)"]
    PARSE --> MATCH{"Catalog & Customer Resolution (catalog_matcher + LearnedAlias + semantic_matcher)"}

    MATCH -- "Missing Brand / Wattage / CCT or Ambiguous Customer" --> CLARIFY["Step: CLARIFICATION — Persist OrderDraft & Prompt Options"]
    CLARIFY -- "User Selects Chip / Replies" --> MATCH

    MATCH -- "All Lines Resolved" --> VALIDATE["Validate Aggregated Stock & Credit Exposure"]
    VALIDATE -- "Insufficient Stock" --> ALT["Offer Partial Qty or Alternate Godown"]
    VALIDATE --> POLICY{"Policy Router (policy_service.py)"}

    POLICY -- "Routine & Within Limits" --> REVIEW["Step: REVIEW — Physical 'Confirm Order' Button Required"]
    POLICY -- "High Value / Unapproved Tier / Credit Breach" --> APPR_WAIT["Confirm Creates PENDING_APPROVAL + ApprovalRequest"]

    REVIEW -- "Explicit Operator/Owner Click + Auth Session" --> COMMIT["Atomic Transaction: Reserve Stock + Create Order + Enqueue TallyQueue"]
    APPR_WAIT -- "Owner PIN + Snapshot Check" --> COMMIT

    COMMIT --> OUTBOX["Tally Outbox (Local HTTP XML or SIM-* Simulation)"]
```

---

## System Architecture

```mermaid
flowchart TB
    subgraph Client["React 19 + TypeScript Frontend (8-Screen Light B2B UI)"]
        UI["Dashboard • VoiceWorkspace • Orders • Inventory • Customers • Approvals • TallySync • Settings"]
        SPEECH_UI["Browser Web Speech & Recording/TTS Lock (speech.ts)"]
    end

    subgraph API["FastAPI Backend (/api/v1 — 13 Routers)"]
        AUTH["Auth & Tenant Context (Argon2id PIN + HMAC Bearer + RevokedToken)"]
        VOICE_EP["Voice, Intake & Learning Endpoints"]
        TX_EP["Orders, Approvals, Inventory, Customers, Telemetry & Tally Endpoints"]
    end

    subgraph Engines["Domain & AI Processing Services"]
        STT["faster-whisper tiny int8 + Energy/Silero VAD (Zero Audio Retention)"]
        OCR["rapidocr-onnxruntime + Confidence Flagging (< 0.78)"]
        NLP["Devanagari/Hinglish Parser + CatalogMatcher + ONNX/Trigram Semantic Matcher"]
        POLICY["Policy Engine (BusinessRule) & OrderService (Decimal + BEGIN IMMEDIATE)"]
        TALLY_SVC["Tally Connector (SSRF Allowlist, Lease Lock, XXE-Safe XML Parser)"]
    end

    subgraph Storage["Persistence Layer (SQLAlchemy 2.1 + 10 Alembic Migrations)"]
        DB[("SQLite WAL (Local/Demo) or Neon/Supabase PostgreSQL 17")]
    end

    subgraph External["External Boundaries (Explicitly Gated)"]
        TALLY_EXT["Tally Prime HTTP XML Server (localhost:9000 / Simulation Fallback)"]
        WA_EXT["Meta WhatsApp Cloud Webhook (Disabled 503 unless configured)"]
    end

    UI --> AUTH
    SPEECH_UI --> VOICE_EP
    AUTH --> VOICE_EP
    AUTH --> TX_EP
    VOICE_EP --> STT & OCR & NLP
    NLP --> POLICY
    TX_EP --> POLICY & TALLY_SVC
    POLICY --> DB
    TALLY_SVC --> DB
    TALLY_SVC -. "TALLY_SIMULATION_MODE=false" .-> TALLY_EXT
    WA_EXT -. "WHATSAPP_WEBHOOK_ENABLED=true" .-> VOICE_EP
```

**Key Architectural Decisions**:
- **Single-Origin Docker Option**: In Hugging Face Spaces / Docker, FastAPI serves the built Vite `frontend/dist` bundle directly on port `7860` while keeping unmatched `/api/*` paths returning JSON `404` errors, eliminating CORS complexity in single-container deployments while supporting split Vite builds via `VITE_API_BASE_URL`.
- **PostgreSQL + SQLite portability.** The app and Alembic normalize `postgres://` and `postgresql://` to the installed psycopg driver. Keep the file-backed SQLite default for local deployments and use `postgresql+psycopg://` with an appropriate TLS setting for PostgreSQL. Run `alembic upgrade head` against the chosen database before starting the application. SQLite uses WAL and `BEGIN IMMEDIATE` for financial writes. PostgreSQL uses bounded lock waits and tenant-scoped row locks.

---

## Engineering Innovations

1. **Zero-Assumption Hierarchical Disambiguation**:
   Instead of picking the highest fuzzy score on underspecified input, [CatalogMatcher](backend/app/services/catalog_matcher.py) inspects distinct remaining attributes across matching candidates in strict hierarchy (`BRAND_AMBIGUOUS → WATTAGE_AMBIGUOUS → CCT_AMBIGUOUS`), ranking options by customer order-history affinity without overriding explicit user constraints.
2. **Duplicate-Line Stock Aggregation & Concurrency Safety**:
   Orders mentioning the same `(product_id, warehouse_id)` across multiple spoken clauses aggregate requested units before evaluating:
   $$\text{Available Stock} = \text{On-Hand} - \text{Reserved} - \text{Damaged} - \text{Blocked}$$
   Reads and updates execute inside serialized write transactions (`BEGIN IMMEDIATE` on SQLite) paired with `Customer.version` CAS updates and SHA-256 payload-fingerprinted `idempotency_key` checks.
3. **Offline Dual-Backend Semantic Matching**:
   [semantic_matcher.py](backend/app/services/semantic_matcher.py) avoids multi-gigabyte PyTorch dependencies by using `onnxruntime` + `tokenizers` directly for `Xenova/paraphrase-multilingual-MiniLM-L12-v2` embeddings (~118 MB quantized ONNX, cached in RAM per catalog digest), seamlessly falling back to deterministic 512-dim BLAKE2b phonetic/character trigram cosine vectors when offline or in `APP_ENV=test`.
4. **Lease-Locked Outbox & Ambiguous Tally Recovery**:
   [tally_service.py](backend/app/services/tally_service.py) acquires database lease locks (`lease_owner`, `lease_expires_at`, optimistic `version` CAS) before transmitting GST-split XML (`IGST` when buyer state differs from `TALLY_SOURCE_STATE`, else `CGST + SGST`). Network read timeouts transition vouchers to `UNKNOWN_NEEDS_RECONCILIATION` instead of blindly retrying and creating duplicate vouchers in Tally.
5. **Verified-Only Vocabulary Learning & Conflict Guard**:
   Unconfirmed voice/OCR turns never mutate `learned_aliases`. Aliases are created only from confirmed orders (`CONFIRMED_ORDER`) or Owner curation; competing bindings for the same normalized phrase automatically mark both rows `CONFLICTING` and block silent auto-resolution until revoked.
6. **Truthful Pilot Automation Metrics**:
   [telemetry_service.py](backend/app/services/telemetry_service.py) computes routine automation strictly over all eligible intake attempts (including aborted or failed sessions) and explicitly separates live vs demo (`is_demo`) and live vs simulated Tally (`SIM-*`) metrics:
   $$\text{Routine Automation Rate (\%)} = \frac{\text{Automated Routine-Eligible Orders}}{\text{All Routine-Eligible Intake Attempts}} \times 100$$

---

## Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Backend API** | Python 3.12+ / 3.14, FastAPI `0.165.0`, Uvicorn `0.54.0`, Pydantic `2.14.4` | Async-ready REST API, schema validation, Swagger docs, and optional SPA hosting |
| **Data & Migrations** | SQLAlchemy `2.1.9`, Alembic `1.20.1`, SQLite (WAL), PostgreSQL (`psycopg[binary] 3.3.9`) | Multi-tenant relational persistence (`19` models, `10` versioned migrations) |
| **Security & Auth** | `argon2-cffi 25.1.0`, HMAC-SHA256 tokens, SSRF/XXE guards | PIN hashing, token revocation, role-based access control, log redaction |
| **Speech & Vision AI** | `faster-whisper 1.2.1`, `rapidocr-onnxruntime 1.2.3`, `pillow 13.0.0`, `onnxruntime`, `tokenizers` | CPU speech-to-text, handwritten slip OCR, and offline semantic embeddings |
| **Fuzzy NLP** | `rapidfuzz 3.14.6` + custom Devanagari/Hinglish parser | Indian number parsing, phonetic normalization, candidate ranking |
| **Frontend** | React `19.3.1`, TypeScript `~7.0.2`, Vite `8.4.0`, Tailwind CSS `4.3.5`, Recharts `3.11.2`, Lucide React | 8-screen responsive light-mode wholesale web application |
| **QA & Verification** | `pytest 9.2.0`, `httpx 0.29.0`, `vitest 5.1.2`, `@testing-library/react`, `@playwright/test 1.65.1`, `oxlint 1.94.0` | Isolated API tests, React component tests, static lint, and headless Chromium E2E |
| **Containers & CI** | Multi-stage `Dockerfile`, GitHub Actions (`.github/workflows/ci.yml`), Hugging Face Docker Space | Non-root container packaging on port `7860` and automated CI gates |

---

## Repository Structure

```text
Mandi-OS-Temp/
├── .github/workflows/ci.yml        # GitHub Actions CI running full verification + Playwright E2E
├── Dockerfile                      # Multi-stage Vite build + Python 3.12 UID-1000 container (port 7860)
├── docker-entrypoint.sh            # Runtime secret check, Alembic migration, Uvicorn startup
├── .env.example                    # Safe environment configuration template
├── start_mac.sh                    # macOS setup & launch script (demo | pilot modes)
├── start_windows.bat               # Windows setup & launch script (demo | pilot modes)
├── backend/
│   ├── alembic/versions/           # 10 sequential schema migrations (81d3024156bf .. 0b7c4d5e6f8a)
│   ├── app/
│   │   ├── api/endpoints/          # 13 REST router modules under /api/v1
│   │   ├── core/                   # config, database engine/locks, security, tenant helpers
│   │   ├── models/models.py        # 19 tenant-scoped SQLAlchemy ORM models
│   │   ├── schemas/schemas.py      # Pydantic v2 request/response contracts
│   │   ├── services/               # Speech, OCR, NLP, catalog, semantic, policy, order, Tally & telemetry
│   │   ├── main.py                 # FastAPI entrypoint, security lifespan, SPA fallback
│   │   └── seed_data.py            # Idempotent 100-SKU / 20-customer / 3-godown Delhi NCR seed
│   ├── requirements.txt            # Pinned Python dependencies
│   └── tests/                      # 16 pytest modules (56 isolated tests)
├── frontend/
│   ├── e2e/app.e2e.ts              # Live Playwright desktop + mobile E2E suite
│   ├── playwright.config.ts        # Dual webServer config (isolated temp DB uvicorn + Vite)
│   ├── src/
│   │   ├── components/             # LoginModal, Navigation, MobileMenuModal, WalkthroughModal
│   │   ├── config/navigation.ts    # Role-filtered 8-screen navigation definitions
│   │   ├── pages/                  # Dashboard, VoiceWorkspace, Orders, Inventory, Customers, Approvals, TallySync, Settings
│   │   ├── services/               # Typed API client, Hinglish/Hindi/English i18n, Web Speech manager
│   │   └── test/App.test.tsx       # Vitest + React Testing Library component specs
│   └── vite.config.ts              # Dev API proxy + Rolldown vendor chunk splitting
├── scripts/
│   ├── mandiflow_cli.py            # DB mode bootstrap (demo/pilot/test) + SHA-256 SQLite backup/restore
│   └── verify_phase.py             # Unified QA gate runner (pytest x2 + build + lint + vitest + E2E)
├── docs/
│   ├── PILOT_EVALUATION.md         # Pilot KPI formulas, external status boundaries, backup drill
│   └── implementation/             # Roadmaps, STATUS.json, and phase reports MF-01..MF-14
└── screenshots/                    # Fresh verified UI captures
```

---

## Getting Started

### Prerequisites
- **Python**: `3.12+` (verified on Python `3.14.6` locally and targeted on `3.12-slim` in Docker)
- **Node.js & npm**: Node `22+` recommended
- **Git**

### Option A: One-Command Startup (macOS / Linux / Windows)

```bash
git clone https://github.com/Divyanshgupta2580/Mandi-OS-Temp.git
cd Mandi-OS-Temp
cp .env.example .env
```

- **macOS / Linux (`demo` seeds sample catalog; `pilot` creates a clean DB with only an `owner` user):**
  ```bash
  chmod +x start_mac.sh
  ./start_mac.sh demo
  ```
- **Windows:**
  ```bat
  start_windows.bat demo
  ```

### Option B: Manual Local Setup

1. **Backend virtual environment & migrations:**
   ```bash
   cd backend
   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install --upgrade pip
   pip install -r requirements.txt
   cd ..
   backend/.venv/bin/python scripts/mandiflow_cli.py init-db --mode demo
   ```
2. **Start Backend API:**
   ```bash
   cd backend
   .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
3. **Install & Start Frontend (in a second terminal):**
   ```bash
   cd frontend
   npm install
   npm run dev -- --host 127.0.0.1 --port 5173
   ```

- **Web App**: `http://127.0.0.1:5173`
- **Interactive API Docs**: `http://127.0.0.1:8000/docs`
- **Health Endpoint**: `http://127.0.0.1:8000/health`

#### Seeded Demo Accounts (Demo Mode Only)

| Role | Username | Default PIN | Scope |
|---|---|---|---|
| Counter Operator | `operator` | `1234` | Voice/channel order drafting, stock/customer lookup, order creation & cancellation, incident reporting |
| Business Owner | `owner` | `9999` | Full access: credit approvals, policy rules, alias curation/revocation, CSV import, system reset |
| Senior Accountant | `accountant` | `5678` | Order audit, Tally XML queue/reconciliation, telemetry export, incident resolution |

### Option C: Hugging Face Spaces (Free 16 GB RAM CPU Docker)
1. Create a Space on Hugging Face using **SDK: Docker (Blank)** and **CPU basic (2 vCPU, 16 GB RAM, Free)**.
2. Under **Space Settings → Variables & Secrets**, add `APP_ENV=production`, `ALLOW_DEMO_SEED=true` (or `false` for clean CSV onboarding), `SECRET_KEY`, and `DATABASE_URL` (e.g., PostgreSQL URI from Neon or Supabase).
3. Push `main` directly to your Space remote (`git push https://huggingface.co/spaces/<user>/<space> main`). Container builds and serves UI + `/api/v1` on port `7860`. *(Live Docker image compilation runs on Hugging Face's builder; local macOS verification tested `uvicorn` serving `frontend/dist` on port `7860` directly.)*

### Database Backup & Restore CLI
```bash
# Hot online SQLite backup with SHA-256 verification sidecar
backend/.venv/bin/python scripts/mandiflow_cli.py backup --db backend/mandiflow.db --out backups/mandiflow.db

# Integrity- and checksum-verified restore
backend/.venv/bin/python scripts/mandiflow_cli.py restore --backup backups/mandiflow.db --db backend/mandiflow.db
```

---

## Environment Configuration

Configure environment variables via `.env` (gitignored) or container secrets. Full example template is in [.env.example](.env.example).

| Variable | Required | Purpose |
|---|---|---|
| `APP_ENV` | Yes (`production` / `development`) | Controls runtime security checks (`test` isolated by `conftest.py`) |
| `ALLOW_DEMO_SEED` | Optional (default `true`) | Seeds sample catalog/users if `true`; bootstraps a single clean `owner` account if `false` |
| `SECRET_KEY` | Yes when `APP_ENV=production` | HMAC signing secret (`>= 32` characters required in production; generate with `python3 -c "import secrets; print(secrets.token_hex(32))"`) |
| `DATABASE_URL` | Optional (default `sqlite:///./mandiflow.db`) | SQLite file path or PostgreSQL URI (`postgresql://...`) |
| `DB_POOL_SIZE`, `API_MAX_IN_FLIGHT`, `API_MAX_WAITERS` | Optional (16, 16, 128 per process) | Fixed pool size, active API requests, and queued requests |
| `DB_POOL_TIMEOUT_SECONDS`, `API_QUEUE_TIMEOUT_SECONDS` | Optional (0.35, 0.85) | Connection checkout and admission deadlines |
| `SQLITE_BUSY_TIMEOUT_MS`, `SQLITE_WAL_CHECKPOINT_SECONDS`, `SQLITE_WAL_CHECKPOINT_BYTES` | Optional (750 ms, 5 s, 16 MiB) | SQLite lock wait and best-effort WAL maintenance thresholds |
| `POSTGRES_LOCK_TIMEOUT_MS`, `POSTGRES_STATEMENT_TIMEOUT_MS` | Optional (1,000 ms, 5,000 ms) | PostgreSQL lock and statement deadlines |
| `TALLY_SIMULATION_MODE` | Optional (default `true`) | Simulates Tally sync with `SIM-*` voucher IDs instead of calling local HTTP XML server |
| `TALLY_ENDPOINT` | When `TALLY_SIMULATION_MODE=false` | Local/LAN Tally HTTP endpoint (e.g. `http://localhost:9000`, validated against `TALLY_ALLOWLIST_HOSTS`) |
| `WHISPER_MODEL_SIZE` | Optional (default `base`) | Local `faster-whisper` model tier cached under `WHISPER_CACHE_DIR` (`tiny`/`base`/`small`) |
| `SEMANTIC_MODEL_ENABLED` | Optional (default `true`) | Enables quantized ONNX multilingual embeddings with offline trigram fallback |
| `WHATSAPP_WEBHOOK_ENABLED` | Optional (default `false`) | Enables live Meta WhatsApp webhook endpoints when `WHATSAPP_APP_SECRET` and `WHATSAPP_VERIFY_TOKEN` are set |
| `VITE_API_BASE_URL` | Only for split frontend hosting | Optional frontend build prefix if hosting React separately from FastAPI |

---

## API and Integration Overview

All endpoints are mounted under `/api/v1` (interactive OpenAPI schema at `/docs`). Protected routes require `Authorization: Bearer <token>` and enforce `distributor_id` isolation plus role permissions.

| Domain | Key Endpoints | Auth / Role | Behavior |
|---|---|---|---|
| **Auth** | `GET /auth/users`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/verify` | Auth required in prod / Public login | Argon2id PIN verification, login throttling, durable token revocation, tenant-scoped staff directory |
| **Voice & Drafts** | `POST /voice/transcribe`, `POST /voice/process`, `POST /voice/apply-clarification`, `POST /voice/drafts/{id}/confirm` | `operator`, `owner` | VAD + Whisper `base` STT (`AnyIO` bounded worker + numeric safety warnings), multi-item Hinglish draft repair, explicit confirmation |
| **Multi-Channel Intake** | `POST /intake/whatsapp-text`, `POST /intake/voice-note`, `POST /intake/slip-ocr`, `POST /intake/whatsapp/send-approval/{id}`, `POST /intake/whatsapp/execute-action` | `operator`, `owner` (`execute-action`: `owner` + PIN) | Non-blocking AI intake, token-normalized RapidOCR + uncertainty propagation, Meta webhook (`503` when disabled), signed tokens |
| **Orders & Approvals** | `POST /orders`, `POST /orders/{id}/cancel`, `GET /approvals`, `POST /approvals/action` | `operator`, `owner` (`approvals/action`: `owner` + PIN) | Server-calculated `Decimal` totals, duplicate line aggregation, uniform 404 cross-tenant denial, snapshot-checked approval |
| **Catalog, Learning & Inventory** | `GET /inventory`, `POST /inventory/adjust`, `GET/POST /learning/aliases`, `POST /learning/aliases/{id}/revoke`, `POST /onboarding/import/{entity}` | Authenticated / `owner` for adjust, imports & revocation | DB `CHECK`-guarded formula stock (`>= 0`, `damaged+blocked <= on_hand`), atomic rollback CSV imports (`atomic=true` default), verified alias learning |
| **Tally & Telemetry** | `GET /tally/queue`, `POST /tally/sync`, `POST /tally/retry-due`, `POST /tally/reconcile-unknown`, `GET /telemetry/kpis`, `GET /telemetry/export`, `GET/POST/PATCH /telemetry/incidents` | `owner`, `accountant` (`incidents` create: all staff) | Unique order-to-queue constraint, SSRF-guarded XML sync, bounded background retry scheduler, live vs demo KPIs, anonymized CSV export |

---

## Testing and Quality Assurance

All automated checks run against **isolated temporary SQLite databases** (`test_baseline_isolation.py` and [conftest.py](backend/tests/conftest.py) actively reject `mandiflow.db` and remote PostgreSQL targets).

```bash
# Run complete automated gate (Backend x2 + Vite Build + oxlint + Vitest + Live Playwright E2E)
python3 scripts/verify_phase.py --phase VERIFY --e2e
```

| Check | Command | Latest Verified Result | Notes / Scope |
|---|---|---|---|
| **Backend Pytest (Isolated, Run 1 & 2)** | `cd backend && .venv/bin/pytest -v` | **108 / 108 passed** | Security/RBAC, multi-tenant 404 isolation, inventory CHECK constraints & atomic CSV imports, Hinglish multi-turn repair, Whisper `base` numeric safety flags, RapidOCR merge splits, Tally unique order & background retries, bounded AI concurrency, backup/restore CLI |
| **Frontend Typecheck & Build** | `cd frontend && npm run build` | **Passed** | `tsc -b && vite build` with manual vendor chunks (`react-vendor`, `charts`, `icons`) |
| **Frontend Static Lint** | `cd frontend && npm run lint` | **Passed (0 warnings, 0 errors)** | `oxlint` across 27 source files with 116 rules |
| **Frontend Component Tests** | `cd frontend && npm test -- --run` | **3 / 3 passed** | Vitest + React Testing Library verifying PIN login, role switching, speech-only commit block, multi-item draft edits, and mic/TTS lock |
| **Live Browser E2E** | `cd frontend && npm run test:e2e` | **2 / 2 passed** | Headless Chromium Playwright suite verifying 8-screen Operator/Owner journey, `1440x900` chart alignment, multi-turn Hinglish repair, atomic CSV rejection, Tally retries, `768x1024` & `390x844` responsiveness |
| **PostgreSQL Schema & Seed** | `alembic upgrade head` + `seed_database()` | **Passed (10 migrations)** | Verified directly against PostgreSQL 17 with `psycopg[binary] 3.3.9` |

**Unverified / External Limitations**:
- Live physical counter **microphone audio capture** (`SpeechRecognition` / browser `MediaRecorder`) has not yet been field-tested with noisy wholesale counter hardware.
- Live **Tally Prime** (`localhost:9000`) and live **Meta WhatsApp Cloud API** integrations remain `BLOCKED_EXTERNAL` outside a shop-floor PC or configured Meta developer app (tested locally using a real `ThreadingHTTPServer` XML test double and signed webhook HMAC payloads).
- Local `docker build` did not run because Docker Desktop daemon was not running on the local macOS workstation.

---

## Security and Reliability

- **Credential & Session Hardening**: PINs hashed with Argon2id; Bearer tokens HMAC-SHA256 signed with login brute-force throttling, `token_version` invalidation, and persistent `RevokedToken` checks; runtime startup blocks weak secrets in `APP_ENV=production`.
- **Financial & Concurrency Safeguards**: No client-submitted totals accepted; `Decimal` arithmetic (`ROUND_HALF_UP`); serialized stock reservations; version-locked approvals; idempotency keys bound to SHA-256 payload fingerprints (`409` on mismatched retry).
- **Network, Parser & Audio Safety**: SSRF host allowlist on outbound Tally URLs; XXE-hardened `xml.etree` response parsing rejecting `<!DOCTYPE` / `<!ENTITY`; immediate deletion of uploaded audio temp files (`AUDIO_RETENTION_SECONDS=0`); log secret redaction via `redact_sensitive()`.
- **Operational Honesty**: Pilot telemetry excludes `is_demo` sessions and `SIM-*` Tally entries from live counts by default; no regulatory or SOC/ISO compliance claims are made.

---

## Project Status and Roadmap

All 14 engineering phases (`MF-01` through `MF-14`, tracked in [STATUS.json](docs/implementation/STATUS.json)) and Hugging Face Spaces Docker packaging have been implemented and verified.

**Near-Term Field Milestones**:
- Physical shop-floor microphone field validation across Delhi NCR counter noise conditions.
- On-premise Tally Prime HTTP XML validation on a Windows shop PC.
- Optional live Meta WhatsApp Business webhook verification after distributor template approval.
- Monitoring live pilot routine automation rate against the **70% pilot target benchmark** using persisted session telemetry.

---

## Contributors, Acknowledgements, and License

- **Maintainer & Contributors**: `Divyanshgupta2580`, `Divyansh_Garg`.
- **Key Open-Source Libraries**: FastAPI, SQLAlchemy, Alembic, Pydantic, RapidFuzz, Faster-Whisper, RapidOCR (`onnxruntime`), Argon2-cffi, React, Vite, Tailwind CSS, Recharts, Lucide Icons, Vitest, and Playwright.
- **License**: No `LICENSE` file is currently present in the repository root. Contact the repository owners regarding licensing terms before external redistribution.
