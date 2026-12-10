# Intelligent Investor (working name)

A supply-chain, valuation and oversubscription research system for US-listed equities.
First vertical: **healthcare** (therapeutics, tools, devices, diagnostics, distributors).

The product intent lives in `Objective.md` and `Documentation.md` (kept unversioned). The
engineering design lives in `docs/`, starting with `docs/README.md`.

> Research tool, not investment advice. No paid market data. Every published number must be
> traceable to a public source.

## Status

Phase 0, Phase 1, Phase 2 and the Phase 3 graph/extraction first cut run locally: local Postgres,
immutable raw zone, SEC + FRED + price ingestion, universe mapping, normalized point-in-time
fundamentals, peer sets, valuation preview, regime model, recursive USGS/openFDA/SEC extraction,
10-Q parsing, review queue, local API with review actions, company detail, chain explorer and
results dashboard. See `docs/10-implementation-status.md`.

Current coverage: 900 seed names → 98 in-vertical → 98 companies with 1.98M XBRL facts, 227,851
normalized fundamental rows, 445k daily price rows, 72,891 macro observations, four supply chains,
27 mineral facts and 88 published graph edges plus a 6-edge SEC review queue. 87 of 98 names have a
peer-multiple fair-value range; clinical-stage names are gated out rather than forced into a
revenue multiple.

## Quick start

```bash
make setup
cp .env.example .env          # set SEC_USER_AGENT to a real contact email
make db-up
make migrate

make universe                 # parse + map data/universe/USmarkcapCompanies.csv
make universe-report
make ingest-healthcare LIMIT=98
make ingest-fred
make prices
make prices-companies
make regime
make fundamentals             # normalize + peers + valuation preview
make fundamentals-report
make graph                    # seed chains, compute chokepoints, report
make extract ROOTS=anchor_demand:imaging_mri
make extract-report
make graph-review
make api                      # http://localhost:8000/api/health
make ui                       # http://localhost:5678/results
make test
```

The seed CSV is a third-party TradingView snapshot. It is gitignored under `data/universe/`, is
used only as an input, and its scraped prices are never published.

## Layout

```
src/ii/            pipelines, API and CLI
config/            universe, fundamentals, FRED and graph config
sql/               append-only migrations
infra/             local docker compose
data/              gitignored raw/normalized/universe data
docs/              design + methodology + phase plan
tests/             unit and DB integration tests
frontend/          Next.js results dashboard (`/results`); legacy home sketch preserved
```

## Guardrails

- Free public data only; no paid APIs in the critical path.
- Point-in-time fundamentals (`filed_at`, not `period_end`).
- Immutable raw payloads with sha256, URL and retrieval time.
- Deterministic scoring; LLMs may only extract with a verbatim quote and locator.
- Small-cap chokepoint suppliers are graph-visible but not investable until the universe is
  expanded.
