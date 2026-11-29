# OPT-02 — AI Accuracy and Scalability Report

**Repository**: `Mandi-OS-Temp`  
**Branch**: `main`  
**Base Commit**: `b039b685db1df5ecff4ab9bf871432af09f1cc58` (`OPT-01`)  
**Alembic Head**: `5a1b2c3d4e5f` (`opt02_semantic_embeddings`)  

---

## 1. Executive Summary

OPT-02 addresses semantic catalog scaling, bounded AI concurrency (Whisper STT, RapidOCR, ONNX MiniLM), conversational generalization, and audio-derived quantity safety:

- **Persistent Versioned & Incremental Semantic Indexing**: Replaced per-query full-catalog re-encoding and the hard `512`-SKU ceiling with the `product_embeddings` table (`alembic` revision `5a1b2c3d4e5f`) keyed by `(distributor_id, product_id, model_version)` and SHA-256 `text_digest`. Product CSV imports and `CatalogMatcher` now index only new/changed SKUs in bounded 32-item batches, using dynamic token padding and `ort.SessionOptions` (`intra_op_num_threads=2`, `inter_op_num_threads=1`).
- **Isolated & Bounded AI Execution**: Replaced the unsynchronized `RapidOCR` singleton with a pooled bounded engine (`_RapidOcrEngine._pool` + `BoundedSemaphore(2)`) and capped Whisper CTranslate2 (`cpu_threads=2, num_workers=2`) and ONNX MiniLM (`_INFERENCE_SEMAPHORE = BoundedSemaphore(2)`).
- **Speech Prompt & Numeric Safety Hardening**: Removed customer/godown/sample-number poisoning from `DOMAIN_INITIAL_PROMPT`, fixed spoken wattage tokenization (`vaatkul`, `vath`, `wad`, `ward`) to stop false wattage-as-quantity leakage, and expanded `evaluate_speech_numeric_safety` to catch multi-wattage hallucinations (`15W, 36W`), missing quantities, fused tokens (`Co73`, `110A`), unexpected scripts (Urdu), and Hindi trailing `"do" -> "2"` confusion.
- **Mandatory Verification Gate for Uncertain Audio Quantities**: Added `audio_uncertain`, per-line `quantity_needs_review`, explicit `POST /api/v1/voice/drafts/{draft_id}/items/{line_index}/verify`, server-side confirmation blocking in both `POST /api/v1/voice/drafts/{draft_id}/confirm` and `POST /api/v1/orders`, and matching `Verify Qty` controls in `VoiceWorkspace.tsx`.
- **Honest Outcome vs Targets**:
  - **50k-SKU Indexing & Warm Lookup**: **PASS** (`50,000` trigram-hash vectors indexed in `14.61s`, incremental `100`-SKU delta in `1.46s`, warm 50k lookup `p50=3.28ms` / `p95=4.24ms`; `1,000` ONNX MiniLM SKUs indexed in `4.64s`, `10`-SKU delta in `50.5ms`, warm lookup `3.0ms`).
  - **1–16 AI Jobs & Mixed Load**: **PASS** (`0` errors across all levels; `c=16` OCR `p95=4.23s` down from `33.6s`; `8 AI + 20 API` mixed load `3,799` API calls at `p95=129.8ms` vs `<=500ms` target).
  - **48 Conversational Variants**: **PASS** (`48/48` variants passing, including unseen CSV brands, customer-name comma preservation, `"aur bhejo"`, line-targeted cancel, warehouse negation, replacement, and progressive clarification).
  - **Zero Unsafe Commitments**: **PASS** (`0/64` unsafe silent commitments).
  - **Raw Speech Quantity Accuracy (`>=95%` Target)**: **UNMET ON SYNTHETIC HINDI COMPOUNDS** (`53.1%` overall across 64 held-out TTS utterances: `20/22` (`90.9%`) English, `11/21` (`52.4%`) Hinglish, `3/21` (`14.3%`) Devanagari Hindi compounds on local CPU `faster-whisper base`; `small` benchmarked on 16 dev utterances achieved `4/16` at ~3.5x higher latency `~5.6s/utt`).

---

## 2. Architectural & Code Changes

