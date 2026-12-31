# 21 — Communication Services: Breakthroughs, Graphs and Fair Value

Companion to docs/03 and docs/11. Research synthesis, 2026-12-11.

## 1. How this sector makes money

Three different businesses share this label:
- **Connectivity** (telecom/cable): sell access — subscribers × ARPU, with spectrum/network as the scarce asset and capex as the treadmill.
- **Attention platforms** (internet platforms, social, search): sell advertisers access to users — engagement × ad load × price.
- **Content** (media/streaming): rent catalogs and live rights to attention at subscription/ad prices.

The common production function: **users × monetization per user**, defended by network effects,
content libraries, or spectrum scarcity. Financial statements lag the operating metrics
(subscribers, MAU/DAU, ARPU, churn) that actually drive value — practitioners lead with them.

## 2. Identifying breakthroughs

Communication breakthroughs are **distribution technology** shifts:
- Telephone/network switching → mobile cellular generations (each G reset spectrum value).
- Broadband cable/fiber (last-mile monopoly economics).
- Search + auctions (Google): intent monetization.
- Social graphs + mobile feeds (Facebook): attention aggregation.
- Streaming distribution (Netflix model): content unbundled from schedules/carriage.
- Short-video recommendation (TikTok): algorithmic distribution beats follower graphs.
- Generative-AI interfaces/agents (emerging): intent capture moves from search boxes to assistants — the current candidate platform; watch who owns the default surface.

Intuition heuristics: (1) follow **default placement** — whoever owns the home screen/search default taxes the breakthrough; (2) engagement metrics lead revenue by 4-8 quarters (DAU/MAU, watch time, churn cohorts); (3) spectrum auctions and rights renewals are the sector's dated binary events — the calendar is knowable.

BOM sketch (broadband platform): platform:fiber_broadband → premises passed → splicing/enclosures,
ONTs, distribution fiber (glass), conduit, pole/duct access → fundamental: silica glass fiber
(zirconia-doped preforms), copper at edges, power. Shared deep nodes with IT (fiber, optics,
datacenter interconnect) — cross-sector accumulation again.

## 3. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why |
|---|---|---|---|
| Telecom operators | EV/EBITDAaL (lease-adjusted) on through-cycle capex intensity; FCF after maintenance capex as the cash truth | EV/subscriber (postpaid ~€1,000-2,500 control values in mature EU markets; prepaid far lower), EV/home passed (fiber) | EBITDA ignores the capex treadmill; EBITDAaL + post-capex FCF is the practitioner correction |
| Cable/broadband | EV/EBITDAaL + homes-passed NAV; broadband subscriber growth × ARPU−churn cohort model | Residential broadband net adds vs fiber overbuild competition | Passed homes are inventory; penetration + ARPU walk is the DCF |
| Internet platforms (ads/search/social) | DCF on engaged-user × ARPU with ad-load/price decomposition; EV/EBITDA for mature | Revenue per MAU/DAU trends; SBC-adjusted FCF | User metrics lead financials (Pomegra framework); monetization per user is the production function |
| Streaming/media | Subscriber × ARPU cohort DCF with content-amortization discipline; sum-of-parts (studio vs direct-to-consumer) | ARPU by tier (ads vs premium), churn by cohort, content spend ROI (hours viewed per $) | Content spend is capex in costume; cohort churn decides whether growth compounds or leaks |
| Towers/infrastructure REIT-like | Contracted escalator DCF (lease tenor × carrier capex cycle) | EV per tower/site with anchor-tenant churn risk | Toll-road on spectrum scarcity — contract quality is the asset |

Spectrum is the sector's reserve asset (like proved reserves in energy): auction prices per MHz-POP
mark the replacement-cost floor, and renewal dates are the LOE calendar.

## 4. Intuition checklist & failure modes
- **EBITDA before the treadmill**: telecom EBITDA multiples without maintenance capex overvalue by construction.
- Engagement vanity: MAU growth with falling ARPU and rising SBC is dilution, not growth.
- Content arms race: streaming "growth" bought with amortized content at negative cohort ROI.
- Human check: *"If growth stopped tomorrow, what cash does this throw off after keeping the network/content competitive?"* — annuity value vs growth option value, stated separately.

## 5. Alternatives considered
- **Generic EV/Sales for platforms**: rejected — user/ARPU decomposition explains revenue variance better and leads financials by quarters.
- **P/E spot for telecom**: rejected — capex cycles + spectrum payments distort spot earnings; EBITDAaL/FCF-post-capex is the honest denominator.

