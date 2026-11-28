# MandiFlow OS — Delhi NCR Pilot Deployment & Evaluation Guide

## 1. Environment Modes
MandiFlow OS strictly separates operational modes:
- **Demo Mode (`./start_mac.sh demo` or `start_windows.bat demo`)**: Seeds the 100-SKU electrical & decorative lighting dataset, 20 Delhi NCR dealers, and 3 godowns (Bawana, Bhagirath Palace, Noida).
- **Clean Pilot Mode (`./start_mac.sh pilot` or `start_windows.bat pilot`)**: Initializes a clean migrated database with `ALLOW_DEMO_SEED=false` and zero fake orders, ready for real wholesaler CSV master imports via **Settings → Wholesale Setup Wizard**.
- **Test Mode (`pytest`)**: Enforces isolated ephemeral SQLite databases and rejects any URL referencing `mandiflow.db`.

## 2. External Integration Boundary Status
Before live pilot go-live at a customer site, review external adapter readiness:
- **Tally Prime XML Bridge (`TALLY_SIMULATION_MODE`)**: Localhost/LAN HTTP XML export works against a real running Tally Prime XML Server (`http://localhost:9000` by default, SSRF-allowlisted via `TALLY_ALLOWLIST_HOSTS`). When Tally Prime is absent in development/CI, `TALLY_SIMULATION_MODE=true` safely labels entries `SIM-...` (`BLOCKED_EXTERNAL` for live accounting).
- **Meta WhatsApp Cloud API Webhook (`WHATSAPP_WEBHOOK_ENABLED`)**: Disabled (`503 BLOCKED_EXTERNAL`) unless `WHATSAPP_WEBHOOK_ENABLED=true`, `WHATSAPP_APP_SECRET`, and `WHATSAPP_VERIFY_TOKEN` are configured. Offline WhatsApp multiline paste, outbound message drafting, and Owner-PIN-guarded HMAC action tokens operate locally.
- **Offline Speech & OCR**: Powered locally on CPU by `faster-whisper` (`tiny int8` by default) and `rapidocr-onnxruntime` (`0` paid APIs; immediate temp audio deletion after transcription).

## 3. Pilot Metrics & Privacy Controls
- Dashboard **Pilot Operations Scorecard** computes real metrics exclusively from persisted `order_session_events`:
  $$\text{Routine Automation Rate (\%)} = \frac{\text{Automated Routine-Eligible Orders}}{\text{All Routine-Eligible Intake Attempts}} \times 100$$
- The **70% routine automation target** is labeled strictly as a target benchmark, never as a measured baseline.
- Sessions flagged `is_demo=true` and simulated Tally vouchers (`SIM-*`) are excluded from live pilot metrics by default.
- Owners and Accountants can export anonymized CSV/JSON telemetry (**Export Pilot CSV**) omitting customer names, phone numbers, PINs, and voice transcripts.

## 4. Database Backup & Recovery Drill
```bash
# Online SQLite backup (WAL-safe) with SHA-256 verification
backend/.venv/bin/python scripts/mandiflow_cli.py backup \
  --db backend/mandiflow.db \
  --out backups/mandiflow_$(date +%Y%m%d).db

# Verified restore
backend/.venv/bin/python scripts/mandiflow_cli.py restore \
  --backup backups/mandiflow_YYYYMMDD.db \
  --db backend/mandiflow.db
```
