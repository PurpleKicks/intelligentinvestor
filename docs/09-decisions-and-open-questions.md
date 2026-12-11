# 09 — Decisions, Assumptions and Open Questions

## 1. Decision log (ADRs)

| ID | Decision | Rationale | Revisit when |
|---|---|---|---|
| ADR-001 | Healthcare is the first vertical | richest free event data, clear supply-chain chokepoints, user selected it | after a 3-month paper track record |
| ADR-002 | Vertical slice covers oncology, GLP-1/metabolic, immunology + tools/CDMO + imaging | user wants comparison across therapeutic areas, not one disease | after phase 3 |
| ADR-003 | Chains run deep, to raw materials and critical metals | the thesis is about distant irreplaceable nodes; rare metals are real chokepoints | never; depth is core |
| ADR-004 | Stage-aware valuation (multiples/reverse DCF/rNPV/watchlist) | one formula cannot value a distributor and a Phase 2 asset | per archetype review |
| ADR-005 | Rule-based oversubscription scorecard, not an ML score | explainability and reproducibility are the product | when weights can be learned with enough history |
| ADR-006 | Proposed weights 30/20/20/15/15 + confidence | theory-led prior from *Oversubscribed*; documented, not random | phase 6 calibration |
| ADR-007 | 10–20 names, score-weighted, monthly, cash switch | matches 3–12 month horizon and positive-EV mandate | after live track record |
| ADR-008 | Point-in-time backtest 2010–2025 | honest validation; survivorship and look-ahead are fatal | never; it is the bar |
| ADR-009 | S3 + Parquet + Postgres + DuckDB + Lambda at production | cheap, reproducible, one fewer graph system | if traversal latency or scale demands it |
| ADR-010 | No auth at launch; public model portfolio | speed; accounts add cost and scope | when personalized watchlists are requested |
| ADR-011 | Batch-first, static-serving | 3–12 month horizon; no live quotes needed | if alerts/intraday become a product |
| ADR-012 | Rebuild the frontend; keep only the primitive idea | the current sketch is not a foundation | never |
| ADR-013 | Atomic publish with pointer flip | never serve a half-built model | never |
| ADR-014 | LLM extraction only with verbatim quote + locator | hallucination is the biggest graph risk | if extraction quality is proven |
| ADR-015 | No paid data in the critical path | user constraint and product positioning | if revenue supports it and users demand it |
| ADR-016 | **Local-first build:** Docker Postgres, filesystem raw zone | no hosting decisions or costs before the system works; local raw keys mirror S3 exactly | at the end, before public launch |
| ADR-017 | **LLM order:** Gemini → OpenRouter → Groq → local Ollama | Gemini free tier is primary on public text; the user already holds OpenRouter/Groq keys and a local Gemma model; no LLM in deterministic scoring | if quality/cost/rate limits change |
| ADR-018 | **Universe:** 98 investable names; small-cap chokepoints graph-only | user confirmed business-model inclusion; the 900-name seed stops at ~$7.8B, so rare-material suppliers stay visible but non-investable | Phase 3 universe review |
| ADR-019 | **Branding deferred** | trademark/name decision is not on the critical path; working name is used in code only | before public launch |
| ADR-020 | **XBRL schedules flagged, not deleted** | future-dated maturity/obligation facts are known at filing time but are not reported-period fundamentals | never |
| ADR-021 | **Sector-first IA; health care is 1 of 11** | a health-care-only dashboard reads as the whole product; the taxonomy must be visible and the default route must be the sector index | after the second vertical is built |
| ADR-022 | **Two graph views** | the dependency chain is unreadable when company and geography nodes are mixed in; supplier concentration belongs in a secondary view for one selected node | if a combined export is requested |
| ADR-023 | **Graph gate before valuation ranking** | a cheap multiple without a verified chain position is not the product thesis | after a backtest shows the gate destroys signal |
| ADR-024 | **Percent units are explicit** | `share_pct` is 0–100; `criticality`/scores are 0–1. Mixed units produced a 9,327% display bug | never |
| ADR-025 | **Watchlists/monitoring deferred to Phase 7** | Phase 4 is IA, graph integrity and valuation; alerts need a stable data refresh first | when Phase 7 starts |
| ADR-026 | **No formula silently guesses** | missing valuation inputs skip a method and keep the reason; clinical-stage names show cash/runway instead of a fake multiple | never |
| ADR-027 | **Breakthrough-first graph** | platform approvals (mRNA-LNP, ADC, CAR-T, AAV, GalNAc, radioligand) unblock downstream product families; map platforms and their input subtrees before mapping companies | when a second sector's breakthrough taxonomy is defined |
| ADR-028 | **One unified graph, anchors as views** | subdomain silos hide shared deep dependencies (closures, films, resins, glass) that accumulate across therapies | never |
| ADR-029 | **Products before stocks** | starter company data produced no meaningful conclusions; decompose products/supply chains first, attach companies to mature nodes later. Portfolio/backtest outputs are plumbing tests until then | when the product graph reaches depth >= 6 on core anchors |
| ADR-030 | **Two graph views only (BOM + market)** | demand-framing nodes (anchors/indications/treats) and orphan subtrees were clutter that hid the decomposition; View A walks breakthrough -> elements -> fundamental elements, View B shows company share per element and feeds idiosyncratic qualification | never |
| ADR-031 | **Healthcare recipes, not generic formulas** | rNPV SOTP for development-stage (BIO base rates, unadjusted v1); LOE-cliff DCF for commercial pharma; manual peak-sales registry until epidemiology automation is worth it | after first readout-season review |
| ADR-032 | **No backtest for this strategy** | forward-looking catalyst/valuation system; historical backtest on starter graph was plumbing, not evidence | never (revisit only with PIT graph + delisted universe) |
| ADR-033 | **Promise regime for development-stage names** | unconditional base-rate rNPV alone cannot capture sector repricing (RVMD); price vs conditional-PoS global-peak promise + acquisition ceiling classifies under/fair/overvalued with implied assumptions shown | after first catalyst season review |
| ADR-034 | **Pre-regime ranking first, regime last** | sector catch ranking excludes market/sector risk entirely; regime/cash applied only when combining sectors into the final portfolio | never |
| ADR-035 | **Oversubscription requires graph evidence** | pricing/growth quality alone must not label a name oversubscribed; both-ends convergence (scorecard <-> graph gate) is a correctness invariant, measured by qualified overlap | never |
| ADR-036 | **Sector sleeves are pre-regime and fully invested** | cash/regime allocation is a master-portfolio decision across sectors; sleeves track forward paper performance from inception so each sector's stock selection can be judged alone | never |

