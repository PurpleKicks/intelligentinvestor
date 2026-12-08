# 10 — Implementation Status

Last verified: **2026-12-08** (Phase 0, Phase 1, Phase 2 and the Phase 3 first cut run locally)

## What runs today

| Area | Status |
|---|---|
| Python package + CLI | `src/ii`, `uv run ii ...` |
| Local Postgres | Docker `postgres:16-alpine` on `localhost:5433` |
| Migrations | `sql/001`–`sql/006`, checksum-enforced |
| Raw zone | `data/raw/{source}/{dataset}/as_of=.../{sha256}.{ext}` + `.meta.json` |
| Provenance | `run`, `raw_object`, `data_incident`, `graph_source_document` tables |
| Universe | 900-row seed parsed; 98 in-vertical; 897/900 tickers map to CIK |
| SEC | ticker map, submissions, XBRL companyfacts, filings, securities; 10-K/10-Q/20-F/40-F |
| FRED | 10 regime series, keyless CSV fallback |
| Prices | 98 company tickers + 5 ETFs via yfinance; dividends/splits stored separately |
| Fundamentals (Phase 2) | 228,147 point-in-time rows for 98 names across 18 curated metrics |
| Peers + valuation (Phase 2) | 98 peer sets; preview multiples for 94 names |
| Regime (Phase 1) | 3-state causal HMM + crash overlay for market/healthcare/biotech |
| Graph (Phase 3) | 4 hand-authored healthcare chains; relation-aware traversal; chokepoint scores |
| Extraction (Phase 3) | recursive USGS + openFDA + SEC extractors; 10-Q MD&A/risk parsing; review queue |
| API + UI | FastAPI read endpoints + Next.js `/results` dashboard |
| Tests | 66 passing, including DB-backed point-in-time and extraction parser tests |
| Lint | ruff clean; frontend TypeScript build clean |

## Verified numbers

| Table | Rows |
|---|---|
| `company` | 98 |
| `security` | 99 |
| `filing` | 22,000+ |
| `fact` | 532,087 (531,997 reported-period, 90 future-dated schedules) |
| `company_fundamental` | 228,147 |
| `company_valuation` | 98 (94 with a fair-value range) |
| `prices_daily` | 445,588 across 103 symbols |
| `peer_set` / `peer_member` | 98 / 1,446 |
| `macro_series` | 62,215 |
| `graph_nodes` / live `graph_edges` | 99 / 93 |
| `run` (ok) | 12+ |

Pilot scope: the top 20 in-vertical names by seed market cap — LLY, JNJ, ABBV, MRK, TMO, AMGN,
LIN, GILD, ABT, PFE, DHR, ISRG, VRTX, MDT, BMY, SYK, MCK, REGN, MRNA, APD.

Universe classification (`config/universe.yaml`):

| Role | Count |
|---|---|
| core (Health technology + LH/DGX/SOLV/BTSG) | 86 |
| distributor (MCK, COR, CAH, HSIC, MDLN) | 5 |
| cro (CRL, ICLR, MEDP) | 3 |
| supplier (LIN, APD, ALB, BWXT) | 4 |
| excluded payers/providers | 13 |
| non-healthcare | 789 |

Archetypes: 34 commercial pharma, 20 devices, 17 tools, 8 late-clinical biotech, 6 diagnostics,
5 distributors, 4 upstream suppliers, 3 CROs and 1 healthcare services. All 98 names are
classified; 96 have three years of annual facts.

## Commands

```bash
make setup                 # uv sync
cp .env.example .env       # then set SEC_USER_AGENT to a real contact
make db-up                 # docker compose
make migrate
make universe              # parse + map the seed CSV
make universe-report
make ingest-healthcare     # full 98-name healthcare universe (LIMIT=98)
make ingest-fred
uv run ii ingest prices --companies
uv run ii fundamentals build
uv run ii fundamentals report
uv run uvicorn ii.api:app --port 8000
cd frontend && npm run dev  # /results
make test
make doctor
```

Single company: `uv run ii ingest sec LLY`. Arbitrary list: `uv run ii ingest sec LLY MRK TMO`.

## Guarantees exercised

- **Idempotency:** re-running `ii ingest sec LLY` and the full `make pilot` left the fact count at
  532,087 and the raw-object count at 51.
- **Point-in-time:** facts are keyed and filtered by `filed_at`; a test proves a fact filed after
  T is invisible at T.
