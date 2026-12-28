# MedTrack performance review and verification

## Scope

Local functional/regression tests and a disposable PostgreSQL 17 benchmark, not a production SLA or deployment. Two synthetic tenants each have 2,000 materials, work orders, shortages, sales orders, deliveries, and invoices, plus repeated-component BOM and 100-line work-order fixtures. Eight representative API paths use authenticated requests through the app's ASGI middleware and real PostgreSQL I/O. No real customer data was used. The prior run includes the earlier request/SQL optimizations; the second run additionally uses paginated MRP, shortage count and non-locking batch availability reads. This comparison does not represent the original unmodified repository.

## Measurements

Each run uses 20 samples per endpoint at each concurrency (160 requests per level, 640 per run). P95 range is across eight endpoints, in milliseconds; throughput is aggregate requests/sec. Both runs had zero HTTP errors. These local results are hardware/workload dependent and include application serialization, but not browser/network time.

| Concurrent requests | Earlier req/s | Optimized req/s | Earlier endpoint P95 range (ms) | Optimized endpoint P95 range (ms) |
|---:|---:|---:|---:|---:|
| 1 | 12.95 | 43.67 | 29–624 | 14–79 |
| 10 | 14.91 | 39.66 | 833–1,358 | 452–667 |
| 25 | 15.49 | 34.33 | 1,693–2,680 | 824–1,308 |
| 50 | 14.60 | 29.59 | 3,460–5,592 | 1,629–3,104 |

At single concurrency, shortage dashboard endpoint P95 fell from 411.10 to 14.19 ms and MRP list P95 from 624.41 to 21.67 ms. The shortage count response is 14 bytes instead of 770,671 bytes; the 50-row MRP page is 29,162 bytes instead of 1,155,781 bytes. MRP summary totals include all matching tenant suggestions, not just the visible page. The original list endpoints remain available for existing clients. Actual stock reservations/issues retain locking; availability previews do not take write locks.

Frontend production bundle entry: 1,702.31 → 1,022.05 kB (uncompressed, ~40% smaller); remaining bundle-size warning is not eliminated. Regression: 814 Python tests passed, 9 skipped; 153 frontend tests passed; production build succeeded.

## Reproduce

Create an **empty**, isolated PostgreSQL database named `medtrack_perf_disposable` on localhost using a dedicated non-default port, e.g. 55432. Never point the benchmark at a development or production database. The script verifies the URL and refuses a database containing tables. Run from repository root with installed project dependencies:

```sh
python -m scripts.performance.benchmark \
  --database-url postgresql+asyncpg://perf@127.0.0.1:55432/medtrack_perf_disposable \
  --rows 2000 --rounds 20 --concurrency 1 10 25 50
```

It creates synthetic schema/data, exercises MRP generation and reads, records payloads/latency, and compares EXPLAIN (ANALYZE, BUFFERS) with experimental indexes. The database is deliberately not dropped by the script; discard it and create an empty disposable database before the next run. P99 estimates are unstable at 20 samples per endpoint. A sustained staging/network/browser workload with realistic traffic and data is required before setting SLA targets.

## Index experiments (disposable database only)

| Candidate | Earlier execution time → indexed (ms) | Second run (ms) | Decision |
|---|---:|---:|---|
| Subcontract list by tenant/supplier, ordered by date | 1.170 → 0.142 | 1.198 → 0.041 | Review for migration; both runs reduced shared buffer hits 40 → 1. |
| Work-order lines by tenant/work order | 0.102 → 0.356 | 0.106 → 0.119 | Do not add on current evidence. |
| Active invoice tenant/date | 1.793 → 5.848 | 2.501 → 1.349 | Not selected by planner; do not add on current evidence. |

Candidate for approved migration after checking real query plans and existing index overlap:

```sql
CREATE INDEX CONCURRENTLY ix_subcontract_tenant_supplier_created_active
ON subcontract_orders (tenant_id, supplier_id, created_at DESC, id)
WHERE NOT is_deleted;
```

No production index created. Use normal reviewed Alembic migration procedure, including suitable transaction handling for CONCURRENTLY, then verify on staging.

## Error diagnostics

The DB logger attempts a bounded insert, then persists failed diagnostics in a private SQLite retry spool. Configure `ERROR_LOG_SPOOL_PATH` on a writable persistent, access-controlled volume. Compose includes a named volume; other deployment types must provision one. Replay is idempotent by error ID, uses bounded batches/backoff, and acknowledges only successful insert. The spool is bounded (1,000 diagnostics, 64 KiB per diagnostic); overflow evicts oldest entries with warnings. Monitor warnings, backlog, disk, and database recovery; disk loss or process termination before durable enqueue can still lose logs. This is not a replacement for centralized logging.

## Follow-up before production rollout

- Confirm intended report/finance permissions: `tenant_admin` has global permissions in the shared role mapping but was denied by secondary hardcoded endpoint role allowlists. Benchmark uses an authorized synthetic `admin`; permissions not broadened without business approval.
- Address the remaining multi-second P95 at 50 concurrent requests using sustained staging telemetry and actual query/request mix. Validate real network, browser, and database performance; add targeted indexes only with evidence.
- Validate production persistent volume and alerting, migration status, and deployment smoke/regression tests. No production environment was modified.
