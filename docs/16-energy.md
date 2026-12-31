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

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Energy sells a depleting commodity at an exogenous price; profit is the spread
to position-specific breakeven, reserves decline by definition — no terminal value in an
upstream asset (docs/16 §1/§3).

**Recipe shipped.** Cyclical rule everywhere: `upstream`, `oilfield_services`, `energy_other`
primary **`pe_normalized`** (median-3y NI × peer normalized P/E), `midcycle_ebitda`/`pe`
cross-checks; fade-DCF-on-spot demoted (the known-bad anchor). `integrated` and `midstream`
also primary `pe_normalized` (integrated majors are through-cycle earners; the peer set still
contains refiners, whose normalized multiples now form the median — a stated impurity).
Per-name flags: `peak_cycle_earnings` (spot/median > 1.5x — fires on AR, DINO, OXY, MPC, VLO…)
and `trough_cycle_earnings` (< 0.6x). **Conflict vs docs/16 §3**: the practitioner NAV/PV-10
recipe is the doc's primary; the mission recipe wins because **no reserve/NAV data exists in
schema** — flagged per name as `reserve_nav_not_in_value`, never faked. NAV at a stated deck
remains the #1 data build for this sleeve.

**Live spot-checks.** After peer-normalized multiples: upstream median fair/price **1.00**
(n=13; EOG 1.43, APA 1.74, AR 0.48 with peak flag), integrated median 1.04 (CVX 1.01, COP
1.38, PSX 1.07, VLO 0.62). Before this pass the spot-peer-P/E version screened majors at
0.21–0.45x — the recipe, not the market, was wrong; the normalized peer multiple is the fix.
XOM produces **no value**: its stored facts lack annual/TTM-derivable periods (quarters only,
non-contiguous) so NI/revenue are absent from the snapshot despite $28.8B FY25 earnings in
the 10-K (ExxonMobil 2025 results, 30 Jan 2026) — ingest data gap, honestly rejected.
Midstream (EPD/WMB/OKE/TRGP reclassified in): median 1.17, EPD 2.47.

**PIT calibration** (n=69): the strongest cyclical lens here — bucket 0 +24% (hit 62%),
bucket 4 +77% (hit 100%), rising through the middle. Directionally correct discrimination
at the extremes; beta caveat applies.

**Graph.** Added `platform:midstream_pipeline` template (docs/16 §3 toll-road row; seeded +
computed, no company edges attach yet). Qualified energy 2/20 (10%) before → 2/24 (8%)
after midstream reclassification enlarged the denominator.

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| upstream (13) | Screen-only | Anchor decision-grade med 1.00; NAV gap flagged |
| integrated (7) | Screen-only | Majors ~1.0; XOM data gap; refiner impurity in peers |
| midstream (4) | Screen-only | New peer group; EPD tail |
| oilfield_services / energy_other (0) | Not-yet | No members in book |

**D2 decision (2026-12-30): probability-weighted deck range.** The user proposed
Markov-style regime probabilities for the price deck (substitutes/disruption/supply hints
from news) instead of a single deck. Adopted in hybrid form: (1) the deck stays a *range*
($50/$70/$90-style scenarios, docs/16 discipline); (2) scenario weights come from a
regime-transition model estimated on *historical price data* — deterministic, calibratable
(FRED DCOILWTICO to be ingested via the existing fred mechanism; not currently stored),
in the spirit of Hamilton regime-switching commodity models; (3) news enters only as dated,
human-checked signal overrides with a staleness guard (the healthcare `signal_stale`
pattern), never as unattended extraction — LLM/news sentiment was tested and rejected in
the healthcare pass, and uncalibrated narrative weights would manufacture false precision.
Benefit vs equal-weighted range: a probability-weighted expected NAV plus an honest
"probability the deck is in the trough regime" output. Prerequisite is the reserve/PV-10
ingest itself; deck weights without reserves would be decoration.

**D-pass update (2026-12-31).** XOM repaired via predecessor-CIK inheritance (successor
0002115436 inherits 0000034088 facts/filings in SEC ingest, `cik_predecessors` config):
XOM valued 1.05x on `pe_normalized`. Peer groups split integrated majors (XOM/CVX/COP:
1.05/0.79/1.23) from refiners (MPC/PSX/VLO/PBF). PV-10 cross-check live from harvested
SEC standardized measures (XOM $149.1B FY25 table, CVX $111.8B, EOG/FANG/OXY/AR/EQT/EXE/SM
smaller; PR/RRC mis-parses rejected by a market-cap plausibility filter at harvest).
D2 deck registry built (`ii signals deck`, config/price_deck.yaml): trailing-25y WTI
quartile tiers (trough <$50.8 / low-mid $50.8-66.1 / mid-high $66.1-86.9 / peak >$86.9),
stationary weights 18/28/25/30%, current regime mid_high (2026 avg $86.9). Grades stay
screen-only: PV-10 is a filed cross-check at the SEC deck, not yet a probability-weighted
reserve NAV (reserve volumes not ingested). PIT energy rerun (n=72): bucket 0 +24.9%,
bucket 4 +79.2% (hit 100%).
