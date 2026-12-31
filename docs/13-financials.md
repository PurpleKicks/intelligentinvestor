# 13 — Financials: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Financials sell **trust intermediated at scale**: deposits → loans (banks), risk pooling →
premiums (insurers), order flow → fees (exchanges/brokers), assets → management fees (asset
managers). The balance sheet *is* the factory: equity capital supports risk-weighted assets,
and return on that equity (ROE) sustained above cost of equity is the whole game. Enterprise
value (EV/EBITDA etc.) is meaningless here — debt is raw material, not financing. Every recipe
below is an *equity* valuation.

## 2. Identifying breakthroughs

Financial breakthroughs are rarely products; they are **rails and scoring systems** that change
who can intermediate profitably:
- Card networks + credit scoring (1960s-80s): unbanked lending becomes a data business.
- Securitization (1970s-2000s): balance-sheet lending → originate-to-distribute.
- Electronic exchanges / market making (1990s-2000s): spread capture industrialized.
- Indexation (Vanguard model): fee compression as a feature — assets-gathering moat.
- Real-time payments / open banking (2020s): distribution unbundling from balance sheets.
- Stablecoins/tokenized settlement (emerging): float + interchange rearranged.

Intuition heuristics: (1) follow the **float** (who holds low-cost deposits/data and for how
long); (2) breakthrough winners own a *standard* (network, index, scoring bureau) and tax every
transaction on it; (3) distribution breakthroughs (app-based brokerage 2019-21) look explosive
and commoditize within one cycle — check fee decay before paying for growth.

BOM sketch (payments platform): platform:card_networks → products (credit cards, merchant
acceptance) → elements (authorization processors, fraud-scoring data, issuing banks, merchant
acquirers) → fundamental (interchange regulation, telecom/data networks). The scarce shared
nodes: scoring data, deposit franchises, exchange liquidity.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why (evidence) |
|---|---|---|---|
| Banks | **Residual income**: Value = Book equity + PV((ROE − COE) × book), with ROE fading to COE; equivalently P/B = (ROE−g)/(COE−g) | Dividend discount (payout = smoothed FCFE); P/TBV vs ROTCE | Damodaran's financial-services valuation canon: equity models only, dividends over FCFE; P/B-ROE relation is the sector's spine (book multiples 1-2.5× at mid-teens ROE in his samples) |
| Insurers (P&C) | P/B on normalized combined ratio (5-10-yr average CR); float value (investable assets earned spread) | EV/EBITDA on underwriting earnings ex-cat | Short-tail earnings are weather-noisy; normalized CR is the through-cycle earnings |
| Insurers (life) | **Embedded value / appraisal value**: ANW + PV of in-force profits (VIF), new-business value margin on APE | P/EV dispersion vs cost of equity | Life earnings emerge over decades; EV is the sector's rNPV-analogue (in-force book = pipeline already approved) |
| Asset managers / exchanges / data | Standard FCF DCF + EV/EBITDA (operating businesses, fee revenue grows with AUM/volume) | EV/AUM, revenue yield on AUM | Fee businesses are software-like (net-revenue retention is the metric); balance-sheet risk is minimal |
| Consumer finance / payments | Residual income on equity base + DCF on fee streams; normalize credit losses through cycle (CECL-aware) | P/E on through-cycle earnings | Credit costs are cyclical spikes; spot-year earnings mislead both ways |

Non-negotiables: value equity (never EV), use diluted tangible book where intangibles inflate
book (banks post-M&A), and fade ROE — a bank earning 18% ROE at 2.5× book is priced for
permanence that credit cycles always interrupt.

## 4. Intuition checklist & failure modes
- **Book value is a lagging anchor**: unrealized securities losses (SVB 2023) can make book
  fictional for months — check AOCI and loan marks before trusting P/B.
- Spot ROE at cycle peak (2021 mortgage/brokerage) capitalized forever = the classic trap.
- Deposit franchise quality (noninterest-bearing mix, repricing beta) is the real moat variable;
  two banks at same ROE are different companies.
- Human check: *"Whose balance sheet absorbs the loss when this loan book turns?"* — if the
  answer is "the equity we're valuing," fade ROE hard.

## 5. Alternatives considered
- **EV/EBITDA generic stack**: rejected outright — debt-as-input breaks enterprise bridge.
- **FCFE DCF for banks**: Damodaran's documented preference is smoothed dividends/potential
  dividends over raw FCFE (buybacks + retention noise); residual income preferred for auditability with our book-value data.
- **P/E on spot earnings**: rejected; through-cycle ROE × book is strictly more stable.