- **Raw immutability:** the same bytes hash to the same path and are written once; metadata is
  created once.
- **Loud failure:** HTTP errors mark the `run` row `failed`, record a `data_incident`, and do not
  silently substitute stale data.
- **Schedule facts:** 90 XBRL facts whose stated period is after the filing date are flagged
  `is_future_dated` rather than deleted or mixed into reported fundamentals.

## Known gaps (carried into Phase 3/4)

1. **10-Q text is fresh, annual coverage is deep.** Both are extracted, but a company page does
   not yet merge quarterly and annual claims into one evidence timeline.
2. **Filings are recent-only.** SEC `filings.recent` (~1,000 per company); the older `filings.files`
   archives are not ingested. Enough for scoring, not enough for a 2010 backtest.
3. **Archetypes are config-driven.** They are no longer `pending`, but classification still relies
   on `config/universe.yaml` hints rather than derived pipeline-stage facts.
4. **Valuation is a preview.** EV/Sales, P/E and FCF-yield medians only. Reverse DCF, rNPV and
   scenario tables are Phase 4.
5. **Peer sets use archetype + size.** Growth and margin similarity are not yet part of the peer
   distance, so the fallback label matters.
6. **SEC User-Agent is a placeholder.** Set `SEC_USER_AGENT` with a real contact before any
   non-local run.
7. **Extraction noise.** SEC dependency phrasing is broad; every SEC edge stays `hypothesis` until
   reviewed. Material promotion fires only on an exact USGS commodity match.
8. **Only top-900 names are investable.** Small-cap chokepoint suppliers must be added as graph
   nodes in Phase 3.

## Phase 1 — regime (verified)

```bash
make prices      # SPY QQQ XLV XBI IBB through 2026-12-04
make regime      # fit + publish regime_snapshot for market/healthcare/biotech
uv run ii regime report
```

- 3-state Gaussian HMM per entity (forward filter only, causal), 4-week output smoothing.
- `crash_prob` comes from a separate monotonic gradient-boosted overlay, not the HMM state.
- Walk-forward OOS AUC: market 0.75 (Brier 0.040), healthcare 0.82 (14 positives),
  biotech ~0.61 at 25%.
- Latest run: market `crashing` (p_crash 0.997, crash_prob 0.332), healthcare `growing`
  (0.157), biotech `flat` (0.056).
- Sector-specific crash thresholds: market 15% drawdown / 20% peak-to-trough, healthcare
  12% / 17%, biotech 25% / 30%.

Known limitation: gradient boosting cannot extrapolate, so market `crash_prob` under-reacted
during COVID (VIX 82). Monotonic constraints and smoothing mitigate but do not remove this.

## Phase 2 — healthcare fundamentals (first cut, 2026-12-08)

```bash
uv run ii ingest healthcare --limit 98
uv run ii ingest prices --companies --limit 200
uv run ii fundamentals build
uv run ii fundamentals report
uv run ii fundamentals verify --tickers LLY MRK JNJ
```

- Curated tag map lives in `config/fundamentals.yaml`; the raw `fact` table is never rewritten.
- One `company_fundamental` row per fact and metric, with `period_type` in
  `instant | quarter | ytd | annual`, so 10-Q quarters and year-to-date figures do not get mixed.
- Point-in-time snapshots filter on `filed_at`; restatements are preserved as extra versions.
- Headline metrics: revenue, gross/operating margin, net income, R&D intensity, operating cash
  flow, capex, FCF, EPS, cash, inventory, equity, assets, current/non-current debt and shares.
- Prices include raw `close`, adjusted `adj_close`, and separate `price_action` rows for dividends
  and splits.
- Peer sets: same archetype + market-cap bucket (67), archetype fallback (18), vertical fallback
  (13); the method is stored on every set.
- Valuation preview: peer-median EV/Sales, P/E and FCF yield; 94/98 names get a range. Every method
  records its peer count and is skipped when inputs are missing or negative.
- Coverage: 98/98 have CIK, prices, archetype and peers; 96/98 have three years of annual facts.
- `uv run pytest -q` passes 66 tests; `uv run ruff check src tests` is clean.

## Phase 3 — supply-chain graph (first cut)

```bash
make migrate
make graph       # seed all templates, compute chains, print report
```

- Schema `sql/004_graph.sql`: `graph_nodes`, `graph_edges`, `graph_evidence`, `graph_chain`,
  `graph_chain_edge`, `graph_chokepoint`, `graph_chain_summary`.
