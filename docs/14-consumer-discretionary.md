# 14 — Consumer Discretionary: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Discretionary sells **want, not need**: perception, fashion cycles, credit, and convenience.
Demand is elastic, taste-driven, and financed — which is why the sector's value drivers are
unit economics and replication speed, not accounting earnings in any single year. Two business
models dominate: *operators* (own the stores/fulfilment) and *franchisors/platforms* (others'
capital funds growth; royalty streams are software-like).

## 2. Identifying breakthroughs

Breakthroughs here are **distribution and format shifts**, not technologies per se:
- Discount warehouse economics (Walmart/Kohl's era): everyday-low-price + logistics scale.
- Category-killer retail (Home Depot/Best Buy): assortment depth as search-cost destruction.
- Fast fashion supply chain (Zara): 2-week design-to-shelf compression.
- E-commerce + Prime logistics (Amazon): distribution as membership annuity.
- Direct-to-consumer + social discovery (2010s): brand without shelf space.
- EV direct-sales and charging ecosystems (Tesla): product + network + software updates.
- Experience platforms (Airbnb/Booking): asset-light inventory aggregation.

Intuition heuristics: (1) follow the **cost-to-serve** — breakthroughs collapse search, shelf, or
fulfilment cost; (2) replication speed × unit payback is the moat metric (a great concept that
takes 7 years to pay back per store is a financing business, not a compounder); (3) private-label
mix is quiet pricing power; (4) credit attach (store cards, BNPL) flatters growth and hides
loss content — always look through it.

BOM sketch (e-commerce platform): platform roots → fulfilment network (FCs, sortation), last-mile
delivery (contracted + owned fleets), payments/fraud, marketplace seller onboarding → deep nodes:
warehouse automation (robotics vendors), cardboard/packaging materials, diesel/electric fleets,
data centers. Shared scarce nodes: logistics labor networks, air freight capacity, payment rails.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Retail chains (operators) | EV/EBITDA on normalized (through-cycle) EBITDA + unit-growth DCF driven by **net unit growth × AUV**; payback math (cash-on-cash per store) | EV/Sales on SSSG-adjusted sales; FCF after maintenance capex | EBITDA multiple is practitioner standard; growth chains underwrite ~30-35% cash-on-cash per unit (~3-yr payback) |
| Restaurants | Operator/franchisor split: operators EV/4-wall EBITDA by unit maturity; franchisors capitalize royalty streams (higher multiple, asset-light) | System sales growth = net openings + SSSG decomposition | Public chains trade at large premiums to private SDE multiples (~17× vs ~2-7×) — growth durability is what's being bought |
| Franchisors / platforms (travel, marketplaces) | DCF on take-rate × volume; EV/EBITDA | EV/Gross bookings | Asset-light toll roads; growth + take-rate expansion is the whole model |
| Auto OEMs / EV makers | Through-cycle EV/EBITDA (never peak auto earnings); SOTP for software/energy credits where material | EV/vehicle-unit disclosures (cash vs credit profit split) | Auto earnings are violently cyclical; spot P/E at peak is the classic trap |
| Homebuilders | P/B on adjusted book + backlog gross margin; land value sensitivity | EV/EBITDA mid-cycle | Inventory/land at cost understates in upcycles, overstates in downturns — book needs marks |

Normalize everything through a cycle: discretionary spot earnings in a consumer downturn or
boom are both lies. SSSG decomposition (price vs volume vs mix) is the diagnostic that separates
pricing power from inflation pass-through.

## 4. Intuition checklist & failure modes
- **Store-count growth bought with cannibalization**: openings ≠ growth; check four-wall cannibalization and sales transfer.
- **Credit-flattered revenue**: store-card/BNPL attach inflates sales conversion; loss content arrives 12-18 months later.
- **Lease-adjusted leverage**: EV must include operating leases (ASC 842) or multiples are fiction — the most common modelling error in this sector.
- Human check: *"Would I rebuild this store format from scratch today at this payback?"* — if not, the multiple is paying for history.

## 5. Alternatives considered
- **P/E on spot earnings**: rejected (cyclicality + lease distortion). Lease-adjusted EV/EBITDA with normalized earnings is strictly more robust.
- **Liquidation/asset value for retailers**: useful only as distress floor; going-concern format economics dominate normal cases.

## 6. Data sources (free)
SEC segments (store counts, SSSG in 10-K MD&A — our filings already ingested); Census retail
sales (FRED already loaded); company unit disclosures; lease liabilities from balance sheets
(XBRL lease tags partially in fact table).

## Sources
- IB interviews / Auxo / Sofer Advisors restaurant valuation guides (operator vs franchisor; AUV, four-wall EBITDA, payback underwriting 30-35%).
- Restaurant Bottom Line unit-economics note (cash-on-cash per unit).
- Practitioner EV/EBITDA references for retail (lease-adjusted enterprise value).