## 6. Data sources (free)
SEC filings (subscriber/ARPU/churn disclosures in MD&A — harvestable), FCC spectrum auction results
(public), company engagement disclosures (10-K/10-Q), Nielsen/total-market panels (later, paid).

## Sources
- IB interviews telecom valuation (EV/EBITDAaL, EV/subscriber, EV/home-passed bands).
- MBA-training telecom multiples (€1,000-2,500/postpaid sub control values; spectrum per-subscriber marks).
- Pomegra communication-services framework (engagement metrics lead financial statements).
- EuroKD streaming valuation determinants (subscriber/ARPU/churn production function).

## Build status addendum — decision-grade pass (2026-12-29)

**Physics.** Users × monetization per user, defended by spectrum/network/content scarcity;
engagement metrics lead financials by quarters (docs/21 §1/§3).

**Recipe shipped.** `internet_platform`/`media_broadcast`: primary **`pe` → `fcf_yield`**;
ad-cycle flagged via revenue-growth-vs-peer trend (`ad_cycle_not_in_value` — ad-spend cycle
data not in schema). `telecom_carrier`: primary **`midcycle_ebitda`** (avg operating income
+ D&A, ≤5y) EV multiple; capex intensity flag (`heavy_capex_intensity`, capex/revenue > 25%
from facts) and `backlog_not_in_value` (no subscriber/ARPU/backlog series in schema —
docs/21 §6 harvest list unbuilt). **Conflict vs docs/21 §3** (EV/EBITDAaL on through-cycle
capex; user×ARPU DCF for platforms): mission recipes win the anchor; EBITDAaL/ARPU inputs
do not exist in schema and are flagged, not approximated. Note the 2025–26 external context:
hyperscaler capex roughly doubled (GOOGL $91.4B CY25 → ~$180B guided CY26; META $72.2B →
$115–135B guided), compressing FCF while earnings rose — any fcf_yield anchor on 2023–25
FCF is chasing a moving treadmill (Alphabet/Meta Q4-25 releases, Jan–Feb 2026).

**Live spot-checks.** Media is sane (DIS 0.78, NFLX 1.29, pe primary). Telecom median fell
to 0.56 after satellite/cable reclassification polluted the peer set (T 0.41, TMUS 0.37,
VZ 0.46 vs CMCSA 3.23 — peer-median EV/EBITDA now spans satellite pre-profit names and a
cable/media conglomerate). Internet_platform is a 2-name reciprocal artifact: GOOGL prints
fcf_yield 6.77x price, META 0.15x — each is the other's only FCF peer, so the "median" is
the counterparty. Both cross-checks (dcf GOOGL ~$1,008, META ~$392) are stored and sane;
the primary is not decision-usable at n=2. ASTS/TIGO unvalued (no usable facts).

**PIT calibration** (n=26 pairs ≈ 9 tickers × 3 dates): **insufficient history for a lens**
by the harness's own n<25-adjacent rule in spirit — bucket 4 (highest gap) returned −12.9%
(hit 17%), i.e. inverted at the top, but n is too small to grade the recipe on it. Documented
as insufficient, per mission.

**Graph.** Qualified comms 4/12 (33%) before → 4/13 (31%) after (ASTS/GSAT/ECHO/CMCSA in).
`streaming_video` + `fiber_to_home` seeded.

**Verdicts**

| Archetype (n) | Grade | Reason |
|---|---|---|
| media_broadcast (2) | Screen-only | Anchors sane; n=2 |
| telecom_carrier (8) | Screen-only | Polluted peer median (med 0.56); capex/backlog gaps flagged |
| internet_platform (3) | Not-yet | 2-name reciprocal fcf-yield artifact; needs a real peer set (AMZN-class platforms live in retailer) |

**D6 update (2026-12-30):** ASTS/GSAT/ECHO split into `satellite_operator`. Terrestrial
telecom median fair/price recovered 0.56 -> 0.81 (T 0.82, VZ 0.80, TMUS 0.60). Satellite
archetype itself is not-yet (pre-profit, no usable multiples).

**D-pass update (2026-12-31).** `mega_platforms` peer group (GOOGL/META/AMZN) resolves the
2-name reciprocal fcf-yield artifact: GOOGL 1.54x and META 0.74x on `pe` with real peers
(AMZN's own anchor repaired by the share-split re-ingest). Satellite split (D6) and
telecom median 0.81 stand. PIT rerun (n=27): bucket 4 improved to +36.7% (hit 43%, was
-12.9%/17%) — still too small to grade on. Grades: internet_platform not-yet -> screen-only;
telecom_carrier screen-only; media_broadcast screen-only.
