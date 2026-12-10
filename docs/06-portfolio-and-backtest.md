# 06 — Portfolio Construction, Expected Value and Backtesting

## 1. Composite opportunity score

Every eligible company gets four normalized sub-scores (0–1) and a confidence multiplier:

| Sub-score | Meaning | Source |
|---|---|---|
| `V` valuation gap | how far price is below fair value | `05` valuation methods |
| `O` oversubscription | demand > capacity to deliver | `05` scorecard |
| `C` chokepoint | durability / irreplaceability of the node | `03` + `05` |
| `R` regime fit | market + sector state probability | `models/regime` |

```
composite = (V^0.35 × O^0.30 × C^0.20 × R^0.15) × confidence
```

Why a weighted geometric mean:

- a zero in any dimension should not be rescued by strength elsewhere;
- it is monotone and decomposable in logs, so the UI can show each contribution;
- exponents are explicit priors, versioned in the registry.

`V` mapping:

```
gap = (fair_mid - price) / fair_mid          # -1 .. +1
V   = clip((gap + 0.5) / 1.0, 0, 1)          # -50% gap -> 0, +50% gap -> 1
```

For late-clinical rNPV, `fair_mid` is the probability-weighted equity value per share. For
watchlist names, `V` is null and the name is excluded from the portfolio.

`R` mapping: probability that the market and sector are in `growing` or `flat` (not `crashing`),
scaled. A crashing regime does not zero a name; it shrinks the score and triggers the cash switch.

### 1.1 What Phase 4 implements now

The full geometric composite above is still the target. The local Phase 4 build uses a simpler,
transparent additive score so every component can be inspected:

```
composite = 0.40 × valuation_score + 0.30 × graph_score
          + 0.15 × quality_score  + 0.15 × trend_score
          − 10 × active_risk_flags
```

- `valuation_score` is `50 + 50 × clip(gap, −1, +1)`.
- `graph_score` is the company's best chokepoint score (0–100).
- `quality_score` uses margin, FCF and leverage with explicit thresholds.
- `trend_score` uses growth vs peers, FCF trend and margin trend.
- `active_risk_flags` are the explicit observations in `05` §3.7.

The composite is **not** used to rank the "largest gaps to fair value" table. That table is
graph-gated first and then sorted by gap. The composite is a separate ranking/portfolio input and
still needs an out-of-sample test before it can size positions.

### 1.2 Graph gate before valuation

No company enters the candidate pool without a published supply-chain edge to a dependency node
that passes:

```
chokepoint_score >= 20  OR  dependency_max >= 0.5
```

The gate exists because a valuation gap in a company with no verified chain position is just a
cheap multiple, not evidence of an oversubscribed bottleneck. Unmapped companies stay visible in
the dashboard with the reason; they are not silently dropped.

## 2. Expected value

For each holding, define three scenarios:

| Scenario | Probability | Target price | Basis |
|---|---|---|---|
| Bear | `p_bear` | `fair_low × 0.8` or downside case | thesis breaks, delay, competition |
| Base | `p_base` | `fair_mid` | base-case valuation |
| Bull | `p_bull` | `fair_high` or catalyst case | upside case |

```
E[return] = Σ p_i × (target_i / price - 1) - cost_bps/10000
```

Probabilities come from:

- market/sector regime probabilities;
- valuation gap (larger gap → higher bull probability, capped);
- binary event PoS for late-clinical names;
- analyst review, stored as a versioned input.

The UI shows `E[return]`, the scenario table, and the assumptions. No single "target price"
without a range.

## 3. Entry and exit

- **Entry**: price ≤ `fair_low` (margin of safety) or `E[return]` above a threshold (e.g., 15%
  annualized) with `O` and `C` above their medians.
- **Exit**: price ≥ `fair_mid` (base case realised), thesis break (edge removed, approval failed,
  patent lost), regime crash, or a better opportunity displacing it.