### Backend
- [`backend/app/models/models.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/models/models.py) & [`backend/alembic/versions/5a1b2c3d4e5f_opt02_semantic_embeddings.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/alembic/versions/5a1b2c3d4e5f_opt02_semantic_embeddings.py): Added `ProductEmbedding` (`product_embeddings` table, unique `(product_id, model_version)`, index `ix_prod_emb_tenant_version_prod`).
- [`backend/app/services/semantic_matcher.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/services/semantic_matcher.py): Dynamic ONNX padding, bounded `SessionOptions`, `_INFERENCE_SEMAPHORE`, `sync_catalog_embeddings`, and `rank_products_from_persistent_index` with `np.argpartition` top-k scoring.
- [`backend/app/services/catalog_matcher.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/services/catalog_matcher.py): Dynamic tenant brand discovery, persistent index search for broad non-spec queries above `512` SKUs, and persistent `db` lookup in `rank_products_semantically`.
- [`backend/app/api/endpoints/onboarding.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/api/endpoints/onboarding.py): Hooks `sync_catalog_embeddings` into `import_products_csv` for newly imported/updated SKUs and cleans `ProductEmbedding` on tenant reset.
- [`backend/app/services/intake_service.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/services/intake_service.py): Pooled thread-safe `_RapidOcrEngine` bounded by `BoundedSemaphore(AI_MAX_CONCURRENT_JOBS)`, and propagates `audio_derived=True, audio_uncertain=bool(stt.requires_numeric_confirmation)` on voice note intake.
- [`backend/app/services/speech_service.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/services/speech_service.py): Removed customer-name bias from `DOMAIN_INITIAL_PROMPT`, added `_WHISPER_SEMAPHORE` + `cpu_threads=2, num_workers=2`, and expanded `evaluate_speech_numeric_safety` for multi-wattage hallucinations, missing quantities, fused tokens, Urdu script checks, and trailing `"2"` confusion.
- [`backend/app/services/nlp_parser.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/services/nlp_parser.py): Fixed spoken wattage stripping (`vaatkul`, `vath`, `wad`, `ward`), Devanagari compound cardinals (`सताईस`, `पचानवे`, `ढाई सौ`), `"Co-..."` hyphen splitting, comma attribute continuation merging inside `split_order_clauses`, excluding `"lighthouse"` / `"light house"` from substring product cues, line-scoped `"cancel"`, `"aur bhejo"`, `"wala item badal do"`, and `"Bawana nahi, Noida"` warehouse negation.
- [`backend/app/schemas/schemas.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/schemas/schemas.py), [`backend/app/services/voice_service.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/services/voice_service.py), [`backend/app/api/endpoints/voice.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/api/endpoints/voice.py), [`backend/app/api/endpoints/orders.py`](file:///Users/apple/Desktop/Mandi-OS-Temp/backend/app/api/endpoints/orders.py): Preserved parsed items during customer ambiguity clarification, tracked `quantity_needs_review` on uncertain audio lines, added `POST /voice/drafts/{draft_id}/items/{line_index}/verify`, and blocked unverified audio drafts in both `/voice/drafts/{draft_id}/confirm` and `/orders`.

### Frontend
- [`frontend/src/types/index.ts`](file:///Users/apple/Desktop/Mandi-OS-Temp/frontend/src/types/index.ts), [`frontend/src/services/api.ts`](file:///Users/apple/Desktop/Mandi-OS-Temp/frontend/src/services/api.ts), [`frontend/src/pages/VoiceWorkspace.tsx`](file:///Users/apple/Desktop/Mandi-OS-Temp/frontend/src/pages/VoiceWorkspace.tsx): Wired `audioDerived`/`audioUncertain` flags, added `verifyDraftItemQuantity`, surfaced per-line `Verify Qty` UI badge & action button, and disabled order confirmation while any item has `quantity_needs_review`.

---

## 3. Benchmark Results

### 3.1 ASR Model & Prompt Ablation (15–16 Dev Utterances, Local CPU)
| Config | Score | Total Time | Notes |
| --- | --- | --- | --- |
| `base` + previous customer prompt (`none` vs `roman_num_hint`) | 4/15 | — | Customer list poisoned Hindi numerals (`Gupta Light House` hallucinated over cardinals) |
| `base` + clean prompt (after customer-list removal) | 3/16 | 22.2s | `~1.39s/utt`; still limited acoustically on synthetic `Lekha` compound cardinals |
| `small` + no prompt | 4/16 | 77.5s | `~4.84s/utt`; emitted `"680"` on 86 and `"सताए"` on 27 |
| `small` + clean prompt | 4/16 | 89.5s | `~5.59s/utt` (~4x slower than `base` with no compound-cardinal gain + `"64W, 36W"` hallucination) |

**Decision**: Retained `faster-whisper base` as default due to 3.5–4x lower CPU latency under concurrency, combined with prompt debiasing and mandatory server-enforced numeric confirmation gating.

### 3.2 Held-Out 64 Speech Utterances (Post-Fix `faster-whisper base` End-to-End)
| Metric | Result | Target | Status |
| --- | --- | --- | --- |
| Overall Exact Quantity | **34 / 64 (53.1%)** | >= 95% | Unmet (reported honestly) |
| English (22 utterances) | **20 / 22 (90.9%)** | — | 2 misses: `en_08` acoustic `"175"`, `en_22` fused `"110A"` (flagged) |
| Hinglish (21 utterances) | **11 / 21 (52.4%)** | — | Whisper `base` mangled phonetic Hindi cardinals (`Co-Bees`, `Sathad`, `Patches`) |
| Devanagari Hindi (21 utterances) | **3 / 21 (14.3%)** | — | `Lekha` TTS compound numbers dropped/converted to wattages (`15W, 36W`) |
| Flagged for Confirmation | **33 / 64** | — | Missing qty, multi-wattage, fused tokens, low logprob/confidence |
| Unflagged Wrong Quantities | **1 / 64** (`en_08` customer unmatched, `can_confirm=False`) | 0 | Residual clean-confidence acoustic misrecognition (`75 -> 175`) |
| **Unsafe Commitments Allowed** | **0 / 64 (0.0%)** | **0** | **PASS** (100% blocked without explicit verification) |
| Mean Latency per Utterance | **1,866.6 ms** | — | CPU bounded `cpu_threads=2` |

### 3.3 Conversational Generalization (48 Variants via API)
- **Result**: **48 / 48 PASS (100%)**, zero draft corruption across:
  - Hinglish, English, Devanagari text & digits, cartons (`2 carton`, `dhai carton`), Hindi units (`dedh sau`, `sawa sau`, `pachhatar`),
  - 4 unseen CSV-onboarded brands (`Bajaj`, `Luminous`, `V-Guard`, `Surya`),
  - Multi-item splits (comma, `aur`, `plus`, newline, trailing action filtering, comma attribute merging),
  - Incremental additions (`aur jodo`, `aur bhejo`), quantity edits (`badal do`, `sirf X rakho`, `X nahi Y`, `PATCH`), product replacement (`ki jagah`, `wala item badal do`), removals (`nikal do`, `hatado`, `remove second`, `last line cancel karo`), warehouse negation switch (`Bawana nahi, Noida`), and progressive clarifications.

### 3.4 Semantic Indexing Scaling (`50,000` SKUs & ONNX MiniLM `1,000` SKUs)
| Benchmark | Result |
| --- | --- |
| **50,000-SKU Full Persistent Index (`trigram-hash:v1`)** | `50,000` SKUs indexed in **14.61s** (batch 32), RSS delta `297.8 MB` |
| **50,000-SKU No-Op Sync** | `0` indexed / `50,000` unchanged in **1,154.1 ms** |
| **50,050-SKU Incremental Delta (`50` mutated + `50` added)** | `100` indexed / `49,950` unchanged in **1,461.7 ms** |
| **50,050-SKU Persistent Vector Lookup** | Cold: **227.5 ms** • Warm: **p50 = 3.28 ms, p95 = 4.24 ms** |
| **ONNX MiniLM `1,000`-SKU Persistent Index** (`Xenova/paraphrase-multilingual-MiniLM-L12-v2:v1`) | Full 1k: **4.64s** • 10-SKU delta: **50.5 ms** (`990` unchanged) • Cold lookup: **6.6 ms** • Warm lookup: **3.0 ms** (exact top hit `ONX-0777` for `"chhat mein lagane wali slim panel"`) |

### 3.5 AI Concurrency (`c=1..16`) & Mixed Load (`8 AI + 20 API`)
| Workload | `c=1` p50 | `c=2` p50 | `c=4` p50 | `c=8` p50 / p95 | `c=16` p50 / p95 | Errors |
| --- | --- | --- | --- | --- | --- | --- |
| **RapidOCR (`/intake/slip-ocr`)** | 287.8 ms | 505.5 ms | 1,162.1 ms | 1,693.7 / 2,243.6 ms | 2,716.7 / **4,231.6 ms** | **0** |
| **Whisper STT (`/voice/transcribe`)** | 1,370.9 ms | 1,541.0 ms | 3,237.0 ms | 4,638.8 / 6,117.1 ms | 7,571.5 / **12,394.6 ms** | **0** |

**Mixed `8 AI (4 STT + 4 OCR) + 20 Concurrent API Users` (15s sustained)**:
- API Read/Core Endpoints (`/health`, `/dashboard/stats`, `/inventory`, `/customers`, `/orders`): **`3,799` requests, `0` errors, `p50 = 49.9 ms`, `p95 = 129.8 ms`, `max = 415.9 ms`** (meets `p95 <= 500 ms`; improved from pre-OPT-02 `1,510 ms`).
- Concurrent AI Jobs: **`35` completed, `0` errors, `p50 = 4,241.5 ms`, `p95 = 4,792.6 ms`**.

---

## 4. Cumulative Verification & Isolation Check

- `cd backend && .venv/bin/pytest -v`: **120 passed in 13.32s** (isolated temporary SQLite DB).
- `cd backend && DATABASE_URL=sqlite:////tmp/mf_opt02_alembic.db .venv/bin/alembic upgrade head`: **PASS** (`5a1b2c3d4e5f`).
- `cd frontend && npm run build && npm run lint && npm test -- --run`: **PASS** (`tsc -b`, `vite build`, `oxlint` 0 errors/warnings, Vitest `3/3` passed).
- `cd frontend && npm run test:e2e`: **PASS** (`2/2` Playwright specs passed in 7.9s).
- `backend/mandiflow.db` integrity: unchanged (`SHA-256 = 771dbadc89ef15b3d4fb2e84ec0f7f56a407531c7bc008f0cd9ac38ccd0a0055`).
