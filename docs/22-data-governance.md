# 22 — Data Governance: Collection, Storage and Processing Standards

Status: **binding standards, 2026-12-11**. As universe/data volume grows (285 companies today,
14k pipeline programs, ~9 min full SEC re-ingest), these rules are how every future collector,
store, and processor must behave. Enforcement is in code where marked; the rest is review discipline.

## 1. Principles

1. **Raw zone is evidence, DB is working set.** Every external payload lands immutably in
   `data/raw/{source}/{dataset}/as_of=.../{sha256}.{ext}` (+ `.meta.json`) with a `raw_object`
   catalog row and a `run` manifest. Nothing in the raw zone is ever deleted or rewritten;
   identical bytes dedupe by sha256. Any DB row must be re-derivable from raw payloads + code.
2. **Collect wide at ingest, store narrow in tables.** Ingest captures full payloads (that is the
   raw zone's job). DB tables store only curated, referenced subsets.
3. **Point-in-time or it didn't happen.** Facts keyed by `filed_at`; snapshots filter
   `filed_at <= T` and price `date <= T`. No exceptions, no "latest available" shortcuts in
   historical paths.
4. **Every number traces.** Normalized rows carry `fact_id`; graph edges carry evidence
   (quote + locator + source URL); valuations store method arithmetic. A number without a
   trace path is a bug.
5. **Idempotent by construction.** Re-running any ingest/build is a no-op or a clean upsert
   (natural keys: NCT id, (symbol,date), (cik,tag,fact hash), edge triple). Tests assert this.

## 2. Retention classes (what lives where, how long)

| Class | Store | Retention rule | Enforcement |
|---|---|---|---|
| Raw payloads (SEC, CT.gov, prices, FRED) | raw zone files | Forever; dedupe by sha256; never edit | `write_raw` immutability |
| `fact` (XBRL working set) | Postgres | **Only facts referenced by `company_fundamental` survive a build** — prune runs automatically at end of `ii fundamentals build` (`--no-prune` opts out) | `fundamentals.prune_unreferenced_facts` |
| `company_fundamental` | Postgres | Permanent (normalized, point-in-time) | — |
| `pipeline_program.raw` | Postgres | **Always `{}`** — full JSON only in raw zone | ingest code (trials.py) |
| `prices_daily` | Postgres | Permanent append-only (324 MB at 285 tickers is acceptable) | upsert on (symbol,date) |
| Snapshots (ranking, portfolio, sector sleeves, master) | Postgres | Keep all (small, dated, versioned) | unique (as_of, sector, version) upserts |
| Regime artefacts | `data/normalized/regime/` | Latest per entity (overwritten per run) | publish step |
| Graph edges | Postgres | Immutable history: close with `valid_to`, never delete; partial unique index on open triple | store layer |

2026-12-11 baseline after first enforcement: DB 6,259 MB → 1,412 MB (fact 5,127 → 511 MB);
remaining facts exactly equal normalized rows (1,061,323).

**Adding a curated metric later** requires re-ingest (`ii ingest sec <tickers>`) to repopulate
pruned facts — by design: the raw payloads in the zone make this a re-derivation, not a loss.

## 3. Collection standards (new source onboarding checklist)

A new data source is only onboarded when ALL of these exist:
1. Raw payloads written via `write_raw` + `record_raw` under a `record_run` manifest.
2. A parser producing typed rows with a **pure function** (JSON → row) covered by fixture tests.
3. Natural-key upserts (idempotent re-runs proven by test or doctor counts).
4. A retention class assigned from §2 (which table, what gets pruned, what stays raw-only).
5. Rate-limiting via shared `HttpClient` (per-host limiter + retry/backoff); SEC traffic always
   sends a real `SEC_USER_AGENT` (doctor warns on placeholder).
6. Sponsor/entity matching rules written down (fuzzy matches are logged with counts, never silent —
   see trials ingest matched/seen stats).

## 4. Processing standards

- **Normalize once, read normalized everywhere.** Analysis code reads `company_fundamental` /
  snapshots, never raw `fact` outside the normalize step and prune.
- **Version every formula**: valuation `method_version`, ranking/portfolio/rNPV registry versions
  stamped on every snapshot row. Changing a formula = new version string, never silent edit.
- **Build order is a contract**: fundamentals build runs normalize → peers → sectors → positions →
  exposure → valuation → prune. New steps append at the end; never reorder consumers before producers.
- **Walk-forward/causal inference only** for regime and any future learned model (forward filter;
  no smoothed/backfilled states in published tables).

## 5. Growth guardrails (`ii doctor`)

Doctor prints DB size, unreferenced-fact count, and raw-zone size, with WARN thresholds:
DB > 10 GB, unreferenced facts > 100k. Budgets at current scale (285 companies):
DB ≤ ~2 GB steady-state after prune, raw zone grows ~15-30 MB per full re-ingest cycle.
Crossing a WARN threshold means: run the prune/build, then investigate the collector — never
just VACUUM around a broken rule.

## 6. What we deliberately do not do
- No paid data (IQVIA/Compustat-style) — free/public sources only, gaps documented as nulls.
- No deleting raw payloads, graph history, or snapshots to save space (the cheap stuff).
- No storing bulk JSON in Postgres (`raw` columns stay `{}`; JSONB only for small structured payloads like snapshot payloads and program conditions/phases).
- No per-analysis copies of fact tables; prune keeps one working set.

## Sources / precedent
Internal: docs/02 (provenance), docs/10 (retention cleanup record). External pattern references:
raw-zone/lakehouse medallion practice (immutable bronze layer), SEC EDGAR fair-access policy.
