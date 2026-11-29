# OPT-01 — Backend scalability

**Baseline** `c2c55e41a0a8d90cb65bbfb9bb31a392621f8a75` and the accompanying MF-LOAD-01 audit. **Verification environment** Apple M2, 8 logical cores, 16 GB RAM, macOS 15.7.9, Python 3.14.6, FastAPI 0.165.0, SQLAlchemy 2.1.9, SQLite WAL or PostgreSQL 16. The primary measurements used one local Uvicorn worker. All benchmark data was synthetic. Tally used simulation during load, and the cumulative suite separately exercised its local HTTP mocks.

The single-worker mixed workload met all targets through 25 clients on SQLite and 50 on PostgreSQL. At 100 clients both databases kept unexpected errors below 1%, and both exceeded the p95 latency limits. The full 15-minute SQLite run met all latency and error targets. SQLite resumed service after the 100-client spike without a restart. The verified financial workloads recorded zero integrity violations on both databases.

## Root causes and implementation

- **Pool exhaustion and recovery.** The prior audit captured SQLAlchemy QueuePool waits of 30 seconds at 5 pooled and 10 overflow connections. Authentication left a connection checked out through the route, so workers waiting for connections competed with the work that could return them. Authentication now detaches the verified user and ends its transaction before the route. Route sessions close before sending the response. A per-process admission gate permits 16 active API requests and 128 waiting requests by default. A fixed 16-connection pool, 350 ms checkout deadline and 850 ms admission deadline bound waiting. Pool, lock and statement contention returns HTTP 503 with `Retry-After: 1`. The health route bypasses the gate and runs asynchronously. Read clients can retry, and order retries should reuse the original idempotency key.
- **SQLite write contention and WAL.** Tally polling previously issued a write even when no lease had expired and could hold that transaction through serialization. Recovery now first checks for actual expired leases. Tally HTTP work holds no connection between lease acquisition and compare-and-set finalization. Voice and OCR intake release the precheck transaction before CPU work and offload subsequent database work from the event loop. File-backed SQLite runs nonblocking periodic WAL maintenance on a separate connection. It tries a passive checkpoint and only attempts truncation once all frames are checkpointed. Active readers remain valid, and a busy checkpoint can be retried on a later interval. The 16 MiB threshold triggers maintenance rather than setting a hard on-disk maximum. [SQLite checkpoint behavior](https://www.sqlite.org/pragma.html#pragma_wal_checkpoint)
- **Dashboard and large reads.** Dashboard revenue, order counts, warehouse stock, low stock and queue counts use tenant-scoped SQL aggregates. Recent orders and audit rows use bounded projections. Customer history aggregates spend and item counts in SQL, Tally reconciliation queries only discrepancies and the pilot scorecard uses SQL aggregates. Inventory projects joined records in one query. Orders, Tally and Approvals eagerly load the relationships needed to render a page.
- **Paginated consumers.** Inventory, products, orders, customers, approvals, Tally queue and discrepancies, aliases, intake events and incidents return bounded collections. The usual default is 50 records, the maximum is 200, and `X-Next-Cursor` identifies the next page. Existing list endpoints retain their array response. Customer ordering uses the name and ID as a tiebreaker. The UI navigates pages, sends search and filters to the server and aborts obsolete fetches. Approval and Tally badges use server counts. Tally XML remains available in the compatibility list response and the UI loads it separately on demand.
- **PostgreSQL and financial integrity.** Legacy and standard PostgreSQL URIs select psycopg in both the application and Alembic. PostgreSQL uses UTC sessions, statement and row-lock deadlines, and a tenant row lock shared by create, approve and cancel before financial rows are changed. SQLite keeps `BEGIN IMMEDIATE`. The migration adds tenant-first indexes and an atomic per-tenant order number counter backfilled from existing order numbers. The authoritative `Decimal` pricing, duplicate-SKU aggregation, stock and credit checks, idempotency fingerprints and Tally lease semantics remain in place. [PostgreSQL connection settings](https://www.postgresql.org/docs/16/runtime-config-client.html)
- **Catalog matching.** Query filters narrow explicit attributes in SQL. The fallback asks for more product detail if the catalog query remains too broad for a reliable result. ONNX inputs are capped per request and processed in 32-text batches, with bounded cached catalog matrices. The scale workload exercises the catalog path. The results below leave standalone cold ONNX capacity unmeasured.

## Benchmark method

Reused the external audit's `load_01_scale_catalog.py`, `load_02_concurrency_ladder.py` and `load_04_sustained_and_integrity.py` fixture and workload functions. The runner used unique temporary database paths and local ports. PostgreSQL used the same synthetic seed and workload with SQL probes adapted for its dialect. The original audit file and results were preserved. The 15-minute SQLite run kept the 20-client mix and 50 ms delay. It used a replacement synthetic WAV because the old temporary audio file was absent, plus the original synthetic OCR slip. Latencies and errors below use the original script definitions, including its distinction between expected conflicts and unexpected failures. Short verification tasks ran on the local host during the sustained run.

## Concurrency ladder

Each cell reports **read p95 / transaction p95 / unexpected error rate / completed workflows per second**. The targets were **≤500 ms / ≤1,000 ms / <1%**. The nominal stage durations were 15 seconds at 10 clients and 20 seconds at 25, 50 and 100. The load script counted a workflow with a recorded outcome even if the outcome was an error. The original p95 calculation omitted workflows ending in client exceptions, so the 100-client baseline latency figures cover the small subset with measurable responses.

| Concurrent clients | Baseline SQLite, 1 worker | OPT-01 SQLite, 1 worker | OPT-01 PostgreSQL, 1 worker | OPT-01 PostgreSQL, 4 workers |
| ---: | --- | --- | --- | --- |
| 10 | 422.25 ms / 349.44 ms / 0% / 61.10 | 125.73 ms / 170.25 ms / 0% / 166.29 | 72.50 ms / 162.86 ms / 0% / 154.38 | 66.72 ms / 149.16 ms / 0% / 203.47 |
| 25 | 839.47 ms / 1,172.72 ms / 0% / 55.57 | 279.15 ms / 716.24 ms / 0.84% / 136.17 | 194.79 ms / 445.10 ms / 0% / 131.67 | 385.84 ms / 652.18 ms / 0% / 142.66 |
| 50 | 6,279.77 ms / 11,813.84 ms / 5.24% / 17.40 | 447.78 ms / 1,008.13 ms / 0.85% / 133.14 | 371.18 ms / 913.35 ms / 0% / 128.77 | 872.37 ms / 1,500.73 ms / 0% / 128.35 |
| 100 | 6,077.82 ms / 6,153.62 ms / 92.96% / 6.88 | 754.29 ms / 1,882.75 ms / 0.53% / 126.06 | 712.92 ms / 1,896.78 ms / 0% / 124.59 | 1,681.10 ms / 2,947.50 ms / 0% / 122.94 |

Across all four stages the maximum completed health probe was 90.04 ms on single-worker SQLite and 43.99 ms on single-worker PostgreSQL. The additional PostgreSQL configuration used four workers with eight admission and pool slots each. It increased throughput at 10 clients and raised both p95s at 50 and 100 on this host. Its maximum health probe was 3,358.12 ms. The experiment leaves the default at one worker. The existing failed-PIN throttle is process-local, so a multi-worker deployment needs a shared limiter to enforce the same aggregate threshold.

## Spike recovery

Ran a clean 5-client stage, an 8-second 100-client burst, a 5-second quiet interval and a return to 5 clients. The low-load windows were 15 seconds in this run and 10 seconds in the original audit. Rows use the same metrics as the ladder.

| Stage | Baseline | OPT-01 |
| --- | --- | --- |
| Before spike | 138.62 ms / 151.52 ms / 0% / 77.34 | 40.21 ms / 80.55 ms / 0% / 178.30 |
| 100-client burst | 385.92 ms / 367.77 ms / 84.03% / 7.67 | 721.60 ms / 1,650.28 ms / 0.93% / 146.59 |
| Back at 5 clients | unavailable / unavailable / 100% / 0.33 | 43.48 ms / 94.56 ms / 0% / 150.63 |

The baseline lost health probes and every sampled recovery workflow timed out. OPT-01 returned 12 HTTP 503 responses during the burst, had no failed health probe across the three stages, and served 2,276 recovery workflows with zero unexpected errors. The longest health probe was 13.52 ms. No process restart was involved.

A separate one-worker PostgreSQL run used the original 10-second low-load windows and the same burst and quiet interval. It recorded zero unexpected errors and zero failed health probes across all three stages. The longest health probe was 29.94 ms. It recovered without a restart.

| PostgreSQL stage | Read p95 | Transaction p95 | Workflows/s |
| --- | ---: | ---: | ---: |
| Before spike | 39.55 ms | 89.27 ms | 143.06 |
| 100-client burst | 645.43 ms | 1,735.90 ms | 138.84 |
| Back at 5 clients | 44.42 ms | 106.69 ms | 122.11 |

## Catalog scale

The largest fixture had 50,000 SKUs in the primary tenant and 100 in each of 14 secondary tenants, for 51,400 total. The PostgreSQL run also authenticated and exercised all 15 tenants. These are individual HTTP timings, except where a p50 is given. The product and inventory responses now contain the first 50 matches and advertise the next cursor; their baseline responses contained the full collection.

| Request | Baseline SQLite | OPT-01 SQLite | OPT-01 PostgreSQL |
| --- | ---: | ---: | ---: |
| Dashboard first call | 5,549.4 ms | 59.7 ms | 136.2 ms |
| Dashboard warm call | 5,625.6 ms | 52.8 ms | 123.6 ms |
| Inventory | 6,688.5 ms / 28,146,588 B | 7.5 ms / 13,472 B | 88.8 ms / 13,472 B |
| Product catalog | 864.7 ms / 13,423,288 B | 8.0 ms / 12,981 B | 24.0 ms / 12,981 B |
| Customers | 11.4 ms | 7.1 ms | 9.3 ms |
| Voice with explicit catalog attributes, warmed p50 | 23.9 ms | 11.2 ms | 14.2 ms |
| Order creation | 22.5 ms | 20.1 ms | 27.5 ms |

A follow-up on the same large PostgreSQL fixture submitted an underspecified panel-light request. It returned HTTP 200 with five brand choices and no selected SKU. Confirmation was disabled while clarification was pending.

## SQLite 15-minute sustained load

Twenty clients and the original 50 ms inter-operation delay ran for 900 seconds. The baseline had 30 successful AI calls and this run had 43. The original script records a workflow completion for interactions that can include multiple HTTP calls. Health probes and periodic AI calls are tracked separately. Read classification includes voice-processing turns for comparability.

| Metric | Baseline | OPT-01 |
| --- | ---: | ---: |
| Completed workflows | 33,911 | 160,597 |
| Unexpected errors | 31 (0.0914%) | 12 (0.0075%) |
| Worst minute read p95 | 1,308.37 ms | 136.86 ms |
| Worst minute transaction p95 | 1,682.33 ms | 288.44 ms |
| Final minute read p95 | 1,260.36 ms | 120.50 ms |
| Final minute transaction p95 | 1,529.33 ms | 248.21 ms |
| Final minute workflows/s | 30.82 | 181.62 |
| Peak sampled WAL | 345.77 MiB | 38.93 MiB |
| Orders persisted, including the initial storm | 5,124 | 24,044 |

Read and transaction p95 remained within target in **all 15 minutes**. Eleven reported errors were HTTP 503 backpressure, and one reported error was a client-side exception without a recorded final HTTP status. SQLite integrity check returned `ok` and foreign-key check returned zero rows. Direct checks found zero negative or over-reserved balances, duplicate order numbers, duplicate idempotency keys, duplicate Tally rows, cross-tenant financial references, pricing or total mismatches, credit balance mismatches, and reservation balance mismatches.

| Minute | Workflows/s | Read p95 (ms) | Transaction p95 (ms) | Unexpected errors | WAL max (MiB) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 200.95 | 115.75 | 176.56 | 1 | 8.48 |
| 2 | 182.23 | 121.50 | 240.21 | 0 | 15.23 |
| 3 | 176.15 | 126.32 | 265.24 | 1 | 21.22 |
| 4 | 178.08 | 121.17 | 271.89 | 0 | 21.22 |
| 5 | 175.35 | 123.88 | 266.93 | 1 | 21.22 |
| 6 | 169.07 | 133.50 | 288.44 | 2 | 23.05 |
| 7 | 177.63 | 124.75 | 259.96 | 0 | 22.17 |
| 8 | 175.93 | 126.10 | 268.17 | 0 | 22.17 |
| 9 | 178.00 | 122.38 | 258.87 | 0 | 19.46 |
| 10 | 167.30 | 136.86 | 281.87 | 2 | 38.93 |
| 11 | 179.78 | 123.71 | 251.32 | 0 | 38.93 |
| 12 | 179.28 | 124.30 | 248.45 | 0 | 38.93 |
| 13 | 175.07 | 129.99 | 253.93 | 4 | 38.93 |
| 14 | 180.17 | 124.01 | 244.31 | 1 | 24.27 |
| 15 | 181.62 | 120.50 | 248.21 | 0 | 25.92 |

## Financial integrity and migrations

| Verification | SQLite | PostgreSQL 16 |
| --- | --- | --- |
| Fresh migration to `4f6b127ac801` | Passed | Passed |
| Upgrade with an existing order | Preserved `SO-2026-00150` and assigned `SO-2026-00151` to the next order | Same |
| Held database lock, then release and same-key retry | HTTP 503 in 808.25 ms with no order committed. Retry returned HTTP 200 and replay returned the same order ID. | HTTP 503 in 1,011.08 ms with no order committed. Retry returned HTTP 200 and replay returned the same order ID. |
| 30 concurrent scarce-stock attempts | 13 accepted, 17 cleanly rejected, 195 of 200 pieces reserved | Same |
| 20 concurrent credit attempts | ₹2,596 outstanding against ₹5,000 limit | One confirmed and 19 held for approval. ₹2,596 outstanding against ₹5,000 limit. |
| 20 same-key attempts across identical and conflicting payloads | One committed order and 10 conflicting payloads returned HTTP 409 | Same |
| 16 parallel simulated Tally calls across five vouchers | Zero duplicate queue rows | Same |
| 14 other synthetic tenants | Zero order leaks and 14 cross-tenant cancellations returned HTTP 404 | Same |

The PostgreSQL storm, both ladder configurations and the spike fixture passed direct checks for stock bounds, unique order numbers, idempotency keys, Tally uniqueness, tenant associations, authoritative prices, line and tax totals, customer exposure and inventory reservations. The storm checked the credit limit directly. The mixed ladders checked outstanding balances against committed orders and allowed the owner overrides exercised by the workload. PostgreSQL reported the tested stock, idempotency and Tally constraints as validated. The SQLite concurrency ladder and spike fixtures each passed the integrity and foreign-key checks, with zero invalid inventory balances and duplicate Tally rows.

## Cumulative verification

- **Backend** 113 pytest cases passed on the isolated default SQLite test suite, including pinned-pool recovery, admission, WAL behavior with an active reader, paginated query counts, Tally backpressure and large-catalog clarification. PostgreSQL 16 verification used the isolated Alembic fixtures and workloads listed above.
- **Frontend** TypeScript and the Vite production build passed. Lint passed, and three Vitest cases passed. Both checked-in Playwright journeys and an additional inventory/customer pagination smoke test passed on Chromium with the production build and a freshly migrated SQLite fixture.
- **Operational database** The SHA-256 of `backend/mandiflow.db` remained `771dbadc89ef15b3d4fb2e84ec0f7f56a407531c7bc008f0cd9ac38ccd0a0055`.

## Configuration and code references

- [Environment defaults](../../../.env.example), [API admission and health route](../../../backend/app/main.py#L32), [authentication session lifecycle](../../../backend/app/core/security.py#L128), [database pool and WAL management](../../../backend/app/core/database.py)
- [Dashboard aggregates](../../../backend/app/api/endpoints/dashboard.py#L15), [keyset pagination](../../../backend/app/core/pagination.py), [frontend pagination](../../../frontend/src/hooks/usePagedCollection.ts), [query indexes and order-number backfill](../../../backend/alembic/versions/4f6b127ac801_opt01_scalability.py#L49)
- [Order write locking](../../../backend/app/services/order_service.py#L74), [Tally queue and lease handling](../../../backend/app/services/tally_service.py), [catalog clarification](../../../backend/app/services/catalog_matcher.py), [backend regression tests](../../../backend/tests/test_opt01_scalability.py)

The 15-minute result applies to SQLite at 20 clients. PostgreSQL was measured in the catalog, short concurrency ladder, spike and financial integrity tests. The observations describe these local workloads. Production traffic, remote database latency, live Tally throughput and cold ONNX capacity remain unmeasured.
