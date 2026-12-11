# Intelligent Investor — Design Documentation

Status: **design phase, no production code yet**
Working name: Intelligent Investor (see `09-decisions-and-open-questions.md` for the trademark question)

This folder is the source of truth for *how* the system is built and *why*. The root
`Objective.md` and `Documentation.md` are the product intent; these docs are the engineering
contract.

## The thesis, in one paragraph

Retail investors lose because institutions see the whole dependency chain and retail sees a
ticker. We build a continuously updated map of the US equity market as a set of supply chains,
score every node for **valuation**, **oversubscription** (demand > capacity to deliver) and
**chokepoint durability** (supply cannot be replaced quickly), adjust for **market and sector
regime**, and publish a small, explainable model portfolio for a 3–12 month horizon. Every
number must be reproducible from a cited public source. No paid market data.

## Locked decisions

| # | Decision | Choice |
|---|---|---|
| D-001 | First vertical | **Healthcare**: therapeutics + life-science tools + devices + diagnostics + distributors |
| D-002 | First build shape | **Vertical slice**, but covering the major therapeutic areas (oncology, GLP-1/metabolic, immunology, rare disease), not a single disease |
| D-003 | Chain depth | **Deep trees**, down to raw materials and critical metals where they exist |
| D-004 | Valuation | **Stage-aware**: commercial → peer multiples + reverse DCF; late clinical → rNPV; Phase 1–2 → watchlist only |
| D-005 | Oversubscription | **Rule-based scorecard** derived from Daniel Priestley's *Oversubscribed* (demand/supply tension, innovation, relationships, convenience, price) + evidence cards |
| D-006 | Score weights | Start with proposed priors (30/20/20/15/15 + confidence multiplier); keep a documented path to learn weights from history |
| D-007 | Portfolio | 10–20 names, score-weighted, sector caps, monthly rebalance, cash/T-bill switch on market regime |
| D-008 | Validation | **Point-in-time backtest** 2010–2025, survivorship-inclusive, filing-date fundamentals, vs SPY/QQQ/60-40 |
| D-009 | Universe | User's `USmarkcapCompanies.csv` (900 TradingView-ranked names) for the current investable set; 100 healthcare by sector label plus chain names in other sectors (distributors, CROs, industrial gases); SEC-derived point-in-time universe for backtests |
| D-010 | Stack | Next.js (Amplify) · FastAPI (Lambda) · S3 · Postgres · Parquet + DuckDB · GitHub Actions |
| D-011 | Users | No accounts at launch; portfolio is a public, versioned model portfolio |
| D-012 | Data | Free/public sources only; no paid market data, no paid LLM dependency |

## Reading order

1. `01-system-design.md` — components, data flow, storage, compute, API, cost.
2. `02-data-and-provenance.md` — source catalog, schemas, quality gates, point-in-time rules.
3. `03-knowledge-graph.md` — node/edge model, depth, extraction, chokepoint math.
4. `04-methodology-registry.md` — the "no copy-paste across sectors" rule and how logic is versioned.
5. `05-healthcare-vertical.md` — the first vertical in full: archetypes, valuation, scorecard, deep chains.
6. `06-portfolio-and-backtest.md` — expected value, construction, cash switch, validation.
7. `07-phase-plan.md` — phases 0–7, deliverables, acceptance tests, exit criteria.
8. `08-frontend-design.md` — Securo palette, OpenStock UX, Screw Street information architecture.
9. `09-decisions-and-open-questions.md` — ADR log, resolved decisions, remaining inputs.
10. `10-implementation-status.md` — what is built, verified counts, known gaps.
11. `11-healthcare-fair-value-research.md` — healthcare valuation research (rNPV/promise regime).
12. `12-information-technology.md` … `21-communication-services.md` — per-sector research:
    breakthrough identification logic, BOM graph sketches, and fair-value recipes by company
    type, each grounded in practitioner/academic evidence with alternatives considered.
13. `22-data-governance.md` — binding collection/storage/processing standards and retention.

## Non-negotiable principles

1. **Provenance before polish.** Every fact carries `source`, `endpoint`, `as_of`, `retrieved_at`,
   `hash`, `transform_version`. A number with no evidence is not allowed in the UI.
2. **Point-in-time or it didn't happen.** Fundamentals use filing dates, not period ends. FDA,
   trial and patent events use announcement dates. Backtests use the universe as it existed.
3. **No black boxes.** Every score decomposes into named rules with values and sources. Models
   may rank, but the UI must explain.
4. **Per-sector logic, one hypothesis.** The hypothesis (demand > supply + irreplaceable node +
   valuation gap) is constant. The proxies, weights and valuation methods are **not** copied
   between verticals; they live in a versioned registry.
5. **Batch-first, static-serving.** Expensive work runs on a schedule and writes versioned
   artifacts. The API is a thin read layer. No live-quote dependency.
6. **Cheap by default.** Target < $20/month until there is real traffic.
7. **Public sources, public methods.** If a data source disappears, the system degrades visibly,
   not silently.

## What is still missing (blocking or near-blocking)

- HMM feature set and crash threshold sign-off (Phase 1).
- Chokepoint weights sign-off (proposed defaults in `03-knowledge-graph.md`).
- Deep-chain material scope and therapeutic-area confirmation (Phase 3).
- Clinical-stage portfolio policy and weight learning (Phase 6).
- Brand/domain decision and open-source boundary (before launch).
- Whether to keep the existing `frontend/` sketch or delete it (current plan: rebuild at the end).

Resolved on 2026-12-05: healthcare mapping, universe strategy (graph now / invest later), LLM
provider order, local Postgres, and deferred hosting. See `09-decisions-and-open-questions.md`.

See `10-implementation-status.md` for what already runs.
