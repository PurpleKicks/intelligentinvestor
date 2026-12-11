# 15 — Consumer Staples: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Staples sell **habit**: low ticket, high frequency, inelastic demand. Brands convert habit into
pricing power; distribution converts it into shelf dominance. Earnings are the most stable in
the equity market — investors rationally pay bond-like multiples for them (sector forward P/E
premium to S&P 500 has run ~26%, >2σ above its own history per Bloomberg 2026 data — the
stability is *priced*, which is itself the risk).

## 2. Identifying breakthroughs

Staples breakthroughs are **packaging, preservation, and channel** shifts:
- Refrigeration + canning (19th c.): food becomes storable/shippable.
- Concentrate + fountain models (Coca-Cola syrup): asset-light brand rent.
- Aseptic packaging / UHT: shelf-stable distribution without cold chain.
- Warehouse clubs (Costco model is discretionary-channel but staples economics): bulk pack as format.
- Premiumization/pet humanization (2020s): human-grade pet food, functional beverages —
  growth inside a no-growth category via trade-up.
- Private label as counter-breakthrough: retailer brands compress branded margins category by category.

Intuition heuristics: (1) pricing power is measurable — sustained price/mix above input inflation
with flat-to-up volume is the moat, everything else is commentary; (2) breakthroughs in staples
arrive as *packaging or channel* changes, not product inventions; (3) watch private-label share
by category — erosion is slow, then sudden.

BOM sketch (branded packaged food): platform roots (aseptic packaging, concentrate systems) →
co-packers, resin/film suppliers, aluminum can sheet, glass, cold/ambient logistics →
fundamental: polymers, aluminum, energy. Shared deep nodes with healthcare packaging
(films, glass) — cross-sector shared nodes again.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Branded food/beverage majors | Dividend discount / normalized FCF yield at low growth (Gordon with realistic 2-4% nominal growth — category volume is ex-growth) | EV/EBITDA through input-cost cycles; P/E premium discipline vs bond yields | Cash conversion is the product; terminal growth above nominal GDP is fantasy in mature categories |
| Household/personal care | Same, plus pricing-power scenario (price/mix vs volume elasticity) | Brand intangibles are off-balance-sheet — book-based methods understate; use earnings power | Pricing power compounds; small bps of annual price/mix dominate 10-yr value |
| Distributors/wholesalers (staples-adjacent) | Thin-margin EV/EBITDA + FCF yield (working-capital discipline is the model) | EV/Sales only as sanity (margins 1-3% make it fragile) | Route density economics — same recipe as healthcare distributors |
| Tobacco / regulated staples | Sum-of-parts by category decline curves (volume erosion priced explicitly) | Payout sustainability | Declining-volume cash cows are annuities with regulatory options — value the decay rate, not growth |

The sector's lesson for our generic stack: DCF works fine here *if* terminal growth is honest
(≤ nominal GDP, often less) and input-cost inflation is passed through at empirically observed
rates — pricing power measured in bps/year of EBIT margin (practitioner framing) rather than assumed.

## 4. Intuition checklist & failure modes
- **Paying bond prices for equity risk**: at >2σ premium to market, staples draw down with rates, not recessions (2022 lesson).
- Volume declines hidden by price/mix: after 3+ years of negative volume, "pricing power" is often just shrinkflation with an expiry date.
- Private-label inflection by category is the slow killer — check scanner-share trends, not management commentary.
- Human check: *"What does the consumer do instead if this brand raises price another 5%?"* — if the answer is "nothing," the moat is real; if "switches to store brand," it isn't.

## 5. Alternatives considered
- **Growth-style DCF with category growth**: rejected — mature categories don't grow; trade-up/premiumization is modelled as mix, not volume.
- **Sum-of-brands asset valuation (appraisal)**: rejected as primary (unverifiable intangibles); used only as sanity check via replacement-cost logic.

## 6. Data sources (free)
SEC segments (category revenue), USDA/ERS food price indices, BLS CPI components (FRED), company
volume/price disclosures in MD&A (our sec extractor can harvest price/mix commentary).

## Sources
- Bloomberg (2026) on staples forward P/E premium ~25.8% (>2σ) — stability is priced.
- Practitioner staples valuation frames (Pomegra/IB Atlas): pricing power in bps of EBIT; premium justified by earnings stability.
- Gordon-growth relation to P/E for mature payers (standard CFA curriculum).
