# 04 — Methodology Registry

> The hypothesis is constant. The operationalisation is not.
> Never copy a valuation or oversubscription rule from one vertical to another without
> re-deriving it from that vertical's economics and evidence.

## 1. Why a registry

Every sector has different economics:

- a semiconductor fab and a hospital have different capital cycles;
- a drug's value is a probability-weighted pipeline, a distributor's value is working capital
  and route density;
- a bank's "supply" is balance sheet, a miner's is ore grade.

If one scoring function is reused across all of them, the model will silently encode one sector's
assumptions into another. The registry makes the logic explicit, versioned, and reviewable.

## 2. Structure

```
packages/methodology/
  healthcare/
    v0.1/
      vertical.yaml          # scope, universe, anchors
      archetypes.yaml        # company archetypes + valuation methods
      oversubscription.yaml  # drivers, rules, weights
      chokepoint.yaml        # criteria + weights
      sources.yaml           # data sources + cadence
      backtest.yaml          # protocol + metrics
      CHANGELOG.md
  semiconductors/            # later
  ...
```

Each file is validated against a JSON schema at load time. The model runner refuses to start
with an unknown or invalid registry version.

## 3. `vertical.yaml`

```yaml
id: healthcare
version: 0.1.0
status: draft
scope:
  include_gics_sub_industries:
    - pharmaceuticals
    - biotechnology
    - life_sciences_tools
    - health_care_equipment
    - health_care_supplies
    - health_care_distributors
    - health_care_services   # diagnostics only; providers/payers excluded
  exclude:
    - managed_health_care
    - health_care_providers
anchors:
  - id: anchor:glp1_obesity_us
    label: US GLP-1 / obesity
    demand_proxy: [prevalence, diagnosed_rate, treatment_rate, net_price]
  - id: anchor:oncology_nsclc_us
  - id: anchor:immunology_ibd_us
  - id: anchor:rare_disease_us
depth:
  default: 6
  max: 12
  min_publish: 5
```

## 4. `archetypes.yaml`

An **archetype** is a valuation/reasoning pattern, not a sector. The runner dispatches on
archetype.

```yaml
archetypes:
  commercial_pharma:
    detect:
      revenue_ttm_usd: "> 500_000_000"
      approved_products: ">= 1"
    valuation:
      methods: [peer_multiples, reverse_dcf]
      multiples: [ev_ebitda, pe, fcf_yield, ev_sales]
      adjustments: [patent_cliff, ira_exposure, pipeline_option_value]
    oversubscription_profile: drug_demand_supply
  late_clinical_biotech:
    detect:
      phase3_or_filed_assets: ">= 1"
      revenue_ttm_usd: "< 500_000_000"
    valuation:
      methods: [rnpv_sum_of_parts]
      cross_check: [ev_per_pipeline_asset, peer_catalyst_comps]
    oversubscription_profile: drug_demand_supply
    portfolio:
      allowed: true
      max_weight: 0.03
  early_clinical_biotech:
    detect:
      max_phase: "<= 2"
    valuation:
      methods: [none]
    output: watchlist_only
  life_science_tools:
    detect: {sic_or_industry: "life sciences tools"}
    valuation: {methods: [peer_multiples, reverse_dcf]}
    oversubscription_profile: tools_orders_capacity
  cdmo:
    detect: {business_model: "contract manufacturing"}
    valuation: {methods: [peer_multiples, reverse_dcf]}
    oversubscription_profile: cdmo_backlog_capacity
  medical_devices:
    detect: {sic_or_industry: "medical devices"}
    valuation: {methods: [peer_multiples, reverse_dcf]}
    oversubscription_profile: device_procedure_pullthrough
  diagnostics:
    detect: {sic_or_industry: "diagnostics"}
    valuation: {methods: [peer_multiples, reverse_dcf]}
    oversubscription_profile: diagnostics_volume_reimbursement
  distributor:
    detect: {sic_or_industry: "health care distributors"}
    valuation: {methods: [peer_multiples, fcf_yield]}
    oversubscription_profile: distribution_route_density
```

## 5. `oversubscription.yaml`

Each driver is a set of rules. A rule has an id, a proxy, a formula, a direction, a source and a
confidence. Weights are explicit and versioned.

```yaml
version: 0.1.0
drivers:
  demand_supply_tension:
    weight: 0.30
    rules:
      - id: ost.backlog_growth
        proxy: backlog_or_rpo_yoy
        formula: (backlog_t / backlog_t4 - 1)
        direction: positive
        source: [sec_10q, sec_10k]
        confidence: 0.9
      - id: ost.book_to_bill
        proxy: orders / revenue
        direction: "> 1"
        source: [company_ir, sec_8k]
        confidence: 0.7
      - id: ost.shortage_status
        proxy: fda_shortage_active
        direction: positive
        source: [fda_shortages]
        confidence: 0.95
      - id: ost.price_realization
        proxy: asp_or_wac_change - cogs_change
        direction: positive
        source: [cms_asp, sec_facts]
        confidence: 0.6
  innovation:
    weight: 0.20
    rules: [ost.first_in_class, ost.breakthrough_designation, ost.patent_breadth,
            ost.pipeline_phase_weight, ost.rnd_intensity]
  relationships:
    weight: 0.20
    rules: [ost.kol_guideline, ost.pharma_partnership, ost.payer_coverage,
            ost.gpo_contract, ost.customer_concentration_trend]
  convenience:
    weight: 0.15
    rules: [ost.oral_route, ost.dosing_interval, ost.at_home, ost.rems_burden,
            ost.cold_chain_complexity]
  price:
    weight: 0.15
    rules: [ost.gross_margin_vs_peers, ost.pricing_above_inflation,
            ost.gross_to_net_trend, ost.generic_exposure, ost.ira_exposure]
confidence_multiplier:
  min: 0.5
  max: 1.0
  method: min_evidence_confidence
```

