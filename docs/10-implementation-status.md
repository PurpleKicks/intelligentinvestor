# 10 — Implementation Status

Last verified: **2026-12-10** (Phases 0–5, the Phase 6 portfolio/backtest first cut, a
full-logic audit pass, and the Next.js security upgrade to 16.5.1)

## What runs today

| Area | Status |
|---|---|
| Python package + CLI | `src/ii`, `uv run ii ...` |
| Local Postgres | Docker `postgres:16-alpine` on `localhost:5433` |
| Migrations | `sql/001`–`sql/008`, checksum-enforced |
| Raw zone | `data/raw/{source}/{dataset}/as_of=.../{sha256}.{ext}` + `.meta.json` |
| Provenance | `run`, `raw_object`, `data_incident`, `graph_source_document` tables |
| Universe | 900-row seed parsed; 98 in-vertical; 897/900 tickers map to CIK |
| SEC | ticker map, submissions, XBRL companyfacts, filings, securities; 10-K/10-Q/20-F/40-F |
| FRED | 10 regime series, keyless CSV fallback |
| Prices | 98 company tickers + 5 ETFs via yfinance; dividends/splits stored separately |
| Fundamentals (Phase 2) | 227,851 point-in-time rows for 98 names across 18 curated metrics |
| Peers + valuation (Phase 2) | 98 peer sets; preview multiples for 87 names; 8 clinical-stage names correctly skipped |
| Regime (Phase 1) | 3-state causal HMM + crash overlay for market/healthcare/biotech |
| Graph (Phase 3) | 4 hand-authored healthcare chains; relation-aware traversal; chokepoint scores |
| Extraction (Phase 3) | recursive USGS + openFDA + SEC extractors; 10-Q MD&A/risk parsing; review queue |
| Sector IA (Phase 4A) | 11-sector taxonomy in `config/sectors.yaml`; `/sectors` index; `/sectors/{key}` dashboard |
| Graph integrity (Phase 4B) | duplicate-edge cleanup + partial unique index; `inputs` JSONB; dependency/supplier dual view; persisted company gate |
| Valuation (Phase 4C) | peer multiples + fade DCF + EPV + residual income + reverse DCF; trend/risk flags; composite |
| API + UI | FastAPI reads + review actions; Next.js `/sectors`, `/sectors/[sector]`, `/company/[ticker]`, `/graph` |
| Oversubscription (Phase 5) | registry YAML + rule engine; coverage-adjusted 0–100 composite; CLI + API + sector/company UI |
| Portfolio (Phase 6) | registry composite/EV/caps/cash-switch; persisted snapshots; PIT backtest with bias checks; `/portfolio` page |
| Tests | 116 passing, including DB-backed point-in-time, extraction parser, sector gate, valuation, scorecard and portfolio tests |
| Frontend security | Next.js 16.4.3 → 16.5.1 (`b30f2f3`); production build exits 0 |
| Lint | ruff clean; frontend TypeScript build clean |

## Verified numbers

| Table | Rows |
|---|---|
| `company` | 98 |
| `security` | 105 |
| `filing` | 87,857 |
| `fact` | 1,984,484 |
| `company_fundamental` | 227,851 |
| `company_valuation` | 98 (86 with a fair-value range) |
| `prices_daily` | 445,588 across 103 symbols |
| `peer_set` / `peer_member` | 98 / 1,219 |
| `macro_series` | 72,891 |
| `sector` | 11 |
| `graph_nodes` / live `graph_edges` | 230 / 94 (88 published + 6 hypothesis) |
| `graph_company_exposure` | 98 (5 qualified) |
| `company_product_position` | 12 |
| `graph_source_document` | 12 |
| `run` (ok) | 46 |

