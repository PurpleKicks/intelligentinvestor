# 01 — System Design

## 1. Goals and non-goals

### Goals

- Ingest free public data reproducibly, with provenance.
- Build a versioned, deep supply-chain graph for the US-listed healthcare vertical.
- Score every node for valuation, oversubscription and chokepoint durability.
- Produce a small model portfolio plus a full, explainable audit trail.
- Serve a fast, public, no-login web app for < $20/month at launch.
- Make each phase independently testable; no phase blocks the next phase's test.

### Non-goals (for now)

- Live quotes, intraday data, options, futures, commodities, FX trading.
- User accounts, brokerage connection, order placement.
- Real-time news ingestion at scale.
- Any paid data or paid LLM dependency in the critical path.
- Full coverage of all 11 GICS sectors. One vertical first.

## 2. Architecture at a glance

```
                    ┌──────────────────────────────────┐
                    │ Free public sources              │
                    │ SEC EDGAR · FRED · FDA · Trials  │
                    │ USGS · USITC/Comtrade · Patents  │
                    │ CMS · yfinance · company IR      │
                    └───────────────┬──────────────────┘
                                    │ scheduled pulls (rate-limited, cached)
                    ┌───────────────▼──────────────────┐
                    │ Ingest workers (Python)          │
                    │ raw immutable objects → S3       │
                    │ run manifest + checksums         │
                    └───────────────┬──────────────────┘
                                    │ normalize, validate, entity-resolve
                    ┌───────────────▼──────────────────┐
                    │ Normalized zone                  │
                    │ Parquet in S3 (partitioned)      │
                    │ Postgres catalog + core tables   │
                    └───────┬─────────────────┬────────┘
                            │                 │
              ┌─────────────▼───────┐  ┌──────▼──────────────────┐
              │ Graph builder       │  │ Model runners            │
              │ DuckDB + NetworkX   │  │ regime · valuation ·     │
              │ depth, chokepoints  │  │ oversubscription ·       │
              │ dependency weights  │  │ portfolio · backtest     │
              └─────────┬───────────┘  └──────────┬───────────────┘
                        └───────────┬─────────────┘
                                    │ publish (versioned, atomic)
                    ┌───────────────▼──────────────────┐
                    │ Serving zone                     │
                    │ S3 JSON artifacts + Postgres     │
                    │ read model, model_version, as_of │
                    └───────────────┬──────────────────┘
                                    │
                    ┌───────────────▼──────────────────┐
                    │ FastAPI on Lambda (Mangum)        │
                    │ Next.js on Amplify / S3+CloudFront│
                    └──────────────────────────────────┘
```

## 3. Components

### 3.1 Ingest

One module per source under `pipelines/ingest/`. Each module:

- declares its source, endpoints, auth, rate limit and schedule in a manifest;
- writes the raw response unchanged to `s3://ii-raw/{source}/{endpoint}/{as_of}/{hash}.{ext}`;
- writes a `run` record (started_at, finished_at, status, rows, bytes, errors);
- is idempotent: re-running the same date does not duplicate facts;
- respects the source's terms (SEC User-Agent + 10 req/s; openFDA keys; polite backoff).

Initial sources: SEC submissions/XBRL/EFTS, FRED, openFDA/Drugs@FDA/Orange Book, FDA shortage
list, ClinicalTrials.gov v2, PatentsView, USGS Mineral Commodity Summaries, USITC/UN Comtrade,
CMS (ASP/Part D), yfinance (prices), company IR releases (only where machine-readable).

### 3.2 Normalize

Turns raw payloads into typed tables with a stable schema. Rules:

- Never overwrite a normalized row; write a new version with `valid_from` / `valid_to`.
- Attach `source_fact_id` to every value.
- Preserve the original units and currency; normalize to USD only in a derived view.
- Fail loudly on schema drift; never silently drop an unknown field.

### 3.3 Entity resolution

The hardest failure mode in this project. Three keys:

- `cik` (SEC) is the primary key for issuers.
- `ticker` is a *security* attribute, not a company attribute; tickers change.
- `product/asset` is a separate entity (a drug, device, trial, patent) linked to one or more
  companies.

Resolution pipeline: exact CIK → exact ticker → normalized name + exchange → fuzzy match with
manual review queue. Every automatic match stores a confidence and the evidence used. Unresolved
matches are quarantined, never guessed into the graph.

### 3.4 Graph builder

- Loads normalized nodes/edges into DuckDB.
- Validates the DAG, detects cycles, and labels them as `equipment_cycle` or `byproduct_cycle`.
- Traverses to configurable depth (default 6, max 12) and computes per-node:
  - downstream dependency weight (how much of the vertical depends on it),
  - upstream concentration,
  - chokepoint score,
  - evidence coverage.
- Publishes `graph_nodes.parquet`, `graph_edges.parquet`, `graph_metrics.parquet` per version.

### 3.5 Model runners

