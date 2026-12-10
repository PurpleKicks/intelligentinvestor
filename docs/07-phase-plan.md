# 07 — Phase Plan

Each phase ends with a **testable artifact** and an **exit gate**. A phase never blocks the next
phase's test: the API and UI are built against contracts, and can render fixture data before the
real model exists.

Estimated for one focused builder: ~5–7 months end-to-end. Phases 4 and 5 can run in parallel
after Phase 3 starts producing graph data.

---

## Phase 0 — Foundations and data audit (built 2026-12-05)

**Goal:** a reproducible skeleton and an honest picture of what data we can actually get.

Deliverables (all built and run locally):

- repo layout `src/ii/`, `config/`, `sql/`, `infra/`, `tests/`, `docs/`;
- local Docker Postgres on `:5433`; no MinIO — the filesystem raw zone mirrors the S3 key layout;
- config, structured logging, migrations, provenance and run manifests;
- immutable raw-zone writer, `run`/`raw_object` catalog, retry/backoff and per-host rate limiting;
- SEC ingest end-to-end: ticker map, submissions, XBRL companyfacts, filings, securities;
- FRED ingest with a keyless CSV fallback and the full Phase 1 series set;
- seed loader: 900 rows parsed, 98 in-vertical names mapped to CIK, 13 payers/providers excluded,
  3 unmapped rows across the whole file reported with reasons;
- data-quality flags for XBRL schedule facts (`is_future_dated`);
- 20-company healthcare pilot: 19,832 filings, 532,087 facts, 62,215 macro observations;
- 20 unit/integration tests, ruff-clean.

Acceptance tests (verified):

- `make universe` writes seed + mapping idempotently; `make universe-report` shows coverage.
- `uv run ii ingest sec LLY` writes raw + catalog + facts; a repeat run leaves the fact count
  unchanged (532,087 → 532,087).
- 98/98 in-vertical names map to a CIK; the 3 unmapped rows in the full 900 are non-healthcare.
- Point-in-time: a test inserts facts filed on two dates and asserts that a query at T sees only
  the earlier one.
- Provenance: every raw payload has a sha256, relative path, URL and retrieval time.
- 20/20 tests pass, including the DB-backed point-in-time test.

Exit gate: `make db-up && make migrate && make universe && make ingest-healthcare && make ingest-fred`
rebuilds the pilot on a clean machine.

Known gaps carried into Phase 2: prices are not ingested yet; filings cover only
`filings.recent` (~1,000 per company), not the full historical file set; XBRL tag allowlists for
valuation are not built; 14 biotech names still have `archetype = pending`.

---

## Phase 1 — Market and sector regime (1–2 weeks)

**Goal:** a market state machine and a healthcare sector state machine, with a backtest.

Deliverables:

- FRED/Treasury ingest for the regime feature set;
- market HMM (3 states: growing/flat/crashing), weekly, with state labelling by forward SPY
  drawdown;
- healthcare sector regime using XLV/IBB/XBI, rates, FDA approval counts, biotech funding proxy;
- regime page (even with fixture UI);
- backtest of state classification vs historical drawdowns (2007–09, 2020, 2022).

Acceptance tests:

- Reproduces the three historical stress windows with a documented confusion matrix.
- State probabilities are calibrated (Brier score reported, not hidden).
- No look-ahead: features at week T use data published by T.
- The dashboard renders the current state and its top drivers.

Exit gate: a reader can see *why* the model says "crashing" with the exact feature values.

---

## Phase 2 — Healthcare universe and fundamentals (2–3 weeks)

**Goal:** a clean, point-in-time healthcare dataset for every name we will score.

Deliverables:

- healthcare filter of `USmarkcapCompanies.csv` (100 names) → `companies`, `securities`,
  archetype classification;
- SEC facts normalization (revenue, margins, cash, debt, shares, R&D, capex, inventory);
- price ingest + corporate actions + validation;
- peer-set builder (archetype + sub-industry + size + growth/margin);
- coverage report by archetype;
- a `company` page skeleton fed by real data.

