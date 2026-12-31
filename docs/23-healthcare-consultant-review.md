# 23 — Healthcare Consultant Review: Decision-Usefulness Audit

Date: 2026-12-28. Perspective: a healthcare investor deciding whether this app's
healthcare output can be acted on today — per archetype, from live stored
outputs (post Phase 4F rebuild), not from design intent. Companion:
docs/11 (recipes), docs/06 (portfolio/backtest), §9 audit addenda there.

## Verdict up front

**Framework: strong. Decision-grade today: weak outside 10 clinical names.**
The app is an excellent microscope on 8 late-clinical biotechs and a generic
multiples screen on the other ~81 healthcare names. An investor who trusted
its headline fair values uniformly would avoid essentially every quality
healthcare compounder in the book (LLY, VRTX, ISRG all screen 50–60%
downside), trust single-method outputs at 0.65 confidence, and receive a
master-portfolio instruction of "100% cash" regardless of sector work.

| Archetype (n) | Decision-grade? | One-line reason |
|---|---|---|
| late_clinical_biotech (8) | **Yes, with caveats** | Promise + MC + auto signals + catalysts; but everything screens overvalued (avg fair/price 0.14) |
| commercial_pharma (34) | **No** | Median-of-methods on compounders; 20/34 flagged pipeline/cliff-blind; launch names broken |
| medical_devices (20) | **No** | Generic multiples only; promised installed-base recipe not built |
| life_science_tools (17) | **Screen only** | Earnings businesses — generic stack adequate, ranges still incoherent |
| diagnostics (6) / CRO (3) / services (1) | **Screen only** | Same; sane outputs (ILMN $209 vs $233) but no moat |

## What a healthcare decision needs — and what the app gives

1. **Is it mispriced?** Clinical names: yes, structurally (rNPV/promise/MC). Commercial/devices: no — median of incompatible methods (docs/11 §1 diagnosed this for LIN/APD in Phase 4D; it is still the live construction).
2. **Binary event risk and timing?** Clinical: yes (catalyst calendar from CT.gov PCDs, automated signals with conflict flags). Commercial: flagged when absent (`pipeline_not_in_value`, 20 names) but not modelled.
3. **Patent-cliff timing?** Only for 9 registered mega-caps (MRK/BMY/PFE 2028, GILD 2033…). VRTX/USK/LLY-class cliff+pipeline economics invisible.
4. **Relative ranking today?** Healthcare sleeve exists (12 holdings) but mixes supply-chain names (ALB/APD/LIN) with pharma; master portfolio is 100% cash (regime P(crash)=99.9%), so sleeve output has no live decision consequence.
5. **Actionable conviction?** Confidence scores do not measure it (see below).

## Brutal findings (live evidence)

**Confidence is not decision-usable.** MRNA and INSM each have exactly one
method (EV/Sales on trailing sales): MRNA fair $29 vs price $251, INSM $30
vs $170 — both at confidence 0.65, because single-method agreement is 1.0 by
construction. VRTX prints confidence 0.72 across a $127–372 range (residual
income says $127 for Vertex). Method count dominates; range width barely
penalises. No investor should size anything off these numbers.

**The generic stack systematically hates compounders.** LLY mid $614 vs
$1,350 price (all methods below price), VRTX $211 vs $525, ISRG $168 vs
$438. Fade-DCF + multiples-median cannot represent durable growth/pricing
power (the H5 rare-disease-premium question from the biotech plan is live
here: either the market structurally overpays for quality healthcare, or the
recipes are wrong — the app asserts the former with high confidence and no
calibration evidence).

**Launch-phase and platform names are broken, not just flagged.** INSM
(Brensocatib launch) valued on trailing EV/Sales; MRNA (platform archetype
misclassified as commercial_pharma; `platform_biotech` and
`early_clinical_biotech` archetypes have **zero members** — the classifier
never assigns them); BNTX and ASND produce *no fair value at all*
(`insufficient_inputs`, confidence 0).

**Clinical coverage is deep but narrow, and one-sided.** 10 names carry the
full promise/MC/stack; signals are now automated with staleness/conflict
flags (genuinely good). But all 8 late-clinical names screen overvalued vs
promise base (SYRE 27×, KYMR 14.7×, RVMD 4.6×) — useful as an avoid/discipline
lens and for relative ranking, useless as a buy list. Peak/signal inputs
remain manual registries (12 programs); ROIV's promise base is negative on
corporate-cost allocation and nobody would act on it.