Deterministic Python, one package per model family. `pandas` for tabular transforms, `numpy`/
`scipy` for math, `hmmlearn` (or a small custom HMM) for regime, `networkx` for graph metrics,
`duckdb` for columnar scans:

- `models/regime` — market and sector HMM.
- `models/valuation` — archetype dispatch (multiples, reverse DCF, rNPV).
- `models/oversubscription` — rule scorecard from the methodology registry.
- `models/chokepoint` — graph metrics + structural criteria.
- `models/portfolio` — composite score, EV, weights, cash switch.
- `models/backtest` — point-in-time replay and metrics.

Each runner writes a `score_run` with `model_version`, `methodology_version`, `as_of`, and a
per-entity contribution breakdown.

### 3.6 Publish

Publishing is atomic and versioned:

1. write a new artifact set under `s3://ii-serving/{vertical}/{model_version}/{as_of}/`;
2. validate counts, schema, and a sample of invariants;
3. flip a small `current.json` pointer;
4. write a `publish` record with the git SHA of the pipeline.

The API never reads a half-written artifact. Rollback = flip the pointer back.

### 3.7 API

FastAPI, read-only, no auth. Deployed as a Lambda container via Mangum. No pandas/DuckDB at
request time — only Postgres or small precomputed JSON.

| Method | Path | Returns |
|---|---|---|
| GET | `/v1/meta` | data freshness, model versions, build SHA |
| GET | `/v1/market/regime` | current market state probabilities + drivers |
| GET | `/v1/sectors` | healthcare sub-sectors + regime |
| GET | `/v1/chains` | chain list, depth, node counts, chokepoint counts |
| GET | `/v1/chains/{slug}` | full chain, levels, nodes, edges, evidence |
| GET | `/v1/nodes/{id}` | node detail, scores, contributions, evidence |
| GET | `/v1/companies/{ticker}` | company profile, archetype, valuation, scores |
| GET | `/v1/scores?vertical=healthcare` | ranked table, filters, pagination |
| GET | `/v1/portfolio/latest` | holdings, weights, cash, EV, rationale |
| GET | `/v1/portfolio/history` | versioned portfolio snapshots + performance |
| GET | `/v1/signals` | rule-based signal feed ("why this fired") |
| GET | `/v1/methodology/{vertical}` | registry spec + changelog |
| GET | `/v1/evidence/{id}` | source locator, quote, retrieved_at, hash |

Rules: ETag + Cache-Control; 5-minute cache at the edge for live-ish endpoints; immutable
artifacts cached for a day. Rate-limit by IP at CloudFront/WAF if abused. CORS limited to the
site origin.

### 3.8 Web

Next.js (App Router) on Amplify Hosting. Static-first: most pages are ISR/SSG from the serving
artifacts. No client-side secrets. See `08-frontend-design.md`.

### 3.9 Ops and orchestration

GitHub Actions for scheduled batch jobs:

| Job | Cadence | Typical runtime |
|---|---|---|
| Prices (yfinance EOD) | weekdays 22:30 UTC | 5–15 min for 900 names |
| FRED macro | daily | < 2 min |
| SEC filings/facts | daily incremental | 10–30 min |
| FDA/trials/patents | weekly | 10–30 min |
| Graph rebuild + scores | weekly | 15–45 min |
| Portfolio + publish | monthly (first trading day) | 5–10 min |
| Backtest | on demand / monthly | 30–120 min |

If GitHub Actions minutes become the constraint, move the long jobs to AWS Batch/Fargate Spot;
the code is the same. Every job is runnable locally with `make run <job>`.

## 4. Storage decisions

| Data | Store | Reason |
|---|---|---|
| Raw payloads | S3, immutable | audit, replay, cheap |
| Normalized + curated | Parquet in S3 | columnar, versioned, cheap |
| Catalog, entities, edges, scores, portfolios | Postgres | transactions, joins, recursive CTEs |
| Analytics/backtests | DuckDB over Parquet | fast scans, zero infra |
| Serving | S3 JSON + Postgres read model | cacheable, atomic publish |

Why not CSV as the system of record: no types, no null semantics, no nested structures, silent
schema drift, poor compression, no partitions. CSV is accepted as an **input** (the 900-name
universe) and as an **export**, never as the pipeline backbone.

Why not Neo4j: the graph is a DAG of ~10k nodes and ~50k edges for healthcare, not billions.
Postgres recursive CTEs + DuckDB/NetworkX are enough, and they keep one fewer system to operate.
Revisit only if traversal latency becomes a product problem.

## 5. Environments

**Current stage: local only.** Everything runs on the developer machine: Docker Postgres, the
local filesystem for raw/normalized data, and `uv run ii ...` for jobs. Staging and production
are defined below but are deliberately deferred until the portfolio works locally.

| Env | Purpose | Data | Hosting |
|---|---|---|---|
| `local` | development (active) | full snapshot on disk | docker compose (Postgres) + local FS |
| `staging` | integration, preview | full snapshot, separate bucket | Amplify preview + Lambda alias |
| `prod` | public | full snapshot | Amplify + Lambda + S3 + Postgres |

