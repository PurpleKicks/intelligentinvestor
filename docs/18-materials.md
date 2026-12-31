# 18 — Materials: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Materials sells **atoms at a spread**: extract/convert/refine basic inputs (ore, gas, brine,
timber, chemical feedstocks) and sell the output at a price set by global supply-demand, keeping
the margin between conversion cost and commodity price. Two structural facts drive all valuation:
(1) prices are exogenous and violently cyclical (McKinsey counts five cycles since 2000, with
volatility *within* cycles rising as ore grades decline); (2) assets deplete or must be rebuilt —
reserves and plants are inventories of future spread, not perpetuities.

## 2. Identifying breakthroughs

Materials breakthroughs are **process cost-curve resets**:
- Haber-Bosch ammonia synthesis (1913): fertilizer from air + gas; still the template.
- Bessemer/basic-oxygen steelmaking: steel from commodity to cheap structure.
- Chlor-alkali electrolysis at scale: chemicals from electricity.
- Lithium brine/sediment refining at battery grade (2020s): purity is the product.
- Rare-earth separation chemistry: midstream chokepoint (solvent extraction cascades) — the
  clearest current example: separation capacity, not ore, is scarce.
- Silicon purification (Siemens process) and polysilicon scale: solar cost curve driver.
- Carbon fiber precursor (PAN) industrialization: aerospace/EV weight breakthroughs.

Intuition heuristics: (1) follow the **conversion bottleneck** — ore is usually abundant, what is
scarce is permitted separation/refining capacity (rare earths, battery-grade lithium, uranium
conversion/enrichment); (2) grade decline is a slow guarantee of cost inflation — high-grade
assets near infrastructure are the durable spreads; (3) permitting timelines (7-15 yrs for mines)
make *permitted* resources a distinct asset class.

BOM sketch (rare-earth platform): platform:rare_earth_separation → magnets/catalysts →
separation cascades (solvent extraction circuits) → mixed rare-earth concentrate → bastnaesite/
monazite orebodies → fundamental: rare-earth oxides. Deep shared nodes with tech/EV chains
(magnets in motors, wind turbines) — cross-sector accumulation.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Miners / upstream materials | **NAV**: Σ discounted after-tax FCF per mine/asset at a stated long-term price deck ± corporate G&A capitalized; trade P/NAV vs cycle position (quality producers ~0.8-1.2× NAV mid-cycle, 0.4-0.6× trough, 1.5-2× peak) | Mid-cycle EV/EBITDA; EV/reserves per unit | Practitioner standard (mining NAV literature). The deck + cycle position are explicit, spot multiples are not a valuation |
| Mid-cycle earnings anchor | Earnings averaged over 7-10 years (never spot P/E) | ROIC through cycle vs WACC | Earnings average across the cycle is the only sustainable denominator (value-investor canon for cyclicals) |
| Steel/chemicals convertible spreads | Spread-based EV/EBITDA through cycle (conversion margin × volume) | Replacement cost floor | EBITDA swings feast-to-zero with spreads; mid-cycle spread is the asset |
| Specialty chemicals / gases (profitable, contracted) | Standard EV/EBITDA + DCF (these behave like industrials — contracted, less cyclical) | EV/Sales growth-adjusted | Contracted volumes + pass-through pricing de-couple from spot commodity — generic stack appropriate |
| Battery materials / lithium | NAV at battery-grade realization with ramp/premium explicit; option value for undeveloped resources at low weight | EV per tonne of resource (stated category: measured vs inferred — never blend) | Resource ≠ reserve; category honesty is the valuation |

Deck discipline mirrors energy: publish long-term price assumptions, show NAV sensitivity bands,
and classify cycle position (trough/mid/peak) as a scenario weight — the materials version of regime.

## 4. Intuition checklist & failure modes
- **Peak-price NAV**: valuing reserves at spot is the sector's original sin (identical to energy PV-10 abuse).
- Resource-category blending: inferred tonnes priced like proved reserves.
- Grade/decline denial: orebody average grade falling 1%/yr compounds cost invisibly.
- Human check: *"At what commodity price does this asset still earn its cost of capital through the trough?"* — if the answer needs today's price, it's a call option, price it as one.