- Four hand-authored chains under `config/graph/`: GLP-1/obesity, NSCLC/radiopharma,
  MRI/imaging, biologics manufacturing.
- Edges are authored subject→object. Traversal is relation-aware: `uses_input`,
  `requires_equipment`, `treats`, `approved_for`, `depends_on` walk src→dst; `manufactures`,
  `supplies`, `provides_service`, `distributes`, `operates_facility`, `develops`, `patents`
  walk dst→src. Non-supply relations are excluded.
- Chokepoints: 6 weighted sub-scores × minimum edge confidence; missing properties score 0,
  never 1.
- Current chain sizes: GLP-1 14 nodes / depth 5, NSCLC 20 / 5, MRI 23 / 5,
  biologics 9 / 4. No node yet crosses the 70 single-point threshold.

## Phase 3 — deterministic extraction (verified)

```bash
uv run ii extract run anchor_demand:imaging_mri --extractors usgs --max-depth 6 --max-nodes 80 --force
uv run ii extract report
uv run ii graph compute --yes --depth 8
uv run ii graph report anchor_demand:imaging_mri anchor_demand:oncology_nsclc
uv run ii graph review --limit 30
```

- Schema `sql/005_extraction.sql`: `graph_source_document`, `graph_expansion`,
  `graph_mineral_fact`, `graph_edges.extractor`.
- Recursive engine with resumable worklist, depth/node caps and a confidence gate for enqueueing.
- USGS: production, reserves, country shares, HHI, substitutes; 27 mineral facts and 38 published
  supply/substitute edges.
- openFDA: active ingredients and manufacturers (products and components); 6 published edges.
- SEC: latest annual report (10-K/20-F/40-F) plus the latest 10-Q; 10-Q MD&A and Part II risk
  factors are selected and cited with 10-Q locators. Strict verbatim quotes; SEC output is
  hypothesis-only under the confirmed review policy.
- 10-Q text extraction reuses the stored XBRL facts rather than re-ingesting filings; quarterly
  facts already existed in `fact`.
- Raw-material promotion: a discovered `component:` node moves to `material:` only when a USGS
  commodity page matches its name. `promote_node` repoints edges, mineral facts and expansion
  state transactionally, preserving evidence.
- Review queue: `ii graph review|accept|reject`; hypothesis edges are excluded from scores.
- Optional LLM interface (`llm` extractor): provider chain, JSON schema, verbatim-quote
  validation, hypothesis-only output; skipped when no provider is configured. Local test model is
  `gemma4:e2b` (`OLLAMA_MODEL`).
- Deterministic re-parses replace their own open edges, so parser fixes remove stale output
  (verified by refreshing titanium/platinum and re-running the MRI chain).
- Titanium regression fixed: production uses the sponge-metal columns; capacity/pigment columns
  are ignored. World production is 366,300 t; China is 70.98% (was 64.0% with capacity values).

Current extraction state: 27 materials, 59 components, 16 geographies, 15 companies, 7 products;
93 published open edges (46 seed, 38 USGS, 6 openFDA) and 42 hypothesis SEC edges.
`ii extract report` shows coverage, skipped/failed reasons and unexpanded high-value nodes.

## Phase 2/3 results UI (first cut)

```bash
uv run uvicorn ii.api:app --port 8000
cd frontend && npm run dev   # http://localhost:5678/results
```

- FastAPI read-only endpoints: `/api/meta`, `/api/regime`, `/api/chains`, `/api/chains/{anchor}`,
  `/api/nodes/{node_id}`, `/api/companies`, `/api/companies/{ticker}`, `/api/review`,
  `/api/search`.
- The API only reads published tables; no model or LLM runs at request time.
- Next.js `/results` dashboard shows dataset coverage, regime probabilities, largest peer-multiple
  gaps, chain chokepoints and the SEC review queue.
- The existing home sketch is preserved; it links to `/results`.

## Next

1. Confirm chokepoint weights and deep-chain launch scope (docs/09, section 4).
2. Expand extraction from the MRI/NSCLC anchors to GLP-1 and biologics, then rebuild chain scores.
3. Merge annual and quarterly claims into one evidence timeline on the company page.
4. Add company detail, chain explorer and review actions to the UI.
5. Replace the peer-multiple preview with the Phase 4 stage-aware valuation methods.