## 6. Data sources (free)
SEC 10-K/10-Q (already ingested): equity book, ROE components, segment fees; FRED charge-off &
loan-growth series (already in macro table); FDIC BankFind (public bank-level call reports —
exact BV/ROE inputs); exchange volume disclosures in filings.

## Sources
- Damodaran, *Valuing Financial Service Firms* (Stern): equity models, dividend discount, P/B-ROE relation.
- Damodaran, *Valuation* ch. on financial services (residual income / excess-return model).
- CFI / IB interviews practitioner summaries of residual-income bank valuation.
- Swiss Re / industry embedded-value explainers (ANW + VIF structure).
- Insurance valuation references for P&C combined-ratio normalization (Investopedia/FIG guides).

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Financials sell intermediated trust at scale; equity book × sustainable ROE is
the production function, debt is raw material, EV is meaningless (docs/13 §1/§3). **Recipe
shipped:** `bank` primary `pe` (residual-income cross-check), diagnostics now compute the
ROTCE proxy (NI/equity) and flag `credit_reserve_not_in_value` — ACL/charge-off data is not
in schema, stated not modelled. `insurance` primary `pe_normalized` (median-3y NI =
normalized earnings); NI coefficient of variation > 0.5 fires `ni_volatility` (non-recurring
items / cat noise). `diversified_financial`: `pe → residual_income` (book-driven RI is
legitimate here). `asset_manager`/`exchange_data`/`payments`: `pe` primary, `fcf_yield`+`dcf`
cross-checks; payments flag volume growth via revenue-vs-peer trend (`volume_growth_proxy`
note; transaction volumes not in schema). **Conflict vs docs/13** (banks: residual income
primary): the mission recipe wins for the anchor — live medians (below) support `pe` on a
peer-relative basis while RI remains the cross-check; docs/13's spot-ROE-fade warning is
carried by the `spot_vs_midcycle_ratio` diagnostic.

**Live spot-checks.** Banks are the cleanest sleeve in the book: BAC 1.23, JPM 0.85, GS 1.18,
WFC 1.20, C 0.78, MS 0.83, BNY 0.73, COF 1.32 (median 1.01, n=8). BLK 0.96 / BX 1.05 sane.
Payments are a 2-name reciprocal artifact (V 0.55 vs MA 1.80 — each is the other's only
peer). Insurance: CB 0.53, PGR 0.48 (normalized recipe conservative); BRK-B produces **no
value** — its stored share count is in thousands (941,481 on the cover), so every method is
rejected by the plausibility guard (`insufficient_inputs`, reasons stored). That is a data
gap (share-count units), flagged, not patched per-ticker. IBKR prints residual_income 8.47x
price — book/ROE-fade artifact on a small-book broker; cross-checks visible, grade accordingly.
CME (sole `exchange_data` member) 2.45x on an anecdotal peer set.

**PIT calibration** (n=53): the cleanest monotonic lens in the book — bucket 0 (lowest
fair/price) −6.6% (hit 40%), bucket 4 +29.5% (hit 100%), buckets rising between. Same
caveats as healthcare (mixed horizons, current-state peers).

**Graph.** Qualified financials 3/20 (15%) before and after (no new template; `card_networks`
+ `passive_indexing` already seeded).

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| bank (8) | **Decision-grade** | pe anchor med 1.01, PIT monotonic; credit-reserve gap flagged |
| insurance (3) | Screen-only | Normalized recipe sound; BRK-B data gap, n=2 valued |
| asset_manager (2) | Screen-only | Anchors sane (0.96/1.05), peer n too small to demand more |
| payments (2) | Screen-only | Reciprocal 2-name peer artifact |
| diversified_financial (4) | Screen-only | IBKR/BN gaps; AXP/SCHW anchors usable |
| exchange_data (1) | Not-yet | Single-member archetype |

**D-pass update (2026-12-31).** Peer group `transaction_tolls` (V/MA/CME) replaces the
reciprocal 2-name payments median; Visa's share count now comes from the harvested 10-K
cover (1,724,473,215 Class A shares, `filing_cover_harvest`, >2x-disagreement rule) after
its XBRL share facts proved absent/stale: V 0.94, MA 0.50, CME 0.85 (exchange_data upgraded
not-yet -> screen-only). BRK-B remains honestly unvalued (all share facts 2011-15, in
thousands; sources recorded). PIT rerun (n=53): bucket 0 +2.8% (hit 60%), bucket 4 +30.4%
(hit 100%) — top-end discrimination intact, cheap-end no longer negative. Bank grade
unchanged: decision-grade.
