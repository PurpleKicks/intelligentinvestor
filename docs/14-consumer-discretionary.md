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

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Discretionary sells want: unit economics (net openings × AUV, payback ~3y),
franchise royalty streams, and credit-flattered conversion (docs/14 §1/§3). Spot earnings in
a consumer boom/bust are lies; lease-adjusted leverage is the classic modelling error.

**Recipe shipped.** `retailer`/`restaurant`/`apparel`/`leisure`/`auto_oem`/`auto_parts`/
`discretionary_other`: **primary `pe_normalized`** (median-3y NI × peer normalized P/E),
`dcf`/`fcf_yield` cross-checks. `homebuilder`: `pe_normalized` + **`book_value`** cross-check
method (equity/shares, new) and `inventory_build` flag (inventory growth > revenue growth,
from annual facts). Same-store proxy = revenue growth vs peer median (already in trend;
exposed as `same_store_proxy_gap_vs_peers`). **Conflict vs docs/14 §3** (EV/EBITDA on
through-cycle EBITDA primary): the mission's normalized-P/E wins the anchor; EV/EBITDA is
not in schema as a peer multiple (no peer EBITDA fact series beyond operating income + D&A
in `midcycle_ebitda`, which remains available to auto_oem).

**Live spot-checks.** Leisure anchors are sane (ABNB 1.04, MAR 1.11, BKNG 0.87) with
`peak_cycle_earnings` firing on RCL (spot 1.58x median). Retailer median ratio 1.00 but
dispersion is the story: AMZN still prints the median-of-methods fallback at 8.12x price
(all primaries rejected by the >10x plausibility guard — rejected values/reasons stored;
the guard, not the recipe, is doing the work there), CMCSA left the sleeve (reclassified
`telecom_carrier`), COST 0.40, CVNA 0.23 with spot/midcycle 3.79x peak flag. TSLA (sole
auto_oem) 0.17 — normalized recipe vs a growth-priced OEM; single-name archetype, honest
screen only. No `homebuilder` names exist in the book today (recipe implemented + tested,
zero members).

**PIT calibration** (n=54): noisy; bucket 0 −1.9% (hit 20%) vs bucket 4 +24% (hit 71%) —
extremes discriminate, middle does not. Mixed horizons/beta caveats apply.

**Graph.** Qualified discretionary 2/20 (10%) before → 2/19 (11%) after (CMCSA out).
`ecommerce_fulfillment` + `fast_fashion_supply` templates already seeded.

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| retailer (12) | Screen-only | Median sane, tails (AMZN/COST/CVNA) not decision-usable |
| leisure (5) | Screen-only | Anchors 0.75–1.54, cycle flags present |
| restaurant (0) / apparel (1) | Not-yet / Screen-only | TJX 1.22 sane; no restaurant members in book |
| auto_oem (1) | Not-yet | Single-member archetype (TSLA) |
| homebuilder (0) | Not-yet | Recipe shipped, no members |

**D-pass update (2026-12-31).** AMZN repaired: its stored share count stopped at the 2022
split (509M); forced SEC re-ingest gives 10.8B shares and the anchor moved median-fallback
8.12x -> `pe_normalized` 1.53x price. Retailer stays screen-only (AMZN sane now; COST/CVNA
tails unchanged, membership unchanged per D1 no-expansion).