- **Stop-loss**: not a price stop; a thesis stop. A temporary drawdown is not a sell signal for a
  3–12 month horizon. A hard risk limit applies at the portfolio level.
- **Time stop**: if the catalyst/thesis has not progressed in 12 months, review.

## 4. Portfolio construction

### 4.1 Eligibility

A name enters the candidate pool only if:

- archetype is allowed (`05`);
- liquidity: 20-day ADV > $2M, price > $3, market cap > $300M (configurable);
- data confidence ≥ 0.6;
- no stale critical data (prices, latest filing);
- no going-concern / bankruptcy / delisting flag;
- valuation is defined (not watchlist-only).

### 4.2 Selection and weights

- Rank by `composite`.
- Take the top 10–20 names.
- Weight proportional to `composite`, then apply caps:
  - max single name 8%;
  - max late-clinical single name 3%;
  - max clinical sleeve 10%;
  - max sub-industry 25%;
  - max healthcare vertical 100% (single-vertical launch).
- Normalize; residual is cash.
- Minimum position 1%; if a name would be below 1%, drop it rather than hold a dust position.

### 4.3 Cash switch

```
cash_weight = clamp((P_crash - 0.35) / 0.35, 0, 1) × max_cash
```

- `P_crash` = market HMM probability of the crashing state.
- `max_cash` = 100% at launch; later a strategic asset allocation can cap it.
- Cash proxy: T-bill ETF (BIL/SGOV) or a money-market rate, not idle cash.
- The switch is gradual, not binary, to avoid whipsaw.
- Sector crash probability can raise cash further for that sub-industry, but only via the sector
  weight cap, not a second cash bucket.

### 4.4 Rebalance

- Monthly, first trading day after the data refresh.
- Buffer: do not trade a name if the weight change is < 1 percentage point, unless it is being
  removed for a thesis break.
- Turnover target: < 30% per month. Report actual.
- Costs: 5 bps commission + 10 bps slippage (configurable by market cap bucket).
- No leverage, no shorts at launch.

### 4.5 Risk limits

| Limit | Value |
|---|---|
| Max single name | 8% |
| Max late-clinical name | 3% |
| Max clinical sleeve | 10% |
| Max sub-industry | 25% |
| Max cash | 100% |
| Min cash | 0% |
| Max turnover / month | 30% target |
| Max drawdown alert | 15% (review, not auto-liquidate) |

## 5. Backtest protocol

### 5.1 Point-in-time data

- Universe reconstructed from SEC filings and listing/delisting dates. Do not use the current
  900-name CSV for historical returns.
- Fundamentals: `filed_at <= T`; never `period_end <= T`.
- Prices: close at T, execute at next open; adjusted for splits/dividends.
- FDA/trials/patents: announcement date, not registry update date.
- Graph edges: only edges whose evidence was published before T.
- Delisted names: include delisting returns (often negative); do not silently drop.

### 5.2 Rebalance and execution

- Monthly signal date = last trading day of the month.
- Execute at next open with costs and slippage.
- Hold until the next rebalance or a thesis-break event.
- Corporate actions handled by adjusted prices; cash dividends included in total return.

### 5.3 Windows

| Window | Use |
|---|---|
| 2010–2018 | train / design |
| 2019–2025 | out-of-sample test |
| 2007–2009, 2020, 2022 | stress/regime checks (if data coverage allows) |

Walk-forward: expanding or rolling 5-year train, 1-year test, step 1 year. No parameter is tuned
on the test window.

### 5.4 Metrics

- CAGR, excess CAGR vs SPY/QQQ/60-40.
- Sharpe, Sortino, max drawdown, Calmar.
- Hit rate (positive 3/6/12-month returns), average win/loss.
- Calibration: predicted probability vs realised frequency (reliability curve, Brier score).
- Turnover, cost drag, capacity.
- Alpha/beta vs benchmark.
- Performance by regime (growing/flat/crashing) and by archetype.
- Coverage: % of the universe with valid data each month.

