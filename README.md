# Intelligent Investor (working name)

A supply-chain, valuation and oversubscription research system for US-listed equities.
First vertical: **healthcare** (therapeutics, tools, devices, diagnostics, distributors).

The product intent lives in `Objective.md` and `Documentation.md` (kept unversioned). The
engineering design lives in `docs/`, starting with `docs/README.md`.

> Research tool, not investment advice. No paid market data. Every published number must be
> traceable to a public source.

## Status

Phase 0, Phase 1 and the Phase 3 graph/extraction first cut run locally: local Postgres,
immutable raw zone, SEC + FRED ingestion, universe mapping, regime model, recursive
USGS/openFDA/SEC extraction, review queue and tests. See `docs/10-implementation-status.md`.

Current coverage: 900 seed names → 98 in-vertical → 20 piloted companies with 532k XBRL facts,
62k macro observations, four supply chains, 27 mineral facts and 90 published graph edges.

## Quick start

```bash
make setup
cp .env.example .env          # set SEC_USER_AGENT to a real contact email
make db-up
make migrate

make universe                 # parse + map data/universe/USmarkcapCompanies.csv
make universe-report
make ingest-healthcare        # top 20 in-vertical names
make ingest-fred
make prices
make regime
make graph                    # seed chains, compute chokepoints, report
make extract ROOTS=anchor_demand:imaging_mri
make extract-report
make graph-review
make test
```

The seed CSV is a third-party TradingView snapshot. It is gitignored under `data/universe/`, is
used only as an input, and its scraped prices are never published.

## Layout

```
src/ii/            pipelines and CLI
config/            reviewable universe + FRED series config
sql/               append-only migrations
infra/             local docker compose
data/              gitignored raw/normalized/universe data
docs/              design + methodology + phase plan
tests/             unit and DB integration tests
frontend/          legacy sketch, to be replaced at launch
```

## Guardrails

- Free public data only; no paid APIs in the critical path.
- Point-in-time fundamentals (`filed_at`, not `period_end`).
- Immutable raw payloads with sha256, URL and retrieval time.
- Deterministic scoring; LLMs may only extract with a verbatim quote and locator.
- Small-cap chokepoint suppliers are graph-visible but not investable until the universe is
  expanded.