## 2. Assumptions

- The seed CSV is a *current* universe and a TradingView 20-sector snapshot, not point-in-time.
  It is used for the live product; the backtest universe is reconstructed from SEC.
- The seed is mapped by business model, not sector label. `config/universe.yaml` is the source of
  truth; it yields 98 in-vertical names (86 core, 5 distributors, 3 CROs, 4 suppliers) and
  excludes 13 payers/providers.
- The CSV's `mkt_cap` string is the size field; it is parsed to USD and bucketed. The scraped
  prices, P/E and EPS are validation-only and are never published.
- **Postgres runs locally in Docker** (`localhost:5433`). Managed Postgres is a launch-stage
  decision, not a build-stage one.
- **Raw payloads live on the local filesystem** under `data/raw/{source}/{dataset}/as_of=.../`.
  The key layout is identical to the future S3 prefix, so the writer can swap backends without
  touching the pipelines.
- SEC requires a descriptive User-Agent with a real contact. The repo default is a placeholder;
  it must be replaced before any non-local use.
- FRED is ingested through the keyless CSV endpoint, so no key is required. The API path is
  implemented for when a key exists.
- yfinance remains usable for daily EOD at ~900 names; prices are Phase 2. If it breaks,
  Stooq/free sources are the fallback.
- Gemini free tier is acceptable for public filings/trials/patents. OpenRouter, Groq and local
  Ollama are fallbacks behind one provider interface (Phase 3).
- GitHub Actions free minutes cover weekly jobs; long backtests may need a local runner.
- Public sources remain available under current terms; every source has a documented fallback.
- The product is a research tool, not investment advice; legal review is required before launch.

## 3. Resolved in the Phase 0 kickoff (2026-12-05)