Acceptance tests:

- ≥ 95% of healthcare names have CIK, prices, 3 years of facts, archetype.
- Revenue/NI/cash/debt tie to the filing for a hand-checked sample of 20 names.
- Peer sets have ≥ 5 members or a documented fallback.
- Split/dividend adjustment matches a known reference for 5 names.

Exit gate: a valuation can be computed for any commercial-stage name without manual cleanup.

**Status (2026-12-08):** first cut complete. 98/98 names have CIK, prices, archetype and peers;
96/98 have three years of annual facts. `company_fundamental`, `peer_set` and `company_valuation`
are populated; `uv run ii fundamentals report` prints coverage. Revenue/NI/cash/debt traceability
is available with `uv run ii fundamentals verify --tickers ...`. Peer sets meet the ≥5 member rule
for all 98 names (67 archetype+size, 18 archetype, 13 vertical fallback). Split/dividend adjustment
is stored from yfinance `actions=True` in `price_action`; a reference comparison for five names is
still a manual check. The stage-aware valuation engine remains Phase 4.

---

## Phase 3 — Deep graph v1 and chokepoints (4–6 weeks; the long pole)

**Goal:** the master healthcare graph, deep enough to surface rare materials and single points of
failure, with evidence on every edge.

Deliverables:

- node/edge schema + Postgres/DuckDB implementation;
- seed YAML for 3 anchors (oncology NSCLC, GLP-1 obesity, immunology IBD) + 2 cross-cutting
  chains (biologics manufacturing, imaging/diagnostics);
- SEC/FDA/trials/patents/USGS/Comtrade extraction;
- LLM extraction with strict citation schema + validators + review queue;
- depth traversal, dependency weights, chokepoint metrics;
- chain explorer page (2–3 levels visible, full graph underneath).

Acceptance tests:

- Each anchor: ≥ 50 cited edges, depth ≥ 5 for the top-20 dependencies.
- 100-edge hand audit: ≥ 90% correctness, zero uncited published edges.
- The GLP-1 chain surfaces fill-finish/API/device constraints.
- The radiopharma or MRI chain surfaces at least one rare-metal dependency (Lu-177, Yb-176,
  niobium, helium).
- A broken source reduces coverage visibly; it does not silently drop nodes.
- Cycle detection works on a synthetic equipment cycle.

Exit gate: an analyst can answer "what does this company depend on, and what would break it?"
from the graph alone.

**Phase 3b status (2026-12-10):** rebuilt breakthrough-first. The four starter templates were
~10 nodes at depth 3 in silos; the graph is now one unified product graph (331 active nodes,
234 live edges, 9 platforms, 9 anchors, depth 5-7) seeded from nine templates in
`config/graph/`. New: `platform` node type + `unblocks` relation (migration 011), five
breakthrough templates (mRNA, ADC, cell/gene, radiopharma, oligonucleotide), deepened
GLP-1/biologics/imaging/oncology templates with canonical shared nodes, `ii graph deep`
cross-anchor aggregation, and platform support in the API dependency view and explorer.
Deepest shared dependencies today: elastomer closures (6 anchors), single-use bags (8),
borosilicate glass (6), multilayer film at depth 7. Company attachment is deliberately
staged after product decomposition (ADR-029); 7 companies currently pass the graph gate.


---

## Phase 4 — Sector IA, graph integrity and risk-adjusted valuation

**Goal:** make health care one vertical inside a sector-first product, gate valuation by a
verified supply-chain connection, and show a fair-value range whose assumptions and risks are
visible.

Phase 4 is split so the information architecture and graph contract are settled before more
valuation methods are added.

### 4A — Sector information architecture

Deliverables:

- `config/sectors.yaml`: eleven canonical US equity sectors plus an explicit map from the
  vendor labels in the 900-name seed.
