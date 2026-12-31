# 19 — Real Estate: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Real estate monetizes **location × time**: rent for space, appreciation from scarcity + income
growth, and development spread (build at cost, stabilize, refinance/sell). Listed vehicles
(REITs/REOCs) are wrappers whose tax status forces payout — so the investable metrics are
cash-flow-based (FFO/AFFO), not GAAP earnings (depreciation makes net income meaningless).
Value lives in the property portfolio (NAV), the in-place rent roll, and the development pipeline.

## 2. Identifying breakthroughs

Real-estate breakthroughs are **financial-structure and use-conversion** shifts:
- The REIT itself (1960 US tax legislation + 1986 reforms): securitized, distributed real estate.
- CMBS/securitization cycles: debt-market access as a breakthrough (and bust amplifier).
- Data centers as a property type (2010s-2020s): power + fiber scarcity repriced "warehouses with servers" into critical infrastructure — currently the sector's live platform shift.
- Logistics/warehouse networks (e-commerce fulfillment): location value moved from retail frontage to last-mile nodes.
- Build-to-rent / single-family rental at scale: institutional operations applied to scattered housing.
- Office-to-residential conversion economics: obsolete stock repriced by conversion cost + housing scarcity.
- Tokenized/ fractional ownership (emerging, unproven at scale): distribution breakthrough claim — treat as option.

Intuition heuristics: (1) follow **power and permits** — data-center and logistics value is now
set by grid interconnection queues and zoning, not buildings; (2) rent growth vs replacement cost
gap is the development signal (build when market rent > replacement-cost rent by a margin);
(3) lease structure is destiny (WALT, escalators, tenant credit) — two buildings, same NOI, different values.

BOM sketch (data-center platform): platform:ai_datacenter_properties → powered shells →
elements: grid interconnects, transformers/switchgear, cooling systems, fiber routes →
fundamental: copper, electrical steel, land near substations. Shared deep nodes with IT/industrials
(power equipment) — the same atoms, third sector.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Equity REITs (diversified/office/retail/residential) | **NAV**: Σ (property NOI ÷ market cap rate by submarket) − debt − preferred, ÷ shares; premium/discount to NAV as the regime variable | P/FFO and P/AFFO vs growth (justified multiple from AFFO conversion, COE, growth — e.g. ~13.6× FFO at 8.5% COE, 3% g, 75% conversion in textbook calibration) | CFA/practitioner canon: traded REITs are valued on NAV, P/FFO, P/AFFO or DCF in combination; AFFO yield (AFFO/price) is the cash-return anchor |
| Data-center / logistics REITs | NAV with replacement-cost floor (power-secured land is scarce) + AFFO growth from development spreads | EV/EBITDA on stabilized assets; NAV premium justified by development pipeline value | Scarcity (power/permits) supports persistent NAV premiums — check pipeline delivery pricing power |
| Mortgage REITs | Book value × sustainable ROE (levered spread income is a financing business) | Dividend coverage by net interest spread; leverage limits | mREIT equity is a levered bond portfolio — residual income on book, with rate-shock haircuts |
| REOCs / developers | DCF on development pipeline + stabilized asset NAV | Land bank valued at entitlement stage discounts | Pipeline is an option portfolio (like healthcare pipeline): stage-gate by entitlement/construction status |
| Real-estate operating companies (brokers, services) | Standard EV/EBITDA / FCF (fee businesses) | — | Not asset owners; generic stack applies |

NAV discipline: cap rates must be *transaction-evidenced by submarket*, not manager marks —
the 2022-24 office write-down cycle is the cautionary tale. Premium/discount to NAV is itself
the regime signal (persistent premium = growth franchise credited; persistent discount = governance/legacy asset discount).

## 4. Intuition checklist & failure modes
- **Manager-marked cap rates**: NAV using internal cap rates 100bps inside market = fictional premium.
- FFO without AFFO: straight-line rent and recurring capex/leasing costs flatter FFO; AFFO is the honest numerator (conversion ~75% typical).
- Lease expiry concentration: WALT <3 yrs with mark-to-market rents falling = NAV air pocket.
- Human check: *"What would a private buyer pay for this rent roll today, building by building?"* — if public price needs a story private buyers won't pay for, it's the discount/premium talking.

## 5. Alternatives considered
- **P/E on GAAP earnings**: rejected (depreciation fiction).
- **Pure DCF on manager NOI forecasts**: retained only as NAV cross-check with transaction cap rates; private-market evidence outranks modelled rent growth for stabilized assets.

## 6. Data sources (free)
SEC filings (NOI/rent roll/occupancy in MD&A and supplemental packages), FRED housing/cap-rate
proxies (mortgage rates, Case-Shiller), county recorder/permitting data (later), company
supplemental NAV disclosures in 8-Ks.

## Sources
- CFA Institute, *Publicly Traded Real Estate Securities* (NAV, P/FFO, P/AFFO, DCF in combination).
- Wall Street Prep REIT valuation (cap rates, FFO/AFFO as the three core metrics).
- IB interviews REIT accounting primer (FFO/AFFO definitions, conversion rates).

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Location × time rent; REIT payout forces cash-flow metrics — GAAP NI is
depreciation fiction, FFO/AFFO and NAV are the honest numerators (docs/19 §1/§3).

**Recipe shipped.** `reit_equity` primary **`ffo`** (existing NI+D&A proxy vs peer FFO
yield), `pe` cross-check. Two honest gaps now flagged per name:
`reit_nav_not_in_value` (no NOI/cap-rate data in schema — premium/discount to NAV not
modelled; NAV remains the unbuilt primary per docs/19) and
`cash_rate_sensitivity_not_modelled` (FFO-multiple compression when rates rise is stated,
not modelled). `reit_mortgage`: `residual_income → pe` (levered book-spread physics,
docs/19). `real_estate_services`: `pe` primary.

**Live spot-checks.** Median fair/price 1.08 (n=16 valued) — the FFO anchor is level-sane
where spot-median sat at 0.81. Dispersion: WELL 0.33 (FFO proxy vs healthcare-REIT premium),
EQIX 0.53, BXP 1.94, FRT 1.33, UDR 1.78. SPG unvalued: stored share count is 8,000 (thousands
on the cover) → methods rejected by the plausibility guard; data gap, not a recipe verdict.

**PIT calibration** (n=48): inverted — bucket 0 +34% (hit 78%) is the *best* bucket,
bucket 2 +7.7% worst. The FFO gap did not rank forward returns in this window (rate-driven
sector beta/repricing dominated a 1–2y mixed horizon). Anchor levels plausible; ranking
signal unproven.

**Graph.** Qualified RE 3/17 (18%) before and after. `powered_datacenter_real_estate` +
`modern_logistics_parks` seeded.

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| reit_equity (17) | Screen-only | FFO anchor med 1.08; NAV + rate-sensitivity gaps flagged; SPG data gap |
| reit_mortgage (0) | Not-yet | No members in book |
| real_estate_services (0) | Not-yet | No members in book |

**D-pass update (2026-12-31).** NOI harvesting is live but conservative: after explicit-scale
and market-cap-plausibility filters (segment tables in thousands and single-asset figures
rejected), only KIM ($1.57B total NOI) is surfaced in diagnostics this pass; the rest keep
`reit_nav_not_in_value`. SPG's D5 share fix (1.47x FFO) stands. Grade unchanged: screen-only
(cap-rate NAV still unbuilt).