Sector mapping: all 98 in-vertical companies carry a `sector_key`; 94 are Health Care, 3
Materials (ALB, APD, LIN) and 1 Industrials (BWXT). Five companies pass the graph gate
(APD, LIN, MRK, GEHC, ICLR).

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
uv run ii sectors build
uv run ii fundamentals build
uv run ii fundamentals report
uv run ii graph compute --yes
uv run ii graph exposure
uv run ii regime run
uv run uvicorn ii.api:app --port 8000
cd frontend && npm run dev  # /sectors, /sectors/health_care, /company/LLY, /graph
make test
make doctor
```

Single company: `uv run ii ingest sec LLY`. Arbitrary list: `uv run ii ingest sec LLY MRK TMO`.

## Guarantees exercised

- **Idempotency:** re-running `ii ingest sec LLY` and the full `make pilot` left the fact count and
  the raw-object count unchanged (as of this build: 1,984,484 facts, 373 raw objects).
- **Point-in-time:** facts are keyed and filtered by `filed_at`; a test proves a fact filed after
  T is invisible at T.
- **Raw immutability:** the same bytes hash to the same path and are written once; metadata is
  created once.
- **Loud failure:** HTTP errors mark the `run` row `failed`, record a `data_incident`, and do not
  silently substitute stale data.
- **Schedule facts:** 274 XBRL facts whose stated period is after the filing date are flagged
  `is_future_dated` rather than deleted or mixed into reported fundamentals.

## Known gaps (carried into Phase 3/4)

1. **Chain templates contain seed-only companies.** Novo Nordisk (NVO) and Catalent (CTLT) are
   hand-authored nodes inside the GLP-1 chain but are not in the 98-name US-listed company table,
   so the SEC extractor cannot expand them. Their seed evidence is visible; their filings are not
   ingested.
2. **Filings are recent-only.** SEC `filings.recent` (~1,000 per company); the older `filings.files`
   archives are not ingested. Enough for scoring, not enough for a 2010 backtest.
3. **Archetypes are config-driven.** They are no longer `pending`, but classification still relies
   on `config/universe.yaml` hints rather than derived pipeline-stage facts.
4. **Valuation is still ballpark.** Peer multiples, fade DCF, EPV, residual income and a reverse
   DCF are implemented, but rNPV, scenario/expected-return tables and consensus forward estimates
   are not. Clinical-stage names are gated to cash/burn/runway instead of a fake revenue multiple.
   Ten of the eleven sectors still show structure only; health care is the reference vertical.
5. **Peer sets use archetype + size.** Growth and margin similarity are not yet part of the peer
   distance, so the fallback label matters. A single-name archetype now uses a documented
   business-model fallback (`healthcare_services → distributor`) instead of a vertical-wide set.
6. **SEC User-Agent is a placeholder.** Set `SEC_USER_AGENT` with a real contact before any
   non-local run.
7. **SEC extraction still needs review.** The deterministic parser now rejects business
   capabilities, verbs and generic risk phrases, but every SEC edge remains `hypothesis` until a
   reviewer accepts it. LIN’s three older edges predate the stricter filter.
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
- Peer sets: same archetype + market-cap bucket (67), archetype fallback (30), documented
  business-model fallback (1); the method is stored on every set. A single-name archetype never
  mixes in a vertical-wide set with a different business model.
- Valuation preview: peer-median EV/Sales, P/E and FCF yield; 87/98 names get a range. Every method
  records its peer count and is skipped when inputs are missing, negative, or the implied value is
  more than 10x above / below the market price. 8 clinical-stage names are gated out and 3
  commercial names (ASND, BNTX, SMMT) have no comparable inputs.
- Coverage: 98/98 have CIK, prices, archetype and peers; 96/98 have three years of annual facts.
- `uv run pytest -q` passes 77 tests; `uv run ruff check src tests` is clean.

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
  never 1. Discovery depth is persisted on `graph_chokepoint` so the explorer can order the chain.
- Current chain sizes: GLP-1 12 nodes / depth 5, NSCLC 19 / 5, MRI 23 / 5,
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
- openFDA: active ingredients and manufacturers. Manufacturer labels are selected only when they
  match the chain template’s declared manufacturer; a repackager label (for example A-S Medication
  Solutions for Mounjaro) is not promoted into a `manufactures` edge. Component nodes are skipped
  because a finished-dose label does not identify the API maker. 3 published edges.
- SEC: latest annual report (10-K/20-F/40-F) plus the latest 10-Q; 10-Q MD&A and Part II risk
  factors are selected and cited with 10-Q locators. Strict verbatim quotes; SEC output is
  hypothesis-only under the confirmed review policy. Business capabilities, verbs and generic risk
  phrases are filtered out before a candidate node is created.
- 10-Q text extraction reuses the stored XBRL facts rather than re-ingesting filings; quarterly
  facts already existed in `fact`.
- Raw-material promotion: a discovered `component:` node moves to `material:` only when a USGS
  commodity page matches its name. `promote_node` repoints edges, mineral facts and expansion
  state transactionally, preserving evidence.
- Review queue: `ii graph review|accept|reject`; the UI calls `POST /api/review/{edge_id}/accept`
  or `/reject`. Hypothesis edges are excluded from scores.
- Optional LLM interface (`llm` extractor): provider chain, JSON schema, verbatim-quote
  validation, hypothesis-only output; skipped when no provider is configured. Local test model is
  `gemma4:e2b` (`OLLAMA_MODEL`).
- Deterministic re-parses replace their own open edges, so parser fixes remove stale output
  (verified by refreshing titanium/platinum, LLY and the GLP-1 products).
- Titanium regression fixed: production uses the sponge-metal columns; capacity/pigment columns
  are ignored. World production is 366,300 t; China is 70.98% (was 64.0% with capacity values).
- GLP-1 seed corrected: LLY manufactures tirzepatide (Mounjaro/Zepbound), not semaglutide, and
  tirzepatide now connects to fill-finish capacity.

Current extraction state: 27 materials, 60 components, 16 geographies, 16 companies, 7 products,
4 anchors, 4 equipment, 3 services and 3 indications; 88 published open edges (47 seed, 38 USGS,
3 openFDA) and 6 hypothesis SEC edges (LLY reagents/starting materials/ingredients and LIN’s three
older inputs).
`ii extract report` shows coverage, skipped/failed reasons and unexpanded high-value nodes.

## Phase 2/3 results UI (first cut)

```bash
uv run uvicorn ii.api:app --port 8000
cd frontend && npm run dev   # http://localhost:5678/results
```

- FastAPI read endpoints: `/api/meta`, `/api/regime`, `/api/chains`, `/api/chains/{anchor}`,
  `/api/nodes/{node_id}`, `/api/companies`, `/api/companies/{ticker}`, `/api/review`,
  `/api/search`. Two review actions: `POST /api/review/{edge_id}/accept` and `/reject`; they only
  change an edge’s review status, never its evidence.
- GET endpoints only read published tables; no model or LLM runs at request time.
- Next.js `/results` dashboard shows dataset coverage, regime probabilities, largest peer-multiple
  gaps, chain chokepoints and the SEC review queue with accept/reject buttons.
- `/company/[ticker]` shows the full valuation arithmetic (accepted and rejected methods), peer
  observations, risk stack, graph exposure, and an annual/quarterly/YTD evidence timeline followed
  by the auditable fact table.
- `/graph` is a chain explorer with depth filtering, node detail and evidence quotes; the legacy
  home sketch is preserved.
- Accepting a hypothesis edge publishes it immediately. Run `uv run ii graph compute --yes` to
  rescore the affected chains.


## Phase 3b — breakthrough-first deep product graph (2026-12-10)

```bash
uv run ii graph seed all
uv run ii graph compute --yes --depth 9
uv run ii graph deep --limit 20 --min-depth 3
curl localhost:8000/api/graph/deep?limit=12
```

- Diagnosis: the starter graph (4 siloed templates, ~10 nodes each, depth ~3) could not support
  conclusions, and Phase 6 portfolio/backtest outputs on it are plumbing tests, not signal
  (docs/06 §8 already labels them as such; treat the 100%-cash snapshot the same way).
- Rebuild: one unified healthcare product graph. Subdomains are anchor views, not silos;
  shared deep nodes (elastomer closures, single-use bags/film, borosilicate glass, protein A
  resin → agarose → red algae, PVDF membranes, cell-culture media) exist once and accumulate
  dependency across anchors. `material:resins` and `material:specialty_polymers` edges were
  closed as superseded by canonical nodes.
- Breakthroughs: 9 `platform` nodes with `unblocks` edges (mRNA-LNP, ADC conjugation, CAR-T,
  AAV, siRNA/GalNAc, radioligand theranostics, GLP-1 class, PD-1, single-use bioprocessing),
  each decomposed 4-6 levels into inputs. Templates: 5 new breakthrough files + deepened
  GLP-1 (SPPS, fatty-acid linker, pen device), biologics (single-use depth), imaging
  (NbTi wire, cryo compressor, PET/LYSO/cyclotron branch sharing lutetium with radiopharma),
  oncology (PD-1 platform).
- Analytics: `ii graph deep` cross-anchor totals (top: elastomer closures Σdep 5.61 over 6
  anchors; single-use bags 8 anchors; multilayer film choke 35.1 at depth 7). Sector dashboard
  shows the table; explorer colours platforms amber. 7 companies now pass the gate.
- Migration `sql/011_breakthrough_platform.sql`; traversal treats `unblocks` as a backward hop
  (tested). USGS extraction pass added geography evidence for ytterbium/silicon/glass inputs.
- Next data work: deepen winners (ionizable lipids/IP, agarose supply, PVDF membrane makers,
  elastomer/butyl rubber, borosilicate tube supply), second-level platforms (CRISPR editing,
  continuous manufacturing, AI discovery compute), then attach companies to mature nodes.


## Phase 3c — two-view restructure: BOM + market (2026-12-10)

```bash
uv run ii graph seed all
uv run ii graph suppliers     # View B market data
uv run ii graph compute --yes --depth 9   # platform roots auto-discovered
uv run ii graph deep
```

- Restructure per the two-view model (docs/03 §6.6): anchor-demand/indication nodes and all
  `treats` edges removed from templates and closed in DB; retired nodes deactivated
  (anchors, indications, platinum chemo/material, material:resins, specialty_polymers);
  stale derived rows for old anchors deleted. Templates are now 11 platform-rooted BOM files
  (cell/gene and PET split into their own roots; PD-1 pembrolizumab BOM deepened).
- Traversal: platform roots walk `unblocks` forward into products, then down the BOM
  (16-34 nodes per breakthrough, depth 4-7). `ii graph compute` discovers roots by
  `properties.root`, no hardcoded anchor list.
- View B data: `config/graph/suppliers.yaml` (20 supplies edges: West, Datwyler, SCHOTT,
  Corning, Sartorius, Cytiva, Thermo Fisher, Merck Millipore, Pall, Arbutus) loaded via
  `ii graph suppliers`; landscape left-joins graph-only companies and labels shares
  honestly (`not_disclosed` when neither disclosed nor a revenue proxy exists).
  Exposure re-run: 10 companies qualified, incl. WST/TMO through supplier edges.
- Explorer tabs renamed "Bill of materials" / "With suppliers"; unlisted suppliers render
  without a Yahoo link. 120+ tests pass (platform-root traversal + graph-only supplier tests).

## Phase 4 — sector IA, graph gate, risk-adjusted valuation (first cut, 2026-12-10)

```bash
uv run ii sectors build       # 11 sectors, 98 companies mapped
uv run ii graph compute --yes # rescore chains; persist chokepoint inputs
uv run ii graph exposure      # company gate + product positions
uv run ii fundamentals build  # 98 valued, 86 with a fair value
uv run ii regime run          # persist transition matrices + drivers
```

### 4A — sector information architecture

- `config/sectors.yaml` is the canonical eleven-sector taxonomy plus an explicit mapping from the
  TradingView labels and a small set of business-model overrides (APD/LIN/ALB → Materials,
  BWXT → Industrials).
- `sql/009_phase4_information_architecture.sql` adds the `sector` table and `company.sector_key`.
  `ii sectors build` is idempotent and reports any unmapped company.
- `/sectors` is the default product surface; `/sectors/health_care` is one sector page and
  `/results` is a redirect to the index. Health care is never the implicit default.
- The market → sector → idiosyncratic-stock hierarchy is rendered as exactly three levels. Biotech
  is a context sub-regime of health care, not a fourth level.
- Regime snapshots now persist the fitted HMM transition matrix, empirical walk-forward
  transitions, expected state durations, state definitions and driver raw values. The UI shows a
  real transition table (rows = current week, columns = next week) and states the horizon.

### 4B — graph integrity and the ranking gate

- Duplicate open `(src, dst, relation)` edges are closed and
  `graph_edges_open_unique` enforces one open edge per triple.
- `graph_chokepoint.inputs` stores the measured inputs (geography/company counts, top shares,
  HHI) so every sub-score is auditable. `share_pct` is 0–100; `criticality` and sub-scores are
  0–1. The 9,327% display bug is gone.
- Two views: a primary dependency graph (no companies or geographies) and a secondary supplier
  landscape for a selected node (`/api/nodes/{node_id}/suppliers`).
- `company_product_position` stores producers and disclosed market share; `graph_company_exposure`
  stores the gate result. Gate: published edge to a dependency node with
  `chokepoint_score >= 20` **or** `dependency_max >= 0.5`.
- `/api/opportunities` returns the graph-qualified ranking, a "qualified but not valued" list and
  the unmapped list with reasons. The ranked table is sorted by gap *after* the gate.

### 4C — risk-adjusted valuation

- `src/ii/valuation.py` implements EV/Sales, P/E, FCF yield, a fade DCF, earnings power value,
  residual income and a reverse DCF. Methods are skipped, never guessed, and rejected methods keep
  their reason and arithmetic.
- Peer sets use explicit `peer_group` overrides where the archetype label is misleading
  (ALB/APD/LIN/BWXT). ALB now compares with specialty chemicals, not industrial gases.
- The trend/risk overlay reports revenue growth vs peers, margin trend, FCF trend, PEG, implied
  growth vs history, leverage, cash runway and a value-trap conflict. Each is a named observation
  with a threshold, not a probability.
- The composite (valuation, graph, quality, trend, risk penalty) is a ranking device shown for
  context; it is not used to sort the "largest gaps" table.

### 4D — deferred

Monitoring, watchlists, alerts, triggers and review cadence are deferred to Phase 7 (not Phase 4 scope).


## Phase 4D — healthcare-specific fair value (2026-12-10)

```bash
uv run ii ingest trials RVMD CYTK   # ClinicalTrials.gov pipeline (keyless v2)
uv run ii fundamentals build        # + rNPV SOTP for late-clinical, LOE cliffs in DCF
uv run ii portfolio build
curl localhost:8000/api/pipeline?ticker=RVMD
```

- User decisions (docs/11 §6): (1) rNPV-first build order, (2) BIO oncology PoS unadjusted,
  (3) manual peak-sales registry v1, (4) **no backtest** — removed from UI/API/CLI surface,
  (5) single cost-of-equity per archetype, sensitivity via implied-PoS gap.
- Data: 139 pipeline programs ingested for 8 late-clinical tickers (migration 012) with raw
  payloads in raw zone; SG&A metric added to fundamentals curation.
- Engine: `src/ii/rnpv.py` (stage-gated weighting counted once, launch ramps, LOE erosion,
  SG&A corporate drag, success/failure readout values, uncapped implied multiple).
  Valuation v3: clinical archetypes valued by `rnpv_sotp` (fair range = failure/SOTP/success);
  commercial DCF/reverse-DCF apply registered LOE cliffs (Keytruda -41% level in 2028 for MRK).
- Verified live: 95/98 valued. RVMD SOTP $9.61 vs price $184.30 (success $13.9, base PTRS 44%,
  implied 24.9x success value at conservative registry peaks); CYTK $6.0 vs $60.1; PCVX matched
  to a Phase 2 dose study (Phase 3 studies carry generic names in CT.gov — known v1 limit).
- UI: company page pipeline & rNPV panel (program table, readout values, implied multiple,
  CT.gov links; section renumbered); portfolio page catalyst calendar replaces backtest sections.
- Tests: `tests/test_rnpv.py` (base rates, weighting regression, NCT/stage matching, LOE cliff,
  parser, live RVMD metrics). Full suite + ruff + Next build clean (see git log).

Still open: automated epidemiology for peak sales, segment-revenue LOE DCF beyond registry
top-9, PoS adjustment policy with cited per-program evidence, device consumables models.


## Phase 4E — promise regime for development-stage names (2026-12-10)

```bash
uv run ii fundamentals build   # rnpv + promise metrics refreshed
curl localhost:8000/api/companies/RVMD | jq '.valuation.metrics.promise'
```

- Critique accepted: v1 rNPV (unconditional PoS, US single-indication peaks) priced RVMD at
  $9.61 vs a $184 market — it cannot capture sector repricing. Rebuilt around how VC/crossover/
  acquirer capital actually prices: conditional PoS after documented data signals (1.4x early /
  1.9x pivotal, cap 95%), global multi-indication peaks, follower platform options (RVMD:
  elironrasib + zoldonrasib), acquisition-lens ceiling (EV/peak-sales stage multiples).
- `src/ii/promise.py` + `config/promise.yaml`; valuation fair range for clinical names is now
  failure / promise-base / promise-high with conservative SOTP retained as metrics.rnpv floor.
  Company pages show the regime card (Undervalued/Fairly/Overvalued, implied peak scale).
- Live first outputs: RVMD base $31.9 high $177.3 vs $184.3 (overvalued, implied 5.9x peaks);
  CYTK $19.1/$59.7 vs $60.1; all 8 late-clinical currently overvalued vs promise in a crashing
  regime. Tests: `tests/test_rnpv.py` promise classification + conditional-cap cases.


## Phase 4F — pre-regime catch ranking + full pipeline coverage (2026-12-11)

```bash
uv run ii ingest trials --all        # CT.gov for all 98 (67 tickers matched, ~14.3k studies)
uv run ii fundamentals build         # + promise for SMMT/ARWR (pre-revenue registry gate)
uv run ii ranking build              # healthcare catch ranking, NO regime overlay
curl localhost:8000/api/ranking?sector=health_care
```

- Re-verification along the early-catch line: pipeline coverage widened from 8 to 98 tickers
  (sponsor-term derivation + verification); promise registry extended to SMMT (ivonescimab,
  positive pivotal) and ARWR (olpasiran, Amgen-sponsored trials — registry stage fallback
  because sponsor matching cannot see partner-run studies). Pre-revenue (<$100M revenue)
  registry names get promise-base fair midpoints regardless of archetype.
- Ranking (`src/ii/ranking.py`, `config/ranking.yaml`, migration 013): 96 vertical names ranked
  by catch score = 0.45 value-ratio (promise base or fair_mid vs price, log2-scaled) + 0.25
  oversubscription + 0.15 chokepoint + 0.15 signal (promise tier or valuation trend).
  **No market/sector regime inputs by construction** (test-enforced): regime applies only at
  the final multi-sector portfolio step. Graph gate shown as a column, not a filter.
- Snapshot #2 (2026-12-11): #1 MDGL 51.8 (2.13x generic fair/price, unmapped), #2 TMO 46.1
  (qualified, 0.89x, oversub 45.2), #3 PODD, #9 DGX (qualified, 1.31x). Qualified tier:
  TMO > DGX > WST > GEHC > ICLR > LLY > MRK > RVMD. Clinical hyped names (RVMD/SMMT/ARWR/KYMR)
  sit bottom on value ratio — the ranking's job is catching the *next* repricing, not chasing
  the last one. APD/LIN/ALB/BWXT included via vertical scope (oversub merged across sectors).
- Portfolio page leads with the ranking; snapshot section below retains the regime-applied
  healthcare portfolio (currently 100% cash). Tests: `tests/test_ranking.py` (score math,
  regime-independence by signature, live ranking shape).


## Phase 4G — convergence: oversubscription requires graph evidence (2026-12-11)

```bash
uv run ii graph suppliers   # batch 2: originators + suppliers across breakthroughs
uv run ii graph compute --yes --depth 9
uv run ii graph exposure    # 15 qualified
uv run ii ranking build
```

- Diagnosis (user): oversubscription table and breakthrough graph lists diverged — unmapped
  names reached "balanced" on pricing/growth drivers alone, while BOM templates carried
  almost no company edges. Both ends now meet:
- Oversubscription: regime driver removed (regime belongs to final portfolio step);
  weights demand .35 / capacity .30 / share .20 / pricing .15; **band requires graph
  evidence** (`graph_evidence`) — unmapped names show unscored with a quality-proxy score.
- Suppliers batch 2 (`config/graph/suppliers.yaml`, 40 edges): originators MRNA/BNTX (mRNA),
  GILD (ADC + CAR-T), AZN (ADC), NVS (CAR-T + AAV); DHR/Cytiva across protein-A, bags, skids,
  media, microfluidic mixers, SPPS; TMO media/freezers; Sartorius/Pall filters+bioreactors;
  GEHC PET. Qualified: 11 → **15** (adds MRNA, BNTX, GILD, DHR).
- Convergence verified: every banded oversubscription name is graph-qualified (DHR constrained
  62.2 top; TMO/WST/DGX balanced); unmapped composites capped ~31 and bandless. Ranking
  rebuilt on the converged inputs (snapshot #3 same-day upsert).


## Phase 4H — bottom-up discovery of unmodelled chains (2026-12-11)

```bash
uv run ii extract run company:PODD company:NBIX ... --extractors sec --max-depth 1
uv run ii graph discover
```

- SEC extractor boilerplate filter extended (forward-looking/trade-secret/litigation fragments
  rejected at source; PODD re-run now clean). Batch extraction over 24 unmapped/leader tickers:
  681 hypothesis edges → 101 pass quality filter (concrete multi-word label + supply noun in
  quote) → 91 clusters: 2 attachable to existing BOM nodes, 82 new-chain candidates, 7 service
  dependencies. Genuine signals: VRTX Cas9/guide-RNA third-party reliance (CRISPR chain
  unmodelled), UTHR single-source contract manufacturer, BBIO third-party manufacturing for
  approved products, REGN China-based suppliers.
- Pipeline side: 870 active/future interventions from graph-unconnected healthcare companies
  with no modelled product match (EXEL XL092 Ph3, JAZZ zanidatamab Ph3, BMY arlocabtagene...)
  — the candidate-breakthrough worklist. Human still selects breakthroughs; discovery
  enumerates the options with evidence. Known limits: extractor labels are fragments (quotes
  carry the evidence); partner-sponsored trials invisible to sponsor matching (ARWR/Amgen).


## Phase 4I — sector wrap-up: CRISPR chain + discovery loop closed (2026-12-11)

- New breakthrough template `crispr_editing.yaml` (platform:crispr_editing, Casgevy + HDR
  follow-ons; Cas9/sgRNA reagents, electroporation, HSC culture, apheresis/cryo shared nodes).
  Seeded from the Phase 4H discovery signal (VRTX 10-K Cas9 dependence).
- Suppliers batch 3: VRTX manufactures Casgevy + depends on Cas9 reagents; UTHR depends on
  small-molecule API via single-source ScinoPharm (discovery quote). Qualified: 15 -> **17**.
- Loop closure verified live: VRTX enters oversubscription at #2 (51.6, constrained) and UTHR
  balanced (33.1) — discovery -> template -> gate -> scorecard, all evidence-linked.
- `GET /api/graph/discover` exposes the discovery report (91 clusters; attachable count rose
  2 -> 5 after CRISPR nodes landed). Ranking + portfolio snapshot rebuilt on final inputs.
- Sector state at wrap-up: 13 breakthrough platforms, 17 graph-qualified companies, 96/98
  valued (rNPV SOTP + promise for clinical), pre-regime catch ranking snapshot live,
  regime-applied portfolio snapshot 100% cash by rule (crashing market + entry gates).


## Phase 4J — pre-regime sector sub-portfolio (2026-12-11)

```bash
uv run ii ranking subportfolio
curl localhost:8000/api/sector-portfolio?sector=health_care
```

- User direction: sector sleeves are **fully invested with no market/sector risk overlay**;
  cash/regime allocation happens only at the final multi-sector master step.
- `src/ii/sector_portfolio.py` + `config/sector_portfolio.yaml` + migration 014: top-12
  graph-qualified names by catch score, weights pro-rata to catch under 15% single / 35%
  archetype caps, target 100% invested (residual is cap leftover, not a regime call).
- Performance is forward paper tracking from inception (adj_close ratios from
  `prices_daily`), explicitly not a backtest. Inception 2026-12-11: DHR 11.9%, TMO 10.5%,
  DGX 9.9%, WST 8.5%, UTHR 8.2%, GILD 8.1%, VRTX 8.0%, GEHC 7.8%, ICLR 7.2%, LIN 6.9%,
  APD 6.5%, LLY 6.4% (indexed 100 at inception).
- `/portfolio` leads with ranking (00), then the sub-portfolio (01) with indexed
  performance chart vs SPY, then the regime-applied master snapshot for healthcare alone
  (02, still 100% cash by rule — shown for contrast).
- Monitoring: `uv run ii ranking monitor [--refresh]` (or `uv run python
  scripts/monitor_sleeve.py`) prints sleeve rate of return since inception, best/worst
  holding, and days held; --refresh re-downloads holding prices first. Page performance
  is computed on request from stored prices, so refresh keeps it honest.


## Phase 4K — full 11-sector build-out (2026-12-11)

```bash
uv run ii universe expand --per-sector 20   # 285 companies, 11 sectors (REIT overrides included)
uv run ii ingest sec <187 new tickers>      # background, ~9 min
uv run ii ingest prices --companies --limit 400
uv run ii universe classify && uv run ii sectors build
uv run ii graph seed all && uv run ii graph suppliers && uv run ii graph compute --yes --depth 9
uv run ii graph exposure && uv run ii fundamentals build && uv run ii regime run
# per sector: ii ranking build --sector <s>; ii ranking subportfolio --sector <s>
uv run ii portfolio master
```

- Universe: 285 companies (170 new + 17 financials backfill after REIT reclassification);
  archetypes refined post-ingest via SIC (84 reclassified). All 11 sectors active in
  `config/sectors.yaml`; sector dashboard gates generalized to data presence.
- Valuation: peers sector-scoped (vertical fallback), snapshots for all mapped companies,
  new methods `midcycle_ebitda` (energy/materials/semis/industrials) and `ffo` proxy (REITs),
  per-sector archetype method sets in fundamentals.yaml. 273/285 valued.
- Graphs: 20 new breakthrough BOM templates (2/sector) + suppliers batch 3 (originators for
  every new template product); 43 graph-qualified companies. Regime: 13 HMM entities
  (walk-forward start now adapts to short-history symbols like XLC).
- Outputs: catch ranking + fully-invested sub-portfolio per sector (thin sleeves invest
  min(100%, cap-limited) — indexed performance normalizes by invested weight); master
  portfolio combines sleeves by regime fit with market cash switch (currently 100% cash:
  market P(crash) ~1.0). Healthcare sleeve unchanged in size (12 names, 100%).
- Convergence spot-check: materials oversubscription APD constrained at top; every banded
  name graph-qualified (Phase 4G invariant holds in new sectors).
- 147 tests pass; ruff clean; Next build clean.
- **Data retention cleanup (2026-12-11)**: deleted 5.72M XBRL facts not referenced by
  `company_fundamental` (non-curated tags) and cleared duplicated CT.gov JSON from
  `pipeline_program.raw` (payloads remain in raw zone); VACUUM FULL fact+pipeline.
  DB 6,259MB -> 1,412MB (fact 5,127MB -> 511MB); remaining facts exactly equal normalized
  rows (1,061,323). New curated metrics require SEC re-ingest (as originally).
- **P1 customer-experience pass (2026-12-11)**: sector pages reordered answer-first
  (gated screen -> oversubscription -> supply chain; regime/transitions collapsed into a
  "Market weather" <details>); glossary tooltips for coined terms (chokepoint, graph gate,
  rNPV, PTRS, promise regime, catch score, regime); fair-range caption naming the
  min/max methods behind low/high; DGX graph-panel copy reconciled ("connected via edges,
  not on any BOM path"); global search (companies + graph nodes) in all topbars;
  /portfolio de-duplicated (healthcare regime snapshot section removed — master assembly
  supersedes it — order now ranking -> sleeve -> master -> catalysts, fits table visible
  even at 100% cash); version stamps removed from customer chrome. Review queue and debug
  numbers intentionally remain visible (user decision: no admin/user split).
- **P0 customer-experience fixes (2026-12-11, commit after 4K)**: anchor sector tags backfilled
  in DB (sector-filtered chains were returning 0 on every sector page); chokepoint score
  rendering fixed (31.25 shown as 3125% -> 31%); stale copy removed (sectors index, Levels
  "only healthcare" text, oversubscription driver count, dead REGIME column, anchor-demand
  legend); ranking next-catalyst now picks next upcoming readout (was oldest-ever, e.g. 2011);
  vertical_companies stat counts built sectors correctly. Review queue/debug transparency
  kept visible per user decision (no admin/user role split).
- **Phase 4L graph deepening (2026-12-11, non-healthcare sectors)**: new completeness
  audit `ii graph leaves` flags product/component/equipment/service nodes with no
  published decomposition edge (materials are acceptable terminals). All 20 non-healthcare
  anchors deepened sector-by-sector to **zero incomplete leaves** (healthcare untouched per
  instruction; its 48 leaves remain the future worklist). Headline growth: streaming 10->63
  nodes, fast fashion 7->57 and cloud virtualization 27->53 via shared subtrees, jet
  propulsion 10->39, container shipping 7->38, HVDC 7->37, grid storage 8->48, lithium
  refining 7->26, rare-earth separation 7->25. Obscure elements modelled with evidence:
  TSV/microbump HBM assembly, Mo/Si EUV mirrors + tin LPP source, AS/RS shuttles, Tier-3
  yarn spinning/dyehouses, payment HSMs, Frac perforating guns/BOP stacks, mixed-refrigerant
  LNG loops + GTT invar membranes, BESS BMS/thermal/clean-agent systems, wax-pattern/ceramic-core
  single-crystal casting, saponified SX extractant circuits, NdFeB strip casting/hydrogen
  decrepitation, dock levelers/seals/restraints, fusion-splice/OTDR plant, DRM packaging.
  All 20 anchors recomputed at depth 12; 148 tests pass, ruff clean.
- **Autonomous refresh on open (2026-12-28)**: `src/ii/refresh.py` + startup hook in
  `ii/api.py` — when the backend starts it checks staleness and, if due, runs the full
  decision chain in a background thread (`prices -> fundamentals/valuation -> regime ->
  per-sector ranking+sleeve -> master`). Read endpoints stay read-only; every run is a
  `run` manifest row. Due rules are pure & tested: prices stale >=2 calendar days on a
  weekday (weekends free; successful same-day refresh suppresses holiday retries),
  decisions stale when latest ranking predates latest price. Per-symbol price failures
  are tolerated (rollback + report; a dead ticker cannot abort the chain). CLI:
  `ii refresh [--status|--force]`; API: `GET /api/refresh/status`, `POST /api/refresh`
  (force). Frontend `RefreshPill` in SiteNav shows decision date / refresh-due / running
  step and triggers a refresh on click. Critical fix: `sector_portfolio.performance`
  now anchors inception to the sector's *earliest* snapshot — rebuilds persist current
  holdings with a new `as_of` and must not reset the track record to 100 (test-enforced).
  Verified end-to-end: 299 symbols priced, 273/285 valued, 13 regime entities, 11 sector
  rankings + sleeves rebuilt, inception 2026-12-11 retained. 152 tests pass, ruff clean,
  Next build clean.

## Phase 5 — oversubscription scorecard (first cut, 2026-12-10)

```bash
uv run ii oversubscription --sector health_care --limit 15
uv run ii oversubscription --sector materials --ticker APD   # full rule breakdown
```

- `config/oversubscribed.yaml`: 5 drivers / 14 rules with source, threshold, direction, lo/hi
  calibration band, confidence and note. Driver weights: demand–supply 0.30, capacity 0.25,
  share gain 0.20, pricing 0.15, regime 0.10.
- `src/ii/oversubscription.py`: evidence assembly from graph chokepoints (measured sub-scores
  only), exposure, positions, valuation and regime. Missing evidence is null per rule/driver;
  the composite is coverage-adjusted (missing driver = 0 contribution + lower confidence).
- API: `GET /api/oversubscription?sector=` summary/ranked; `GET /api/oversubscription/{ticker}`
  full breakdown; embedded in `/api/companies/{ticker}`.
- UI: sector dashboard section 05 ranked table; company page section 05 rule-by-rule evidence
  cards with FIRED markers.
- Verified: APD 40.8 balanced (coverage 0.665; dependency + substitutability fired on helium),
  LIN 37.8, ALB 4.5 commodity; health care max is PODD 37.5 but LOW-CONF (coverage 0.27) because
  it has no graph exposure. `tests/test_oversubscription.py` pins the registry sums, rule
  directions (incl. the inverted `categorical_not`), measured-only evidence and live ranking.

Still open: LLM qualitative extraction (allocation/KOL/convenience), backlog/shortage proxies
beyond node properties, expert review of 10 names.

Current local state: 98 companies across 11 sectors; 94 Health Care; 11 graph-qualified
(APD, BWXT, DGX, GEHC, ICLR, LIN, LLY, MRK, RVMD, TMO, WST); 87/98 with a fair value; unified
product graph of 310 active nodes / 204 live edges across 12 breakthrough roots (incl. RAS(ON)). `uv run pytest -q -m "not network"` passes
133 tests and ruff is clean. Live portfolio snapshot 2026-12-10: 100% cash (crash switch + entry/confidence gates;
see Phase 6 below). Backtest run #2 on the new graph: +36.6% vs SPY +150.2%.


## Phase 6 — portfolio, EV and backtest (first cut, 2026-12-10)

```bash
uv run ii portfolio build       # live snapshot (persisted)
uv run ii portfolio backtest    # 2020-01..today monthly PIT backtest
uv run ii portfolio report
```

- Registry `config/portfolio.yaml` v1.0.0 (docs/06 §8 has the full contract and numbers).
- `src/ii/portfolio.py`: geometric composite, scenario EV, eligibility/entry/caps/cash-switch,
  live snapshot persistence (`sql/010`), PIT backtest with next-open execution, cost
  sensitivity and stored bias checks. API `/api/portfolio*`, `/api/backtest`; UI `/portfolio`.
- Verified: run #1 (2020–2026, 83 signals) +41.0% vs SPY +150.2% (excess CAGR −9.2%/yr),
  Sharpe 0.10, maxDD −3.8%, avg cash 92.4%; look-ahead/restatement/costs/overfitting PASS,
  survivorship FAIL, graph/peer/regime PIT PARTIAL — all shown on the page, not hidden.
- The audit pass before Phase 6 (commit `5d5e351`) fixed: DCF cumulative compounding,
  residual-income book growth, point-in-time `annual_history` with period-aligned trends,
  peer-group multiples for two-ticker groups (APD regained a fair value; 87/98 valued), and
  factored `valuation.compute_valuation` so the backtest never clobbers live rows.
- Known structural limits, in order: 5-name qualified pool (graph extraction/review is the
  bottleneck), HMM history not persisted (proxy used historically), no delisted names.

## Next

1. Confirm chokepoint weights and deep-chain launch scope (docs/09, section 4).
2. Add NVO and CTLT to the company/universe tables (or map their CIKs into the graph seed) so the
   GLP-1 and biologics templates can be expanded from their own filings.
3. Build the second vertical so the sector-first IA is exercised by more than one sector.
4. Add older SEC filing archives for a longer backtest window.
5. Wire accepted review actions into an automatic rescore (today the reviewer must run
   `ii graph compute --yes`).
6. Deepen Phase 3b winners (ionizable lipids, agarose/red algae, PVDF, elastomers, borosilicate
   tube supply) and second-level platforms (CRISPR, continuous manufacturing); only then attach
   more companies and review SEC hypothesis edges — products before stocks (ADR-029).
7. Persist weekly HMM regime history so backtests can use real probabilities historically.
8. Phase 7: monitoring, watchlists, alerts and review cadence.