- `sector` table and `company.sector_key`; `ii sectors build` is idempotent.
- `/sectors` sector index; `/sectors/{key}` sector dashboard; `/results` is an alias for the
  index, not a health-care page.
- Health care is one card among eleven. The other ten show their mapped structure and an explicit
  "vertical not built" state until their graph/fundamentals are built.
- The market → sector → idiosyncratic-stock hierarchy is rendered as three levels. Biotech is a
  context sub-regime of health care, never a fourth top-level risk level.
- Regime snapshots persist the fitted HMM transition matrix, empirical walk-forward transitions,
  expected state durations, state definitions and driver raw values. The UI presents a real
  transition table and states that rows are current state and columns are next week.

### 4B — Graph integrity, units and the ranking gate

Deliverables:

- Close duplicate open `(src, dst, relation)` edges and enforce a partial unique index.
- Store chokepoint inputs (`inputs` JSONB) so concentration, HHI, top geography/company share
  and every sub-score can be audited.
- Units are explicit: `share_pct` is 0–100, `criticality` and sub-scores are 0–1. No helper
  multiplies both.
- Two graph views:
  - **primary dependency graph** — anchor demand, products, components, materials, equipment,
    services, facilities; no company or geography clutter;
  - **secondary supplier landscape** for a selected node — company producers, disclosed market
    share, revenue-share proxy when disclosure is missing, relative growth, geography shares,
    HHI and sources.
- `company_product_position` and `graph_company_exposure` persist which companies produce a
  node, their position and whether the company passes the graph gate.
- Gate: a published edge from a company node to a dependency node with
  `chokepoint_score >= 20` **or** `dependency_max >= 0.5`. The ranked table is built after the
  gate; unnamed/unmapped companies remain visible in a separate table with the reason.

### 4C — Risk-adjusted valuation

Deliverables:

- Keep peer multiples (EV/Sales, P/E, FCF yield) and add a fade DCF, earnings power value
  (Greenwald), residual income (Ohlson/Penman) and a reverse DCF that reports the growth the
  price implies.
- Method selection stays archetype-aware and skips rather than guesses. Rejected methods keep
  their reason, arithmetic and peer observations.
- Peer sets use explicit economic groups for suppliers (specialty chemicals, industrial gases,
  nuclear components) instead of a shared archetype label.
- Add the company-specific trend/risk overlay: revenue growth vs peers, margin trend, FCF trend,
  PEG, implied growth vs history, leverage, value-trap conflict and cash runway.
- A composite score (valuation, graph, quality, trend, risk penalty) is shown but is a ranking
  device, not a probability or target price. The "largest gaps" table sorts graph-qualified names
  by gap, not by the composite.
- Scenario/expected-return math and rNPV remain later work; clinical-stage names are still gated
  to cash/burn/runway instead of a fake revenue multiple.

### 4D — deferred to Phase 7

Monitoring, watchlists, alerts, triggers and review cadence are moved to the monitoring phase.
They are not part of Phase 4.

### Acceptance tests

- The default dashboard route is a sector index; health care has a dedicated route.
- Re-parsing cannot create duplicate open edges; the unique index rejects them.
- A node with a 93.27% country share displays 93.27%, not 9,327%.
- A company with no published graph edge never appears in the ranked gap table.
- Adding a qualifying edge moves a company into the gated table; removing it returns the company
  to the unmapped table.
- A change in growth, WACC or terminal assumptions moves the DCF range in the expected direction.
- Negative-earnings and clinical-stage names do not break the multiple engine.
- Every ticker in the UI links to its Yahoo Finance quote page.

### Exit gate

Health care is one complete sector page inside the eleven-sector index, the graph gate is
enforced before ranking, every valuation has an evidence trail, and the other ten sectors are
present as structure rather than silently defaulting to health care.

---

## Phase 5 — Oversubscription scorecard (3–4 weeks; parallel with 4)