**Eligibility bottleneck is the graph, not valuation.** Only 14 of ~100
healthcare names pass the graph gate. Portfolio consequences are therefore
driven by graph-extraction coverage. Healthcare sleeve #2 is MDGL (flagged
"not in value") — ranking and valuation-disclosure are telling different
stories about the same names.

**Zero predictive validation.** Backtest was retired (docs/06 amendment);
no calibration of PoS tiers, promise regimes, or sleeve returns against
realised outcomes exists. Every healthcare number is currently an assertion
with varying honesty flags, not evidence.

## What is genuinely good

- Late-clinical stack end-to-end: SOTP rNPV → conditional promise → MC
  distribution → dated auto signals → catalyst calendar → UI panels.
  This is the correct healthcare-native object.
- Honesty infrastructure: `signal_stale`/`signal_conflict`,
  `pipeline_not_in_value`, approved/partner-economics conditioning,
  LOE cliffs on mega-cap pharma, hands-free freshness with deduped storage.
- The framework (archetype recipes, per-drug states, falsifiable H1–H5 in
  docs/11) is the right design — it is execution/coverage/validation that lags.

## Prioritised build plan (from this review)

**P0 — stop the misleading outputs (small, high-value):**
1. Fix confidence: single-method cap (~0.35), range-width penalty that
   actually binds (e.g. ×(1 − (high−low)/mid) clamped), and never print
   >0.6 confidence with <2 methods or a >2.5× range.
2. Replace median-of-methods fair_mid with the archetype's primary recipe
   (multiples/reverse-DCF for compounders; product-level DCF where LOE
   registered); keep other methods as cross-checks, not voters.
3. Repair archetype classification: revenue/pipeline-based detection for
   platform/pre-revenue/launch-phase (MRNA, BNTX, INSM, ASND, SMMT) so the
   right recipe (or an honest "launch curve needed" status) is selected;
   eliminate zero-fair-value black holes via a launch-revenue recipe.

**P1 — extend the clinical microscope to where the money is:**
4. Registry expansion by weight: VRTX (cliff + pipeline), LLY (pipeline
   rNPV adjunct), MRNA (platform option), INSM (launch curve), BMRN/REGN
   (single-product cliffs) — evidence-backed peak/LOE entries, signals
   automation already handles the rest.
5. Calibration study (the missing proof): predicted PoS buckets vs realised
   approvals; promise-regime buckets vs forward 6–12m returns; report Brier
   vs naive. Until this exists, market all healthcare outputs as unvalidated.
6. Graph coverage for healthcare qualification (14% pass rate is a data
   problem masquerading as an investment conclusion).

**P2 — depth:**
7. Device razor/razorblade recipe (installed base × consumables DCF) per
   docs/11 §3; diagnostics payer-erosion term.
8. Catalyst-aware sizing: tie position rationale to next catalyst/PCD and
   signal tier instead of static scores; evaluate sleeve forward paper
   track vs sector benchmark quarterly.

## Build status after P0/P1 pass (2026-12-28)

Shipped in this pass:
- **Confidence repair** (`valuation._confidence`): agreement bonus only with
  ≥2 methods, single-method cap 0.35, >2.5x range cap 0.55. Live: INSM/MRNA/
  ASND 0.65 → 0.28; VRTX 0.72 → 0.55; tight multi-method names still >0.75.
- **Primary-recipe fair_mid** (`primary_methods` in fundamentals.yaml +
  `_primary_mid`): commercial_pharma anchors to P/E → DCF → EV/Sales instead
  of median-of-all. Live: VRTX $211 → $371 (P/E, 1.4x of price rather than
  0.4x), LLY $614 → $1130, INCY $47 (cliff-aware), ISRG DCF $379.
- **Archetype**: SMMT → late_clinical_biotech (hint list corrected);
  `reclassify_sector_archetypes` extended to healthcare + runs every refresh.
- **IFRS filers unblocked**: IFRS tag aliases (revenue/net income/equity/
  cash/assets) + FRED DEXUSEU EUR→USD at period end + companyfacts gate on
  stored facts. ASND/BNTX now have fair values (previously none).
