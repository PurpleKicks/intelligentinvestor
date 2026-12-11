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