**Goal:** the *Oversubscribed* lens operationalised for healthcare, with evidence cards.

Deliverables:

- registry YAML for healthcare (drivers, rules, weights, confidence);
- rule engine + null handling + evidence assembly;
- healthcare-specific proxies: backlog, shortages, capacity, guideline, payer, route, pricing;
- LLM extraction for qualitative rules (allocation language, KOL, convenience) with citations;
- scorecard UI: driver breakdown, rule values, "why this fired".

Acceptance tests:

- Known supply-constrained cases rank in the top decile; known commodity cases rank lower.
- Every rule value has a source and an `as_of`.
- Missing data yields null + lower confidence, never a silent zero.
- Changing a weight changes the score deterministically and is logged.
- A domain expert reviews 10 names and agrees with the direction of at least 8.

Exit gate: a reader can see *why* a company is judged oversubscribed, rule by rule.

**Status (2026-12-10):** first cut built and verified.

- `config/oversubscribed.yaml`: 5 drivers (demand–supply tension 30%, capacity constraint 25%,
  market share & share gain 20%, pricing power 15%, regime tailwind 10%) and 14 rules, each with
  source, threshold, direction, an explicit lo/hi calibration band, confidence and note.
- `src/ii/oversubscription.py`: rule engine assembling evidence from graph chokepoints (measured
  sub-scores only — an unmeasured 0 stays null), company exposure, product positions, valuation
  (`fcf_yield`, `trend.growth_vs_peers`, gross margin) and regime snapshots. The composite is
  coverage-adjusted: drivers without evidence contribute 0 and lower coverage/confidence; they are
  never renormalized away (the first cut renormalized and scored unmapped names 100 — fixed).
- CLI `ii oversubscription --sector ... [--ticker APD]` prints the ranked table or the full
  rule-by-rule breakdown with FIRED markers.
- API `GET /api/oversubscription?sector=` (summary + ranked with driver scores) and
  `GET /api/oversubscription/{ticker}` (full breakdown); the company endpoint embeds the detail.
- UI: sector dashboard section 05 (ranked table with band, confidence/coverage, gate status and
  per-driver scores) and company page section 05 (every rule value, score, threshold, source and
  "why this fired").
- Current state: APD scores 40.8 (balanced, coverage 0.665) on helium evidence — dependency 1.0 and
  substitutability difficulty 0.9 fired; ALB (unmapped commodity) scores 4.5. Health care has no
  "oversubscribed" name yet because its qualified names sit on downstream product nodes with no
  measured constraint; unmapped names are capped by low coverage and flagged LOW-CONF.

Still open: LLM extraction for qualitative rules (allocation language, KOL, convenience), backlog /
shortage-specific proxies beyond node properties, and the domain-expert review of 10 names.

---

## Phase 6 — Composite, portfolio and backtest (3–4 weeks)

**Goal:** a defensible model portfolio and an honest point-in-time backtest.

Deliverables:

- composite score + expected value + scenario table;
- eligibility, weights, caps, cash switch;
- point-in-time backtest with delisted names, costs, next-open execution;
- metrics + bias checks + walk-forward report;
- portfolio page + history + rationale;
- paper portfolio inception snapshot.

Acceptance tests:

- All bias checks pass (survivorship, look-ahead, restatement, delisting).
- Out-of-sample metrics are reported, including underperformance.
- 2020 and 2022 stress windows behave sensibly.
- Every holding has a valuation range, EV, thesis-break condition and evidence.
- The portfolio is reproducible from the published snapshot + registry version.

Exit gate: a public, labelled paper portfolio exists with a track record page.

**Status (2026-12-10):** first cut built and verified (see docs/06 section 8 for numbers).

- `config/portfolio.yaml` v1.0.0: geometric composite exponents, eligibility, entry rule, caps
  (8% single / 25% archetype / 1% dust), cash switch, scenario EV, 15 bps base cost.