| # | Question | Answer |
|---|---|---|
| 1 | Healthcare mapping and cross-sector names | **Yes.** Include distributors, CROs, industrial-gas/nuclear suppliers by business model; exclude the 13 payers/providers; include `LH`/`DGX`/`SOLV`/`BTSG`; allow ADRs. |
| 2 | Expand the investable universe to small caps? | **Graph now, invest later.** Small-cap CDMOs and rare-material processors are first-class graph nodes, not portfolio names. |
| 3 | Branding | **Later.** Keep the working name; rename before public launch. |
| 4 | LLM policy | **Gemini primary; OpenRouter, Groq and local Ollama (Gemma 4B) as fallbacks.** Public text only. Deterministic scoring; LLM only extracts with citations. |
| 5 | Postgres host | **No host.** Local Docker for now; decide managed hosting at the end. |
| 6 | Hosting | **Deferred.** Build and test locally; decide deployment after the system works. |

## 4. Still open

### Needed before Phase 3–4

1. **HMM specification.** 3 states, weekly, features as proposed (unemployment Δ, 10Y-2Y, HY OAS,
   CPI/PCE Δ, GDP Δ, dollar index, VIX, defaults). Crash label = ≥20% peak-to-trough? Or explicit
   thresholds? Do you want a 4th state ("recovery")?
2. **Chokepoint weights.** Proposed: concentration 25, substitutability 20, capacity 20,
   switching 15, geography 10, pricing 10. Confirm or adjust.
3. **Deep-chain scope.** Which rare materials must be visible at launch? Proposed minimum:
   niobium/helium (MRI), Lu-177/Yb-176 (radiopharma), cobalt/tantalum (implants), gadolinium/
   iodine (contrast), platinum (chemo/catalysts), semiconductors (devices).
4. **Therapeutic area priority.** Confirm oncology, GLP-1/metabolic, immunology for Phase 1;
   rare disease and CNS for Phase 2.
5. **Clinical-stage policy.** Confirm Phase 1–2 excluded from the portfolio, late clinical capped
   at 3% per name / 10% sleeve.

### Needed before Phase 6–7

6. **Weight learning.** Keep theory priors for the first public track record and learn weights
   only after ≥ 12 months of out-of-sample data, or constrain/learn at launch?
7. **Track record labelling.** "Paper portfolio" for the first 3 months, then "model portfolio"?
   Marketing claims must match.
8. **Open-source boundary.** Which parts go public: methodology only, frontend, full pipeline, or
   nothing until monetization is decided?
9. **Legal.** Who reviews the disclaimer and marketing copy? "Not investment advice" must be on
   every page that shows a holding.
10. **Data licensing.** yfinance/Yahoo is unofficial; confirm personal-research use and no raw
    redistribution. If the site is commercial, we may need to replace it.

## 5. Things I will not do without your explicit input

- Change the portfolio weights or the score weights.
- Add a sector outside the chosen vertical.
- Publish a holding without an evidence chain.
- Use paid data or a paid LLM in the critical path.
- Make a performance claim that the backtest does not support.
- Delete the existing `frontend/` before you confirm.

## 6. Next actions

1. Phase 0 is built and verified locally (see `10-implementation-status.md`).
2. Phase 1 is built and validated: 3-state HMM plus crash overlay for market, healthcare and
   biotech. Walk-forward AUC is in `10-implementation-status.md`.
3. Phase 3 graph first cut is built: 4 hand-authored healthcare chains, relation-aware traversal,
   chokepoint scores, and a `make graph` target.
4. Open decisions before deepening the graph: chokepoint weights, deep-chain launch scope,
   therapeutic-area priority, and clinical-stage policy (section 4 above).
5. Phase 2 fundamentals/valuation starts after the graph extraction plan is signed off.
6. Hosting, branding and managed Postgres are decided after the portfolio is live locally.

## 7. A note on dates and model knowledge

The design was written in December 2026. API limits, library versions, FDA rules, tax rules and
data terms change. Nothing in these docs should be treated as a live fact: every number, limit
and endpoint is verified at implementation time, and every published fact carries `as_of` and
`retrieved_at`. The system must never rely on the model's memory for a market fact.