- **Launch lens**: INSM registered (approved Aug-2025 BRINSUPRI, peaks
  $3.7–7B); promise gate no longer excludes registry names on revenue and
  approved leads anchor fair value. Live: INSM promise base $30.4, PTRS 1.0,
  launch now, regime overvalued vs $170 (the model says even a $5-7B peak
  doesn't justify the price — contestable, but now a real calculation).
- **LOE registry**: VRTX Trikafta (2037, 86% of revenue), INCY Jakafi
  (2028, 60%) — flagged=False now for names that were pipeline-blind.
- **Calibration harness** (`src/ii/calibration.py`, `ii signals calibrate`):
  first live run n=1562 final-status programs, Brier 0.095 vs naive 0.179;
  realised approval rate 1.6% vs mean predicted 23% — the base rates are
  optimistic for this population. Caveats: current-state CT.gov statuses
  (not point-in-time), approvals scored via sibling-trial phases.

Still open: master portfolio cash switch, device installed-base recipe
(no consumables data in current schema; DCF-primary + flags for now),
promise-regime forward return validation on stored snapshots.

MRNA/BNTX platform pass (2026-12-29): both remain commercial_pharma (they
have marketed revenue; platform SOTP would exclude it) but now carry the
clinical lens additively — MRNA intismeran promise (Phase-3 positive Aug
2026, peaks $5.6–16.8B all-partners × 0.5 Merck share; base $11.4/share
floor vs $251 price) + mRESVIA approved follower + SOTP peak entry;
BNTX pumitamig promise (50/50 BMS, $8–10B all-partner peaks × 0.5;
base $46.2, fairly valued vs $83). Auto-signals confirm MRNA
(`auto_confirmed`); BNTX auto-evidence is empty (6-K pumitamig releases
don't trip the classifier) so the manual tier stands, checked fresh.

Forward-return validation (`ii signals validate`, first run): PIT generic
valuations at 2024-12-31/2025-06-30/2025-12-31 for healthcare names
(n=240 pairs) vs realised returns to latest price. Gap quintiles
(fair/price): cheapest +43.6% (hit 79%), mid +36.9%, top quintiles +85%/
+72% (hit 94%). Reading: weak-positive discrimination at the extremes,
dominated by a rising-market beta (all buckets positive); the generic gap
is not a clean monotonic predictor. Horizons are mixed (1–2y) and peer
sets are current-state — caveats in `calibration.gap_forward_study`.

Graph freshness closed (2026-12-29): supply-chain graph, chokepoint scores
and qualification were previously recomputed only by interactive CLI runs
(scores stale 17 days at audit). The autonomous refresh chain now has a
weekly `graph` step (due-gated in `status()`): re-seed chain templates →
auto-promote shared (≥2 companies) attachable SEC hypothesis clusters to
published edges (`discover.promote_attachable`, idempotent, hypothesis
trail preserved) → `compute_chain` for all anchors → positions/exposure
downstream in the fundamentals step on fresh scores. Live: chokepoints
recomputed same-day, healthcare qualified 14 → 16 via promoted edges.
Remaining graph gap is edge *discovery* (new-chain candidates stay
human-selected by design) — scores/exposure can no longer go stale.
Extraction itself is now automated weekly for unmapped healthcare
companies using the original deterministic extractors (SEC filing text,
openFDA, USGS); an LLM/Ollama extractor was tested here and rejected
(empty/invalid JSON on real filing text, plus local-model load cost) —
it remains available only as an explicit manual `ii extract` choice.

## Bottom line for the investor persona

Use it today for: avoiding hype-priced clinical names, timing binary events,
cliff awareness on mega-pharma, and forcing honest questions (flags/conflicts).
Do **not** use it today for: buy decisions or sizing in commercial pharma or
devices, any single-method output, or confidence-weighted ranking. The gap
between the two lists is exactly the P0/P1 plan above — build that, then the
healthcare section earns the right to be called decision-grade.

## Non-healthcare decision-grade pass (2026-12-29)

Same audit applied bottom-up to the other ten sleeves (healthcare primaries unchanged;
LLY/VRTX/ISRG anchors verified identical after rebuild). Shipped: generic
`pe_normalized` (median-3y NI × peer-median **normalized** P/E — peers' caps over their own
median-3y NI; spot peer P/E was the structural distortion), `dividend_yield` and
`book_value` methods; `primary_methods` for every non-healthcare archetype in
`config/fundamentals.yaml` (v2.1.0); per-name recipe diagnostics (`sector_recipe`:
spot-vs-midcycle peak/trough flags, SBC drag, capex intensity, NI volatility, inventory
build, ROTCE proxy, and honest `*_not_in_value` gaps for reserve NAV, backlog, credit
reserves, allowed ROE, REIT NAV/rate sensitivity, partner value-share); snapshot fields for
SBC/dividends; per-sector PIT calibration (`ii signals validate --sector <key|all>`,
now with PIT annual history). Classification-mechanism fixes only (17 names via the
existing override registries). Two grounded graph templates added (`mobile_soc`,
`midstream_pipeline`); qualified % per sector in each sector doc.

Headline live results: bank/diversified-utility/electric-utility/machinery anchors are
decision-grade (medians 1.00–1.09, PIT monotonic-or-flat); energy upstream median 1.00
(NAV gap flagged); IT semis/SaaS and internet_platform remain screen-only/not-yet — PIT
bucket-0 returns (+203% IT) prove the normalized recipe screens AI-ramp winners, stated in
docs/12 rather than tuned away. Per-archetype grades: sector docs 12–21 addenda.

## Decision log D1-D9 (2026-12-30)

User decisions on the open-tasks list: **D1** no universe expansion beyond 20/sector —
peer poverty is to be fixed with curated peer groups inside the current universe (granular
archetypes kept; no extra site fragmentation). **D2** NAV price deck: pending lay explanation
(see sector docs 16/18). **D3** deterministic MD&A harvesting approved (backlog etc. — build
queued). **D4** new sources approved (state rate-case orders, REIT supplements, FCC spectrum —
builds queued). **D5** share-count sanity: implemented — cross-source median unit filter +
most-recent sane candidate, source/date recorded in snapshot + valuation inputs; fixes SPG
(2012 thousands artifact), BRK-B remains honestly unvalued (all share facts 2011-15 in
thousands). **D6** satellite operators split into `satellite_operator` archetype (ASTS/GSAT/
ECHO); terrestrial telecom median fair/price recovered 0.56 -> 0.81. **D7** delegated to
evidence: semiconductor normalization window set to 5y (docs/12 §4 prescribes 5-7y; memory
cycles ~4-5y); PIT bucket-0 for IT improved +203% -> +113% (inversion mitigated, not
eliminated; grade stays screen-only). **D8** graph pick: `platform:llm_models` template
(docs/12 §3 sketch, reuses ai_accelerators subtree nodes; seeded+computed). **D9** sequence
agreed: data fixes first, then NAV, then backlog, then rest.

## D-build pass (2026-12-31): data fixes, peer groups, filing harvester, deck

Per D1-D9: no universe expansion (curated `peer_groups` inside the current universe
instead); share-count sanity (D5) plus book-wide stale-share audit (AMZN/AAPL/V repaired
by forced re-ingest; MAX_PLAUSIBLE_SHARES raised 10B -> 100B after GOOGL's 12.3B diluted
shares were being dropped); predecessor-CIK inheritance in SEC ingest (XOM repaired:
successor facts +$149.1B PV-10 harvested); deterministic filing-text harvester
(`ii signals harvest`, 96-company registry: backlog x12, allowed ROE x7, PV-10 x9 after
market-cap plausibility filtering, NOI x1 after scale/plausibility filters, cover shares
x33 with >2x-disagreement substitution for V/STZ); D2 deck registry (`ii signals deck`:
trailing-25y WTI quartile tiers, stationary weights 18/28/25/30%). Live results: valued
275 -> 278 names; GOOGL 6.77x -> 1.54x, AMZN 8.12x -> 1.53x, V 3.45x -> 0.94x, XOM now
valued at 1.05x. Still open, honestly: reserve-volume NAV (deck weights have no volumes
to weight yet), mining SK 1300 NAV, cap-rate REIT NAV, most NOI/ROE/backlog coverage
beyond the harvested names (flags remain until harvested fresh), BN/BRK-B dead-end share
data, graph company-edge attach. Per-sector details in docs 12-21 addenda.
