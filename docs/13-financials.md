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
