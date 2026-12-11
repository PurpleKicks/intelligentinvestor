# 16 — Energy: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Energy sells a **depleting commodity** at a world price the producer doesn't set. Profit lives in
the spread between that price and position-specific costs (geology, breakeven, transport), and
in midstream tolls on molecules that must move anyway. Reserves deplete by definition — there is
no terminal value in an upstream asset, only a decline curve. That single fact drives every recipe below.

## 2. Identifying breakthroughs

Energy breakthroughs are **extraction and transport technologies** that reset the cost curve:
- Rotary drilling + cable tool → deepwater (1990s): pre-salt, Gulf deepwater unlocked.
- Hydraulic fracturing + horizontal drilling (2000s shale): source rock becomes reservoir;
  US became swing producer. The defining modern breakthrough — well productivity per rig is the metric.
- 3D/4D seismic imaging: seeing reservoirs before drilling them.
- LNG liquefaction + shipping scale: gas becomes global commodity; US export capacity reprices continents.
- Combined-cycle gas turbines + cheap gas: coal-to-gas switching (power sector).
- Grid batteries + solar/wind cost curves: electrons from capex, not fuel.
- Enhanced geothermal / SMR (emerging): firm clean power claims — treat as options until cost curves prove out.

Intuition heuristics: (1) follow **breakeven curves** — a breakthrough is real when the marginal
barrel's breakeven drops for years, not quarters; (2) infrastructure atoms (pipelines, LNG trains,
interconnect queues) bottleneck a decade after the molecule breakthrough; (3) decline rates are
the honesty test — shale wells decline 60-70% year one, so growth must be drilled, not compounded.

BOM sketch (shale platform): platform:shale_hf → wells (rigs, pressure pumping, proppant sand,
water handling) → deep: silica sand mines, diesel fleets, steel casing (iron ore/coking coal →
steel), produced-water disposal geology. Shared deep nodes with industrials/materials (steel,
diesel, sand) — cross-sector accumulation again.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Upstream E&P | **NAV / PV-10 of proved reserves** at a stated price deck (strip vs long-term), adjusted for probable/possible categories; subtract net debt | EV/reserves (per boe), EV/EBITDAX mid-cycle | Practitioner standard (Citi E&P primer; SEC PV-10 at 10% pre-tax). The price deck IS the valuation — show deck sensitivity, never a point value at spot |
| Integrated majors | SOTP: upstream NAV + downstream/midstream EV/EBITDA + chemicals + trading | Through-cycle FCF yield at mid-cycle commodity prices | Segments have unrelated cycle exposures; spot-blended multiples lie |
| Midstream (pipes/terminals) | EV/EBITDA on fee-based contracted cash flows; DCF with contract tenor | Yield on distribution coverage | Toll-road economics: volume × tariff, minimal commodity risk where contracts are fee-based |
| Refiners | Mid-cycle cracking spreads × utilization; replacement-cost floor | EV/through-cycle EBITDA | Spot crack spreads are violently cyclical; mid-cycle normalization is the whole game |
| Oilfield services/equipment | EV/EBITDA on normalized activity (rig count/smart spending), backlog converting | EV/Sales at trough with operating leverage | Derivative of E&P capex budgets — value follows customer capex cycles with a lag |
| Renewables developers/IPP | Project-level DCF by contracted PPA price/tenor; merchant tail at conservative power prices | EV/MW installed, yieldco multiples | Contracted vs merchant mix is the credit; subsidized (ITC/PTC) value must be explicit |

Deck discipline is the sector's version of PoS honesty: publish the price deck, show NAV at
$50/$70/$90, and never capitalize peak-deck earnings. Terminal value = 0 for depleting assets;
growth capex only earns its place if it replaces declines at returns above the deck.

## 4. Intuition checklist & failure modes
- **Spot-price NAV**: valuing reserves at today's strip peak is the sector's original sin.
- Decline-rate denial: shale growth capital treadmill (capex ≈ depreciation of the base).
- Midstream "fee-based" books with commodity-sensitive renewals hidden in the fine print.
- Human check: *"At what oil price does this company still cover its maintenance capex and dividend?"* — that price, vs the deck, is the regime.

## 5. Alternatives considered
- **P/E on spot earnings**: rejected categorically (peak EPS traps in 2008, 2014, 2022).
- **Gordon-growth DCF on consolidated cash flows**: rejected for upstream (no terminal value; decline curves must be explicit). Retained only for contracted midstream/IPP with tenor-matched horizons.

## 6. Data sources (free)
SEC reserve disclosures (PV-10 in 10-Ks — our filings), EIA petroleum/supply data (free API),
rig counts (Baker Hughes weekly summary), FERC filings for pipelines, IEC/interconnection queues (later).

## Sources
- Citi E&P Valuation Primer (NAV/PV-10 methodology, strip price decks).
- S&P Global Commodity Insights on NAV/field netback/EV-reserves practice.
- IB Atlas energy guides (no terminal value for depleting reserves; NAV construction).
- Oil & Gas Financial Analytics white paper on PV-10 (SEC Reg S-X 10% pre-tax standard).