Config is environment variables; secrets live in `.env` locally, GitHub Actions secrets and AWS
SSM at launch. No secret ever reaches the browser.

## 6. Cost model

**Build stage: $0/month.** Local Docker, local disk, free data sources. The table below is the
launch-stage estimate and is not being spent now.

| Item | Assumption | Monthly |
|---|---|---|
| S3 raw + normalized + serving | < 20 GB, few requests | ~$1 |
| CloudFront / Amplify hosting | < 50 GB transfer | $0–5 |
| Lambda API | < 1M requests, low GB-s | $0 |
| Postgres | Neon/Supabase free, or RDS t4g.micro | $0–15 |
| GitHub Actions | private repo, 2,000 min free | $0 (watch usage) |
| LLM | Gemini/Groq free tiers, cached | $0 |
| Domain | existing purplekicks.com | $0 |
| **Total** | | **~$0–20** |

Cost guardrails: no NAT Gateway, no always-on Fargate, no RDS Multi-AZ at launch, no paid
observability. CloudWatch alarms only on broken jobs and stale data.

## 7. Failure modes and mitigations

| Failure | Impact | Mitigation |
|---|---|---|
| yfinance rate limit / schema change | stale prices | validation, fallback Stooq, visible "stale" badge |
| SEC rate limit / block | no filings | User-Agent, 10 rps, exponential backoff, cache, multiple IPs only if allowed |
| LLM hallucinates an edge | wrong graph | citation required, deterministic validators, human review queue |
| Entity mismatch | wrong company scored | confidence + quarantine, never silent |
| Schema drift at a source | broken pipeline | contract tests, loud failure, last-good snapshot |
| Look-ahead in backtest | fake performance | as-of joins, filing dates, event dates, audit tests |
| Graph cycle | infinite traversal | cycle detection + edge-type whitelist |
| Artifact partially written | broken UI | atomic publish + pointer flip |
| Cost spike | budget | budget alarms, no NAT, no always-on compute |

## 8. Repository layout

Phase 0 is local-first. The layout below is what exists now; production wrappers (`apps/api`,
`apps/web`, deploy workflows) are added at the end without moving the pipeline code.

```
intelligentinvestor/
  src/ii/
    config.py                # env-driven settings
    logging.py
    db.py                    # psycopg connection, migrations, helpers
    rawstore.py              # immutable raw zone (local FS now, S3 later)
    http.py                  # rate limiter, retries, SEC-specific errors
    run.py                   # run manifest context manager
    identifiers.py           # CIK / ticker normalisation
    universe.py              # seed CSV parsing, classification, coverage report
    cli.py                   # `ii` command
    ingest/
      sec.py                 # submissions, XBRL facts, ticker map
      fred.py                # macro series (keyless CSV or API)
  config/
    universe.yaml            # reviewable healthcare mapping
    fred_series.yaml         # regime feature set
  sql/                       # append-only migrations
  infra/
    docker-compose.yml       # local Postgres 16 on :5433
  data/                      # gitignored
    universe/                # seed CSV
    raw/                     # raw/{source}/{dataset}/as_of=.../{sha256}.{ext}
    normalized/              # Phase 2+
    logs/
  tests/
  docs/
  frontend/                  # legacy sketch; to be replaced by apps/web at launch
```

Design rules that the layout enforces:

- Pipelines never import the web app; the web app never imports pandas or DuckDB.
- `data/raw` keys are identical to the future S3 keys. Swapping storage backends is a writer
  change, not a pipeline change.
- Migrations are append-only; `sql/` is checksummed at apply time.
- `config/` is the reviewable home for universe and methodology decisions, not code.

The current `frontend/` sketch will be replaced by `apps/web/` at the end of the build. Keep only
the primitive idea (`elements/`), not the code.

## 9. ADRs

- **ADR-001 — Batch-first, static-serving.** Chosen for cost, reproducibility and because the
  product horizon is 3–12 months, not intraday.
- **ADR-002 — Postgres + Parquet + DuckDB, not a graph DB.** Chosen for operational simplicity.
- **ADR-003 — Provenance table as a first-class citizen.** Chosen because explainability is the
  product's defensibility.
- **ADR-004 — Versioned methodology registry.** Chosen to prevent cross-sector copy-paste.
- **ADR-005 — No auth at launch.** Chosen for speed; design leaves a seam for accounts later.
- **ADR-006 — Atomic publish with pointer flip.** Chosen so the public site never serves a
  half-built model.

## 10. Open design risks

- Graph extraction quality is the single biggest technical risk. Budget for human review.
- Free healthcare data is asymmetric: FDA/trials/patents are rich; prescription volumes and
  net pricing are mostly paid. We need honest proxies and confidence penalties.
- The 900-name current universe is survivorship-biased for backtests; the backtest universe must
  be reconstructed from SEC.
- LLM cost/rate limits may force a queue-and-cache design rather than on-demand extraction.