## 5. Alternatives considered
- **Spot EV/EBITDA**: rejected for upstream (denominator is the cycle). Retained only for contracted specialty/gases names.
- **Replacement cost as primary**: retained as floor/cross-check only — operating assets routinely trade below replacement in troughs for years.
- **Real-options valuation for undeveloped resources**: intellectually right, data-hungry; v1 uses NAV with category haircuts instead, options noted qualitatively.

## 6. Data sources (free)
USGS Mineral Commodity Summaries (production, reserves, prices — our extractor already parses these);
SEC reserve disclosures (S-K 1300 technical reports in filings); LME/CME price history (FRED/exchange public pages).

## Sources
- McKinsey, *Through-cycle investment in mining* + *Global Materials Perspective 2026* (five cycles since 2000; above-cycle volatility).
- Mining NAV practitioner literature (P/NAV 0.8-1.2× mid-cycle quality producers; plateau economics).
- Selborne Research, *EV/EBITDA Through the Cycle: Steelmakers* (spread-driven EBITDA swings).
- USGS Mineral Commodity Summaries (annual; already in our extraction pipeline).

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Atoms at a spread: exogenous, violently cyclical prices over depleting/permitted
assets; mid-cycle earnings are the only sustainable denominator (docs/18 §1/§3).

**Recipe shipped.** `mining`/`metals`/`chemicals`/`construction_materials`/`materials_other`/
`packaging`: primary **`pe_normalized`**, `midcycle_ebitda` cross-check where it existed.
Peak/trough flags per name (NEM spot 2.76x fires peak). `reserve_nav_not_in_value` flagged
on mining/metals/chemicals/upstream-like names — no reserve/grade/deck data in schema, NAV
not faked (docs/18's NAV primary remains the #1 unbuilt recipe; mission recipe wins the
anchor meanwhile). **Conflict vs docs/18 §3** for specialty chemicals/gases ("contracted —
generic stack appropriate"): APD/LIN are exactly that sub-type, yet the mission puts
`chemicals` on pe_normalized. Live result below shows the conflict bites; graded not-yet
rather than silently re-tuning.

**Live spot-checks.** Mining median 1.00 (FCX 2.01, MLM 1.03, SCCO 0.97, VMC 0.87) and
materials_other median 1.14 — normalized recipe works where peer sets are real. Metals
dispersion is wild (ATI 0.34 vs STLD 2.57, n=3). Chemicals: APD 0.29 / LIN 0.31 — a 2-name
weak peer group where each normalized multiple is the other name's; the anchor is an
anecdote with a formula. ALB (materials_other) prints dcf fallback 2.01x.

**PIT calibration** (n=53): inverted at the cheap end — bucket 0 +82% (hit 90%) vs bucket 4
+45%. The 2024→latest window punished the normalized anchor (lithium/chemical trough
earnings mean-reverted upward through the "overvalued" bucket). Same caveats: mixed
horizons, beta, tiny peer sets.

**Graph.** Qualified materials 6/21 (29%) before and after — joint-highest sleeve.
`rare_earth_separation` + `battery_lithium_refining` seeded.

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| mining (4) | Screen-only | Med 1.00; NAV gap flagged |
| metals (3) | Screen-only | Dispersion too wide at n=3 |
| chemicals (2) | Not-yet | 2-name weak peer group; doc conflict unresolved by data |
| construction_materials (2) | Screen-only | AMRZ 0.82 / CRH 1.21 sane |
| materials_other (8) | Screen-only | Med 1.14; ALB fallback |
| packaging (2) | Screen-only | PKG 1.10 / SW 0.91 sane, n=2 |

**D-pass update (2026-12-31).** Specialty-gases peer group (APD/LIN/ECL) replaces the
1-name reciprocals: LIN 0.31 -> 1.17, ECL 0.86. APD stays 0.31 for an identified reason,
not a bug: impairment years collapsed its net income (3.83B -> -0.39B -> 0.53B), so the
median-3y anchor faithfully reports trough earnings against a recovery-priced stock.
Chemicals stays not-yet/screen-only borderline -> screen-only for LIN/ECL, APD explained.
Mining NAV remains unbuilt (no SK 1300 reserve ingest; PV-10 harvest does not apply to
miners). PIT materials rerun (n=53): still inverted at the cheap end (bucket 0 +73% vs
bucket 4 +45%).
