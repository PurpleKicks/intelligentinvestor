# 10 — Implementation Status

Last verified: **2026-12-07** (Phase 0, Phase 1, Phase 3 graph and deterministic extraction working locally)

## What runs today

| Area | Status |
|---|---|
| Python package + CLI | `src/ii`, `uv run ii ...` |
| Local Postgres | Docker `postgres:16-alpine` on `localhost:5433` |
| Migrations | `sql/001`–`sql/005`, checksum-enforced |
| Raw zone | `data/raw/{source}/{dataset}/as_of=.../{sha256}.{ext}` + `.meta.json` |
| Provenance | `run`, `raw_object`, `data_incident`, `graph_source_document` tables |
| Universe | 900-row seed parsed; 98 in-vertical; 897/900 tickers map to CIK |
| SEC | ticker map, submissions, XBRL companyfacts, filings, securities |
| FRED | 10 regime series, keyless CSV fallback |
| Prices | SPY/QQQ/XLV/XBI/IBB daily via yfinance |
| Regime (Phase 1) | 3-state causal HMM + crash overlay for market/healthcare/biotech |
| Graph (Phase 3) | 4 hand-authored healthcare chains; relation-aware traversal; chokepoint scores |
| Extraction (Phase 3) | recursive USGS + openFDA + SEC extractors; review queue; optional LLM interface |
| Tests | 59 passing, including DB-backed point-in-time and extraction parser tests |
| Lint | ruff clean |

## Verified numbers

| Table | Rows |
|---|---|
| `company` | 98 |
| `security` | 99 |
| `filing` | 19,832 |
| `fact` | 532,087 (531,997 reported-period, 90 future-dated schedules) |
| `macro_series` | 62,215 |
| `raw_object` | 51 |
| `run` (ok) | 8 (including the `make pilot` verification rerun) |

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

Archetypes: 29 commercial pharma, 20 devices, 17 tools, 5 distributors, 5 diagnostics, 4 upstream
suppliers, 3 CROs, 1 healthcare services, 14 `pending` (biotech names awaiting revenue/phase facts
in Phase 2).

## Commands

```bash
make setup                 # uv sync
cp .env.example .env       # then set SEC_USER_AGENT to a real contact
make db-up                 # docker compose
make migrate
make universe              # parse + map the seed CSV
make universe-report
make ingest-healthcare     # top 20 by market cap
make ingest-fred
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

## Known gaps (carried into Phase 1/2)

1. **No prices yet.** yfinance/EOD ingestion is Phase 2.
2. **Filings are recent-only.** SEC `filings.recent` (~1,000 per company); the older `filings.files`
   archives are not ingested. Enough for scoring, not enough for a 2010 backtest.
3. **Archetypes are provisional.** 14 biotech names are `pending` until revenue/phase facts are
   derived.
4. **No XBRL tag allowlist.** All tags are stored; the valuation layer needs a curated mapping
   (revenue, gross profit, R&D, capex, cash, debt, shares, inventory).
5. **No LLM interface yet.** Provider order is decided; extraction arrives with the graph (Phase 3).
6. **No API or UI.** The design is in `01` and `08`; the legacy `frontend/` sketch is untouched.
7. **SEC User-Agent is a placeholder.** Set `SEC_USER_AGENT` with a real contact before any
   non-local run.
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
- SEC: latest 10-K/20-F/40-F, business/risk sections, strict verbatim quotes; 3 hypothesis edges
  for LIN (`hydrogen`, `carbon dioxide`, `calcium carbide`).
- Review queue: `ii graph review|accept|reject`; hypothesis edges are excluded from scores.
- Optional LLM interface (`llm` extractor): provider chain, JSON schema, verbatim-quote
  validation, hypothesis-only output; skipped when no provider is configured.
- Deterministic re-parses replace their own open edges, so parser fixes remove stale output
  (verified by refreshing titanium/platinum and re-running the MRI chain).
- Titanium regression fixed: production uses the sponge-metal columns; capacity/pigment columns
  are ignored. World production is 366,300 t; China is 70.98% (was 64.0% with capacity values).

Current extraction state: 27 materials, 20 components, 16 geographies, 15 companies, 7 products;
90 published open edges (46 seed, 38 USGS, 6 openFDA) and 3 hypothesis SEC edges.
`ii extract report` shows coverage, skipped/failed reasons and unexpanded high-value nodes.

## Next

1. Confirm chokepoint weights and deep-chain launch scope (docs/09, section 4).
2. Decide the SEC review policy (always-review vs auto-publish) before scaling.
3. Decide whether discovered `component:` nodes that are raw materials should be reclassified as
   `material:`.
4. Expand extraction from the MRI/NSCLC anchors to GLP-1 and biologics, then Phase 2
   fundamentals/valuation.