### 5.5 Bias checks (must pass)

| Bias | Test |
|---|---|
| Survivorship | run with delisted names included; compare |
| Look-ahead | as-of join audit; try to fetch a fact filed after T and assert failure |
| Restatement | use the latest amendment known at T, not the final restated value |
| Point-in-time universe | reconstruct membership monthly |
| Selection | include names that later went bankrupt |
| Transaction costs | run 0 / 10 / 25 bps sensitivity |
| Overfitting | number of parameters << number of independent observations; walk-forward only |

### 5.6 Reporting

The backtest report contains: config hash, data snapshot ids, code SHA, registry version, monthly
returns, holdings history, metrics table, bias-check results, and a plain-language "what would
make this fail" section.

## 6. Track record and paper trading

The public product ships a **model portfolio**, clearly labelled as a model/paper portfolio, not
advice and not a live fund.

At inception:

- freeze the methodology version;
- publish holdings, weights, cash, entry prices, fair-value ranges, EV, rationale, evidence links;
- hash the snapshot and store it immutably.

Monthly:

- publish the rebalance (or "no change") with reasons;
- mark to market;
- update performance vs SPY/QQQ/60-40, hit rate, drawdown;
- keep a changelog of thesis breaks and mistakes.

Honesty rules:

- never backfill a call;
- never delete a failed call;
- show the full history, including underperformance;
- label data delays and stale periods;
- include the "not investment advice" disclaimer.

Marketing can start when the portfolio exists and the track record page is live. The first
3 months should be labelled "paper portfolio" even if the model is fully live.

## 7. Monthly operating ritual

1. Data refresh completes; freshness gate passes.
2. Graph diff review: new/removed edges, chokepoint changes.
3. Score run; review top/bottom movers and any name with a confidence drop.
4. Portfolio construction; review caps and cash.
5. Human sign-off on any name affected by an unvalidated LLM edge.
6. Publish; snapshot; changelog.
7. Post-mortem on last month's calls; log mistakes.

## 8. Definition of done for the portfolio phase

- Backtest passes all bias checks.
- Out-of-sample metrics are reported honestly, including failures.
- Every holding has a valuation range, EV, evidence chain and thesis-break condition.
- Cash switch behaves sensibly in 2020 and 2022 stress windows.
- The public portfolio page and track record are live.
- A reader can click any number and reach the source.

## 8. What Phase 6 implements now (first cut, 2026-12-10)

> **Amendment (2026-12-10, user decision): backtesting is retired from the product surface.**
> This strategy is forward-looking valuation (docs/11): the portfolio page now shows the live
> snapshot plus a catalyst calendar (ClinicalTrials.gov primary completions). Backtest run #1/#2
> numbers below remain as plumbing history only; `/api/backtest` and `ii portfolio backtest`
> were removed. The simulation engine stays in `portfolio.py` dormant (unit-tested).

Registry: `config/portfolio.yaml` v1.0.0. Everything below is stamped with that version.

- **Composite**: geometric `(V^0.35 × O^0.30 × C^0.20 × R^0.15) × confidence` (section 1). `C`
  uses `max(best_chokepoint/100, 0.30 × best_dependency)` because names qualified via dependency
  on downstream product nodes structurally score 0 raw chokepoint — missing evidence, not
  measured durability. The Phase 4 additive composite remains a display/screen device only.
- **Scenario EV**: bear = `fair_low × 0.8`, base = `fair_mid`, bull = `fair_high`;
  `p_bear` = clamped market crash probability, `p_bull` = clamped growing-state probability
  scaled by the valuation gap, base takes the remainder (floored, renormalised). Net of 15 bps.
- **Eligibility**: graph gate + fair value + confidence ≥ 0.50 (deviation from §4.1's 0.6 while
  the qualified pool is 5 names and confidence is formula-capped at 0.9) + price/market-cap/ADV
  liquidity + archetype allowlist + oversubscription score present. Every exclusion keeps its
  reason on the portfolio page.
