# 20 — Utilities: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Regulated utilities are **allowed-return machines**: spend capex, add it to rate base, earn the
regulator-approved ROE on the equity slice of that base, repeat. Earnings ≈ rate base × equity
ratio × allowed ROE — that identity, not sales growth, is the production function. Capital
deployment plans (rate-base growth ~6-10%/yr for electric distribution/transmission buildouts)
are therefore the growth algorithm, and regulatory quality (constructive commissions, CWIP,
riders) is the moat variable. Merchant generators are a different business (commodity spread on
fuel vs power price) sharing the sector label.

## 2. Identifying breakthroughs

Utility breakthroughs are **generation and grid technologies** that reset rate-base economics:
- AC electrification + central stations (1880s-1920s): the original platform — scale generation + wires.
- Combined-cycle gas turbines (1990s-2000s): efficient firm power from cheap gas.
- Wind/solar cost curves + tax-equity financing (2010s): capex machines with subsidy engineering.
- Lithium-ion storage at grid scale (2020s): time-shifting electrons; arbitrage + capacity value.
- Advanced transmission (HVDC overlays, reconductoring): moving renewable energy to load.
- Small modular reactors / geothermal firm power (emerging): decarbonized baseload claims — option value until cost curves prove.
- Virtual power plants / DER aggregation software: grid-edge orchestration as a platform layer.

Intuition heuristics: (1) follow the **rate-case calendar** — allowed ROE decisions and CWIP
treatment move value more than weather; (2) interconnection queues are the new scarcity (data-center
load growth is repricing wires assets); (3) a breakthrough that lowers generation cost but strands
rate base creates regulatory lag risk — winners are those whose capex the commission puts *in* base fast.

BOM sketch (grid-storage platform): platform:grid_scale_storage → battery plants → cells
(lithium carbonate/hydroxide), inverters/PCS, transformers, interconnects → fundamental: lithium,
graphite, copper, power electronics (silicon carbide). Shared nodes with EV/battery materials.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Regulated utilities (electric/gas/water) | **Rate-base build DDM**: EPS_t ≈ rate_base × equity% × allowed ROE grown by capex plan; dividend discount (Gordon) once steady-state | P/E premium justified by rate-base growth at allowed ROE inside ~9-10% band; EV/rate-base multiples | Practitioner canon: regulated equity earnings = rate base × equity ratio × allowed ROE; DDM is theoretically apt (payout ≈ earnings capacity) |
| Merchant generators / IPPs | Asset/contract DCF: contracted cash flows explicit, merchant tail at conservative power prices | EV/MW by technology scarcity (firm vs intermittent) | Contract cover is the credit; merchant tails must not be capitalized at spot spark spreads |
| Yieldcos / renewables platforms | DCF on contracted PPAs per project + development pipeline at stage haircuts | AFFO yield (payout coverage) | Contracted cash flows are bond-like; development pipeline is the option (healthcare-style stage gating) |
| Water utilities | Same regulated build, slower growth, longer asset lives | Rate-case jurisdiction quality | Municipal water scarcity + consolidation drilling (small systems acquired into rate base) |

Regulatory alpha is quantifiable: constructive jurisdiction (timely cases, CWIP, forward test
years) is worth 50-150bps of earned-vs-allowed ROE gap — model earned ROE, not allowed ROE,
and haircut jurisdictions with lag. The sector's current repricing (datacenter load growth +
grid capex supercycle) flows through exactly this identity: more rate base at allowed returns.

## 4. Intuition checklist & failure modes
- **Bond-proxy trap inverted**: utilities at premium P/E on 9-10% allowed ROE with 6%+ rate-base growth are growth stocks in utility clothing; valuing them as bonds misses the capex algorithm — and vice versa when growth is regulated away.
- Earned-vs-allowed gap: commissions claw back over-earnings; check rider/CWIP mechanisms.
- Fuel/hedging mismatches (merchant tails, unhedged gas) hiding in "regulated" labels post-M&A.
- Human check: *"Does the commission let them earn this, and how fast does cash follow spend?"* — if not, rate base is a receivable from politics, price it like one.

## 5. Alternatives considered
- **EV/EBITDA generic**: rejected as primary (capital structure is regulatory, not market-chosen; EBITDA ignores rate-base funding needs).
- **Spot P/E screens**: rejected; P/E is output of the build (rate-base growth × allowed ROE), not input.

## 6. Data sources (free)
Rate-case orders & allowed ROE (state commission public filings), 10-K rate-base/capex plans
(our SEC pipeline), EIA-861 utility data (free), FERC Form 1 (transmission), interconnection
queues (grid operators' public postings).

## Sources
- Selborne Research regulated-utility guides (EPS build identity; ~9-10% allowed ROE band; P/E premium mechanics).
- IB Atlas utility valuation (DDM/Gordon as sector standard).
- Pomegra utility framework (rate-base growth × allowed ROE earnings build; CWIP/rider regulatory quality).

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Allowed-return machines: earnings ≈ rate base × equity ratio × allowed ROE;
capex plans are the growth algorithm, regulatory quality is the moat (docs/20 §1/§3).

**Recipe shipped.** `diversified_utility` (and electric/gas/water analogues): primary **`pe`**,
new **`dividend_yield`** method (dividends_paid fact vs peer median yield) as cross-check,
`residual_income` behind it. Per-name flag `allowed_roe_not_in_value`: allowed-ROE/rate-case
data is not in schema (state commission orders are the docs/20 source; unbuilt), so
regulatory risk is stated, not modelled. **Conflict vs docs/20 §3** (rate-base-build DDM
primary; spot P/E "rejected"): the mission recipe wins the anchor — no rate-base series
exists in schema to build the DDM from; P/E + dividend yield is the computable subset, and
the gap is flagged on every name.

**Live spot-checks.** Diversified median 1.00 (n=9: DUK 1.04, ED 1.00, EXC 1.33, AEE 0.98,
PEG 1.03, XEL 0.98; SRE 0.41 trough-ratio 0.40 flag). Electric median 1.09 (AEP 1.43, CEG
0.68, D 1.09, SO 0.81). These are the tightest anchors in the non-healthcare book. OKE/TRGP
left the sleeve (midstream reclassification) — utilities are purer now than at audit start.

**PIT calibration** (n=54): flat-positive — bucket 0 +6.5% (hit 60%), buckets 1–4 +5% to
+14% (hit 69–93%). No inversion, no discrimination either: a bond-proxy sector in a
risk-on window. Levels trustworthy, ranking weak.

**Graph.** Qualified utilities 1/20 (5%) before → 1/18 (6%) after midstream names left.
`grid_scale_storage` + `hvdc_transmission` seeded; company attach edges remain the bottleneck.

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| diversified_utility (9) | **Decision-grade** | pe med 1.00 tight; dividend cross-check; ROE gap flagged |
| electric_utility (7) | **Decision-grade** | pe med 1.09; same caveats |
| gas_utility (1) | Screen-only | ATO only after CQP → midstream |
| water_utility (0) | Not-yet | No members in book |

**D-pass update (2026-12-31).** Allowed ROE harvested from 10-K text for 7 utilities
(AEE 10.04%, AEP 9.76%, DUK 9.8%, ETR 9.28%, ATO 9.25%, EXC 9.01%, SRE 7.04% — median of
jurisdictional values stated in filings, evidence sentences stored); the
`allowed_roe_not_in_value` flag clears for those names while fresh, and remains for the
rest (D/ED/SO/NEE/CEG/VST/WEC/XEL/PEG/PCG phrasing varies). Diversified/electric stay
decision-grade, now with filed ROE context on part of the sleeve.