- `src/ii/portfolio.py`: pure scoring/caps/EV functions, live snapshot builder + persistence
  (`sql/010`: `portfolio_snapshot`, `portfolio_holding`, `backtest_run`), point-in-time monthly
  backtest with next-open execution and cost sensitivity, bias checks stored on every run.
- CLI `ii portfolio build|backtest|report`; API `/api/portfolio`, `/api/portfolio/history`,
  `/api/backtest`; UI `/portfolio` (holdings with V/O/C/R, EV scenarios, thesis-break flags,
  cash-switch state, equity curve vs SPY, calendar folds, bias-check table).
- First live snapshot (2026-12-10): 100% cash — market crash probability ~1.0 engages the full
  switch and no qualified name passes entry+confidence. First backtest (2020–2026): +41% total
  vs SPY +150%, excess CAGR −9.2%/yr, max drawdown −3.8%, avg cash 92%. Survivorship FAIL and
  graph/peer/regime point-in-time PARTIAL are reported, not hidden.

Still open: historical HMM persistence + refit-based regime history, delisted-name universe,
graph widening beyond 5 qualified names (review queue), turnover buffer enforcement.


---

## Phase 7 — Public product, monitoring and marketing (3–4 weeks)

**Goal:** ship the site, make it fast and trustworthy, and start the track record.

Deliverables:

- Next.js pages: home, healthcare, chain explorer, company, portfolio, signals, methodology,
  about;
- Securo palette + OpenStock UX (see `08`);
- FastAPI endpoints behind CloudFront/Amplify;
- freshness badges, data-source footer, disclaimer;
- monitoring: job failures, stale data, coverage drop, artifact publish, cost alarms;
- marketing assets: launch post, methodology explainer, "how to read this" page.

Acceptance tests:

- Lighthouse performance/accessibility ≥ 90 on the main pages.
- API p95 < 300 ms for cached endpoints.
- Freshness badge reflects the real artifact date.
- Every number is clickable to evidence.
- No console errors; mobile layout works.
- A new user can explain the product after 60 seconds on the home page.

Exit gate: public launch, with the paper portfolio and methodology live.

---

## Dependency graph

```
P0 ──> P1 ──┐
   └──> P2 ──┴──> P3 ──> P4 ──┐
                        └──> P5 ──┴──> P6 ──> P7
```

P4 and P5 both need P3's graph and P2's fundamentals. P6 needs P1, P4, P5. P7 needs P6 for the
portfolio page, but can start building the shell and static pages after P0.

## Milestones

| Milestone | What is true | Phase |
|---|---|---|
| M0 | One command rebuilds a pilot dataset | P0 |
| M1 | Market regime is explainable and backtested | P1 |
| M2 | Healthcare universe is clean and point-in-time | P2 |
| M3 | Deep graph surfaces rare-material chokepoints | P3 |
| M4 | Valuation ranges are plausible for 20 names | P4 |
| M5 | Oversubscription is rule-based and evidenced | P5 |
| M6 | Paper portfolio + honest backtest are public | P6 |
| M7 | Site is live and monitored | P7 |

## What can be tested before the next phase

| Phase | Test without the next phase |
|---|---|
| P0 | raw/normalized/provenance, idempotency, CSV mapping |
| P1 | regime backtest, driver explanations, fixture UI |
| P2 | coverage, tie-outs, peer sets, split adjustment |
| P3 | edge audit, depth, chokepoint sanity, cycle handling |
| P4 | 20-name plausibility, sensitivity, hand rNPV |
| P5 | rule evidence, null handling, expert review |
| P6 | bias checks, stress windows, reproducibility |
| P7 | Lighthouse, latency, freshness, evidence click-through |

## Scope discipline

- Do not add a second vertical until the healthcare portfolio has a 3-month paper track record.
- Do not add user accounts, watchlists or alerts until the portfolio is live.
- Do not add real-time prices; the thesis does not need them.
- Do not expand to all 11 sectors because the graph "looks easy". It isn't.
