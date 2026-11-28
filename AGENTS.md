# MandiFlow OS — Engineering & Autonomous Execution Standards

## 1. Product Invariants (Non-Negotiable)
1. **No silent SKU assumptions**: Underspecified product descriptions must trigger clarification with distinguishing attributes rather than guessing a brand or wattage.
2. **No client-controlled financial totals**: Server derives unit prices, taxes, discounts, and totals from authoritative catalog/customer/policy records using `Decimal` arithmetic (`ROUND_HALF_UP`).
3. **No unauthorized financial transactions**: Write endpoints require authenticated user context (`Depends(get_current_user)`) and role permissions (`Operator`, `Owner`, `Accountant`). Spoken confirmation alone never commits a financial transaction.
4. **No negative stock caused by reservation bypasses**: Duplicate SKU lines must be aggregated before checking `Available = On-Hand - Reserved - Damaged - Blocked`, protected by concurrency-safe transactions (`BEGIN IMMEDIATE` on SQLite / row locks on PostgreSQL).
5. **No duplicate transaction creation under retries**: Idempotency keys are bound to payload fingerprints; mismatched payload reuse is rejected.
6. **No cross-distributor data access**: Every business record is scoped by `distributor_id` derived from authenticated server context.
7. **No unverified corrections entering trusted learning**: Only explicit verified operator/owner confirmations create `LearnedAlias` records; conflicts are flagged and revocable.
8. **No simulated result presented as real accounting/WhatsApp success**: Simulated execution is strictly labeled and excluded from live integration counts.
9. **No tests modifying operational data**: `pytest` enforces isolated temporary SQLite databases and rejects `mandiflow.db` targets.
10. **Eight-Screen UI Architecture**: Preserve `Dashboard`, `Voice Workspace`, `Orders`, `Inventory`, `Customers`, `Approvals`, `Tally Sync`, and `Settings` in light-mode (`#FFFFFF`, `#F8FAFC`, `#2563EB`, `#0F172A`).

## 2. Repository Layout
- `backend/`: FastAPI + SQLAlchemy + Alembic + RapidFuzz + local speech/OCR adapters + pytest suite.
- `frontend/`: React + TypeScript + Vite + Tailwind CSS + Vitest/RTL + Playwright E2E.
- `docs/implementation/`: `MASTER.md`, `STATUS.json`, `phases/MF-01.md..MF-14.md`, and `reports/`.
- `scripts/verify_phase.py`: Automated verification gate script.

## 3. Verification Commands
- Backend isolated suite: `cd backend && .venv/bin/pytest -v`
- Frontend typecheck + build + lint + unit tests: `cd frontend && npm run build && npm run lint && npm test -- --run`
- Full phase gate: `python3 scripts/verify_phase.py --phase MF-XX`