- **Entry**: price ≤ `fair_low`, or net EV ≥ 15% with O and C at/above eligible-pool medians.
- **Caps**: max single name 8%, max archetype 25%, min position 1% (dropped, not dust-held),
  top 15 by composite, weights pro-rata to composite with iterative cap redistribution.
  Residual is cash. With only 5 graph-qualified names the caps bind hard: maximum invested is
  40% even before the cash switch.
- **Cash switch**: `clamp((P_crash − 0.35)/0.35, 0, 1) × 100%`, `P_crash` = market HMM
  probability of crashing. Cash earns the 4.2% risk-free prior (T-bill proxy) in simulation.
- **Live snapshot** (`ii portfolio build`, persisted in `portfolio_snapshot` +
  `portfolio_holding`): 2026-12-10 is 100% cash — market `prob_crashing ≈ 1.0` engages the full
  switch, APD/BWXT/LIN/LLY fail confidence (<0.50), RVMD has no fair value (late-clinical), and
  DGX/GEHC/ICLR/MRK/TMO/WST fail entry (fair_mid below price except DGX, whose EV is dragged
  negative by the clamped bear probability in a crashing regime). The page shows each reason;
  nothing disappears silently. `shadow_holdings` records what full investment *would* hold when
  entry passes but the cash switch blocks it (empty today: entry itself binds first).
- **Backtest run #2** (2026-12-10, on the Phase 3b/3c graph: 11 qualified names incl. RVMD, WST,
  TMO via supplier edges): **+36.6% total (CAGR 4.7%) vs SPY +150.2% (excess −9.7%/yr), Sharpe
  0.12, max drawdown −0.7%, hit rate 95%, average cash 97.6%** (cost sensitivity final values:
  0 bps 1.368 / 15 bps 1.366 / 25 bps 1.364). The entry rule almost never triggers historically
  either, because `fair_low` is the *minimum* accepted method (often an intrinsic value 50%+
  below price) and the EV path is dragged by bear haircut + crash probabilities. This is a
  documented calibration question for the user (docs/09): entry discipline as specified in §3
  is extremely strict with min-method ranges; loosening it is a methodology decision, not a
  tuning knob to flatter the backtest.
- **Backtest run #1** (2020-01 → 2026-12, 83 monthly signals, starter 5-name graph):
  point-in-time fundamentals (`filed_at ≤ T`), next-open execution at adjusted open, 15 bps on
  traded notional, T-bill accrual on cash. Results: **+41.0% total (CAGR 5.2%) vs SPY +150.2%
  (excess CAGR −9.2%/yr), Sharpe 0.10, max drawdown −3.8%, monthly hit rate 78%, average cash
  92.4%**. Cost sensitivity final values: 0 bps 1.414 / 15 bps 1.410 / 25 bps 1.406 — costs are
  not the problem; the tiny qualified pool × tight caps is. 2020 (+3.3%) and 2022 (+5.6%) behave
  sensibly only because the portfolio was mostly cash.
- **Bias checks** are stored on the run and shown on `/portfolio`: look-ahead PASS (0 price-date
  violations), restatement PASS, transaction costs PASS, overfitting PASS (fixed registry, no
  tuning), **survivorship FAIL** (current universe, no delisted names), graph/peer/regime
  point-in-time PARTIAL (current graph and peer sets; regime via a disclosed drawdown proxy,
  not refit HMMs — HMM snapshots retain only the latest row).

Honest reading: Phase 6 plumbing works end-to-end (signal → caps → cash → execution → metrics),
but the strategy cannot demonstrate edge until (1) the graph widens beyond 5 qualified names,
(2) HMM probabilities are persisted historically, and (3) the universe gains delisted names.
Do not tune caps/entry to flatter the backtest; widen the qualified pool instead.
