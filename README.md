---
title: MandiFlow OS
emoji: 🎙️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# MandiFlow OS — Speak Naturally. Execute Reliably.
### Voice-First Wholesale Operations Execution Platform (Delhi NCR Electrical & Lighting Wholesalers)

MandiFlow OS converts fast spoken Hindi/English/Hinglish counter instructions, WhatsApp multiline messages, uploaded voice notes, and handwritten slip images into verified sales orders, atomic warehouse stock reservations, rule-governed credit approvals, and Tally Prime XML accounting vouchers.

---

## Core Architecture & Safety Guarantees

1. **Multilingual Voice & Multi-Channel Intake (Offline CPU)**:
   - Browser Web Speech API (`hi-IN` / `en-IN`), offline `faster-whisper` (`tiny int8`) audio transcription, multiline WhatsApp intake, and `rapidocr-onnxruntime` handwritten slip OCR with low-confidence review flags.
   - Hinglish, Devanagari, Indian numbering (*pachaas*, *dedh sau*, *paune do sau*, *dhai carton*), and multi-item clause splitting persisted to durable versioned `OrderDraft` records.
2. **Never-Guess Catalogue Resolution**:
   - Underspecified requests dynamically trigger hierarchical clarification (`Brand -> Wattage -> Color/CCT`) instead of silently assuming a SKU.
   - Tenant-scoped `LearnedAlias` bindings are created only from confirmed orders or Owner curation, with conflict detection (`CONFLICTING`) and Owner revocation.
3. **Server-Authoritative Financial & Stock Integrity**:
   - All unit prices, discounts, IGST vs CGST/SGST splits, and grand totals are computed server-side using `Decimal` arithmetic (`ROUND_HALF_UP`).
   - Duplicate `(product_id, warehouse_id)` lines aggregate before validating `Available = On-Hand - Reserved - Damaged - Blocked` inside `BEGIN IMMEDIATE` write locks with optimistic row versioning and payload-fingerprinted idempotency keys.
   - **Speech alone never executes financial transactions**: explicit UI button confirmation + authenticated role session (`Operator`, `Owner`, `Accountant` with Argon2id PIN hashing and HMAC tokens) is required.
4. **Risk Policy Engine & Owner Approvals**:
   - Tenant-configurable `BusinessRule` policy (`LOW_RISK_ROUTINE`, `CLARIFICATION_REQUIRED`, `HIGH_RISK_EXCEPTION`), Owner PIN approvals snapshot-bound to policy & order version, plus single-use HMAC WhatsApp action tokens.
5. **Tally Prime XML Outbox & Telemetry**:
   - SSRF-allowlisted local HTTP XML adapter with XXE-safe response parsing, lease locking, exponential backoff, unknown-state reconciliation, and honest simulation boundaries (`BLOCKED_EXTERNAL` when live Tally/Meta WhatsApp are unconfigured).
   - Truthful Pilot Scorecard (`OrderSessionEvent` & `IncidentReport`) excluding demo sessions and simulated Tally syncs from live KPIs.

---

## Quick Start (macOS & Windows)

### macOS / Linux
```bash
chmod +x start_mac.sh
./start_mac.sh demo    # Starts with 100-SKU Delhi NCR demo dataset
# or for clean pilot onboarding (no fake orders):
./start_mac.sh pilot
```

### Windows
```bat
start_windows.bat demo
```
- **Web App**: `http://127.0.0.1:5173`
- **FastAPI Docs**: `http://127.0.0.1:8000/docs`

### Hugging Face Spaces (100% Free Docker CPU Basic: 2 vCPU / 16 GB RAM)
The root [Dockerfile](Dockerfile), [docker-entrypoint.sh](docker-entrypoint.sh), and YAML metadata above are pre-configured for **Hugging Face Spaces (`sdk: docker`, port `7860`, non-root UID `1000`)**:
1. Create a new Space on Hugging Face with **SDK: Docker** and **CPU basic (16 GB RAM, free)**.
2. Connect/push this repository (`git push https://huggingface.co/spaces/<your-user>/<your-space> main`).
3. **All-in-One Demo Mode (Zero config required):** Builds Vite `frontend/dist`, migrates SQLite at `/app/data/mandiflow.db`, seeds the demo catalog automatically, and serves both UI + `/api/v1` on port `7860` with zero CORS issues.
4. **Optional Persistent DB / Split Frontend:** Set Space Variables/Secrets (`DATABASE_URL=postgresql://...` from Neon/Supabase, `APP_ENV=production`, `ALLOW_DEMO_SEED=false`, `SECRET_KEY=<32+ chars>`). Note that live localhost Tally Prime is unreachable from cloud hosting (`TALLY_SIMULATION_MODE=true`).

### Demo Credentials (Demo Mode Only)
| Role | Username | PIN | Permissions |
|---|---|---|---|
| Counter Operator | `operator` | `1234` | Voice/multi-channel drafting, stock/customer lookup, order creation, incident report |
| Business Owner | `owner` | `9999` | Approvals, policy rules, alias curation/revocation, CSV import, reset |
| Senior Accountant | `accountant` | `5678` | Orders, Tally XML queue/reconciliation, telemetry export, incident resolution |

---

## Eight-Screen UI (`#FFFFFF` / `#F8FAFC` Light B2B Theme)
1. **Dashboard** — Live KPIs, Pilot Scorecard (vs 70% target benchmark), godown chart, low-stock alerts, audit trail.
2. **Voice Workspace** — Offline Whisper Mic, Web Speech, Wispr Flow focus box, WhatsApp/Voice-Note/Slip-OCR intake, multi-item draft editor, clarification chips, explicit **Confirm Order** safety gate.
3. **Orders** — Mobile cards + desktop register, details drawer, order cancellation, audit modal, and Operational Incident reporting/resolution.
4. **Inventory** — Multi-godown stock formula view (`On-Hand - Reserved - Damaged - Blocked`) & adjustments.
5. **Customers** — Credit limits, utilization bars, and past order SKU history drawer.
6. **Approvals** — Owner PIN authorization for policy & credit breaches.
7. **Tally Sync** — Durable XML outbox, XML viewer/download, lease recovery, and unknown-voucher reconciliation.
8. **Settings** — PIN session switcher, Owner Risk Policy rules, Learned Wholesale Aliases manager, and CSV Onboarding Wizard.

---

## Automated Verification & CI

Run the full isolated verification suite (`pytest` x2 + `tsc`/`vite build` + `oxlint` + `vitest` + live Playwright Chromium E2E):
```bash
python3 scripts/verify_phase.py --phase VERIFY --e2e
```

For SQLite hot backup/restore procedures and live pilot evaluation guidelines, see [Pilot Evaluation Guide](docs/PILOT_EVALUATION.md).