Rules for authoring:

- Every rule must have a free data source. If it needs paid data, it is a `proxy` with a
  confidence penalty, not a hard rule.
- No rule may use a future-dated value. The runner enforces point-in-time joins.
- A driver with no evidence gets `null`, not zero. Nulls propagate to a lower confidence.
- Weights must sum to 1.0 per vertical; the validator rejects otherwise.

## 6. `chokepoint.yaml`

```yaml
version: 0.1.0
criteria:
  concentration: {weight: 0.25, proxy: [usgs_production_share, trade_share, supplier_count]}
  substitutability: {weight: 0.20, proxy: [qualified_alternatives, qualification_time]}
  capacity_tightness: {weight: 0.20, proxy: [utilization, lead_time, shortage, backlog]}
  switching_cost: {weight: 0.15, proxy: [regulatory_revalidation, redesign_cost]}
  geographic_concentration: {weight: 0.10, proxy: [top_country_share, export_controls]}
  pricing_power: {weight: 0.10, proxy: [price_change, margin_change]}
confidence: min_of_sub_scores
```

## 7. `backtest.yaml`

```yaml
start: 2010-01-01
end: 2025-12-31
universe: sec_point_in_time
rebalance: monthly
execution: next_open_after_signal
costs: {commission_bps: 5, slippage_bps: 10, borrow_bps: 0}
benchmarks: [SPY, QQQ, "60/40"]
metrics: [cagr, excess_cagr, sharpe, max_drawdown, hit_rate, calibration, turnover]
walk_forward:
  train: 2010-2018
  test: 2019-2025
  step: 1y
```

## 8. Versioning and governance

- Semantic version per vertical: `major.minor.patch`.
- Major = new archetype, new valuation method, weight change > 5pp, or a rule that changes the
  top-10 portfolio.
- Minor = new rule, new data source, threshold tweak.
- Patch = bug fix, wording.
- Every version has a CHANGELOG entry: what changed, why, evidence, expected impact, backtest
  delta.
- A version is **frozen** when a portfolio is published against it. The portfolio stores the
  exact version.
- Changing a rule requires: proposal → backtest → review → publish. No silent edits.

## 9. Adding a new vertical

1. Write `vertical.yaml`: scope, anchors, depth, universe.
2. Write `archetypes.yaml`: how companies in this vertical make money and how each archetype is
   valued. Do **not** import healthcare archetypes by default.
3. Write `oversubscription.yaml`: derive proxies from this vertical's capacity and demand
   mechanics. Reuse the five drivers conceptually, not mechanically.
4. Write `chokepoint.yaml`: define what "irreplaceable" means here.
5. Write `sources.yaml`: what free data actually exists.
6. Write `backtest.yaml`.
7. Build a 100-edge hand-labelled eval set.
8. Run a shadow backtest before the vertical is allowed into the portfolio.

## 10. Weight learning (deferred, but designed for)

The user wants the ability to deduce weights from historical data, not to hard-code them forever.

Design:

- Keep priors from theory (the proposed weights) as the starting point.
- Fit weights with constrained optimisation (weights ≥ 0, sum = 1, max change per iteration) on a
  training window.
- Validate walk-forward; report out-of-sample lift, not in-sample fit.
- Compare learned weights to priors. A large divergence is a **review trigger**, not an automatic
  replacement.
- Never learn weights on fewer than ~10 years or fewer than ~200 independent monthly
  observations.
- Freeze the learned weights per regime (e.g., rates-up vs rates-down) only if the sample
  supports it.
- Log the learned weights, the objective, the constraints and the data snapshot.

This is a Phase 6+ item. Until then, the priors are explicit and documented, not hidden.

## 11. Anti-patterns

| Anti-pattern | Why it is banned |
|---|---|
| Copying a P/E rule from tech into biotech | clinical-stage biotech has no meaningful P/E |
| Using a sector median across sub-industries | a distributor and a drug developer are not peers |
| Reusing a chokepoint weight across verticals | "concentration" means something different for a mine and a hospital |
| Hard-coding a number with no source | violates provenance |
| Tuning weights on the test period | fake performance |
| Treating a missing value as zero | biases scores toward companies with less disclosure |
| Backfilling a graph edge from a later filing | look-ahead |
| Letting an LLM assign a score directly | not reproducible, not auditable |
