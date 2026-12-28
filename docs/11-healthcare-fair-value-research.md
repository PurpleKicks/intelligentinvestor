# 11 — Healthcare-Specific Fair Value: Research and Proposal

Status: **implemented as Phase 4D (2026-12-10, user-approved decisions 1-5)**. Shipped:
ClinicalTrials.gov pipeline ingest (`ii ingest trials`, 139 programs, migration 012),
rNPV engine (`src/ii/rnpv.py`, BIO oncology base rates unadjusted), manual peak-sales
registry (`config/peak_sales.yaml`, 8 late-clinical tickers + NCT-pinned RVMD indications),
LOE cliffs in fade/reverse DCF (`config/loe.yaml`, 9 tickers), backtest retired from the
product surface (UI/API/CLI removed; engine dormant). Live outputs: RVMD SOTP $9.61/share
vs price $184.30 (failure $6.8, success $13.9, base PTRS 44%, price-implied 24.9x success
value at registry peaks — conservative US lead-indication peaks, platform follow-ons
excluded, so read the gap as assumption divergence, not a target). 95/98 names now valued.
Question it answers: generic valuation (peer multiples, fade DCF, EPV, residual income) is
demonstrably the wrong recipe for most of healthcare. What do practitioners and evidence
actually use, per archetype, and what would we need to implement it from free data?

## 1. Why generic methods fail here — evidence from our own book

- **RVMD (Revolution Medicines)** trades at $184 (~$39.9B market cap in our snapshot) after
  daraxonrasib (RMC-6236) data. Our generic stack outputs *no fair value at all*: late-clinical
  archetype is gated out of multiples, DCF/EPV/RI need earnings it doesn't have. The stock's
  +100%-style moves are driven by exactly the thing the models cannot see: clinical probability
  revisions and peak-sales expectations for a Phase 3 asset.
- **LIN/APD**: intrinsic methods (EPV/DCF at ~8-9% WACC) say ~$100-140 vs prices of $314/$522,
  while peer multiples (each other) say roughly market. The market is pricing growth/quality
  the no/low-growth intrinsic stack structurally misses; min/median/max across incompatible
  methods produces ranges so wide (LIN $136-$434) that "fair value" stops meaning anything.
- **Entry rule rarely triggers** (docs/06 §8): `fair_low` = minimum accepted method, which for
  high-multiple names is almost always a depressed intrinsic value. The rule keys off the most
  pessimistic method, not a percentile of value.
- Structural fact of the sector: most value creation is **binary clinical/regulatory events**
  (Phase 2 proof-of-concept, Phase 3 readout, FDA approval, label expansion, payer coverage),
  not steady earnings growth. User's phrase is correct: firms perform after trials/approvals;
  almost none "make profits like other sectors" until launched and scaled.

Conclusion: backtesting a point-in-time multiple/DCF portfolio cannot validate this strategy
(user's point, accepted). The forward-looking object is: *value today per program, value on
success, value on failure, and the probability the price implies* — compared against evidence-based
base rates. That is an rNPV (risk-adjusted NPV) sum-of-the-parts machine.

## 2. Evidence base

### 2.1 Base rates of clinical success (BIO / Informa / QLS, 2011-2020, ~9,700 programs)

| Transition | Overall | Oncology |
|---|---|---|
| Phase 1 → 2 | 52% | ~49-58% |
| Phase 2 → 3 | 29% | 25-33% |
| Phase 3 → filing | 58% | 36-48% |
| Filing → approval | 91% | ~90-92% |
| **Likelihood of approval from Phase 1** | **7.9%** | **5.3%** |
| **LOA from Phase 2** | **15.1%** | **10.8%** |
| **LOA from Phase 3** | **52.4%** | **43.9%** |

Sources: BIO/Informa/QLS "Clinical Development Success Rates 2011-2020" (go.bio.org);
Wong et al., *Biostatistics* 2019 (PMC6409418, Informa Trialtrove/Pharmaprojects, 186k trials);
Schuhmacher et al. 2022 (*Nat Rev Drug Discov*) ranges via Lumanity 2023 oncology review.
Therapeutic-area spread is wide (haematology LOA ≈3× average; oncology lowest) — area-specific
rates exist in the BIO report and should be used where available, with the adjustment stated.

### 2.2 How practitioners actually value biotech (L3VLUP practitioner guide, ex-Citi/Rothschild)

- **rNPV is the de facto standard** (WIPO IP-valuation guide for biotech agrees): value each
  program as a DCF whose cash flows are weighted by stage-gated probabilities.
- **Risk counted once**: current-stage spend at weight 1.0 (it's being paid regardless); later
  trials at the probability of reaching them; revenue at full PTRS (probability of approval).
  Never also raise the discount rate for trial risk — discount at cost of equity (~12% for
  development-stage in the guide's workbook; Damodaran Jan-2026 US data: 496 biotech firms'
  average cost of equity 9.01%, beta 1.14 — large profitable firms pull the average down).
- **Launch curve, not growth rate**: revenue = addressable patients × diagnosed/treated share ×
  peak penetration (ramped over 3-5 yrs) × net price (gross-to-net commonly 20-50% in US).
  Peak sales must reconcile bottom-up or it doesn't count.
- **SOTP bridge**: Σ rNPV(programs) − PV(corporate costs) + net cash, ÷ diluted shares.
  State cash runway beside the value; a pre-revenue firm will raise — flag dilution overhang
  instead of hiding it in share count.
- **Readout two-values**: success value vs failure value (floored ~net cash), and the
  **implied probability** the price embeds. That gap — implied vs base-rate-adjusted — *is*
  the investment argument. This is the output our system should produce per catalyst.
- Common failure modes listed there match ours: gross used as net price; LOE ignored/late;
  revenue grown by % instead of built from patients; later costs unweighted; corporate costs
  omitted; basic instead of diluted shares; runway never mentioned.

### 2.3 Event economics: what trials/approvals do to prices

- Large-pharma event study (PLOS ONE 2013, 24 companies): median cumulative abnormal return on
  announcement day only +0.8% — diversified firms barely move.
- Oncology Phase 3 readouts (2025 study): ~+5% average day-1 abnormal return, ~5-6% 3-day CAR.
- Single-asset/small-cap biotech: binary outcomes routinely ±50-100%+ (the RVMD pattern) —
  the event-study mean hides the variance that matters. A 2023 *Scientific Reports* ML study
  (5,436 announcements, 681 companies, 2018-2022) confirms clinical announcements are the
  dominant predictable/priceable news class in the sector.
- Implication for us: value gaps open at **readouts/approvals/label expansions**, and close
  as the market reprices probability. A forward catalyst calendar + implied-PoS output is the
  correct product surface; a historical backtest of multiples is not evidence either way.

### 2.4 Exclusivity and the cliff (why commercial-pharma DCF needs product-level LOE)

- Regulatory exclusivity (US): 5 yrs new chemical entity, 7 yrs orphan, 12 yrs biologic
  reference-product exclusivity, plus patent term — the protectable window is computable per product.
- IQVIA *Economics after Exclusivity*: small molecules lose ~70-90% of branded sales within
  12-24 months of multi-generic entry (prices fall toward ~10% of brand); average ~47% volume
  loss in year 1 in multi-source studies. Biologics erode slower (20-40% price discounts,
  slower share shift) — Humira still lost ~60% of net sales post-biosimilars (IQVIA 2025).
- IQVIA (Feb 2025): 118 US biologics / ~$234B sales face LOE 2025-2034. Product-level patent
  cliffs are a *dated, knowable* cash-flow event — exactly what a generic fade-DCF smooths away.

### 2.5 RVMD / daraxonrasib as the worked example (illustrative, external estimates)

- Bottom-up public estimate (2L PDAC post-chemo only): ~10,746 US addressable patients ×
  37-70% penetration ≈ $476-903M peak at plausible net prices (Substack bottom-up build, 2025).
- Sell-side/press peak-sales claims: >$1B for daraxonrasib; multi-indication (1L PDAC, NSCLC,
  CRC, combos with elironrasib/zoldonrasib) claims run to $10B global in bull cases.
- Our snapshot: price $184.30, market cap ~$39.9B, cash ~$616M, burn ~$1.43B/yr → runway
  <1 yr at current spend (financing overhang is first-order and generic models ignore it).
- rNPV framing: Phase 3 oncology LOA base rate 43.9%; unrisked value of a multi-indication
  RAS franchise at $3B peak / ~10 protected years / 12% discount is order $8-12B; risked at
  ~44% ≈ $3.5-5B for the lead indication set alone — still far below $39.9B market cap, which
  therefore embeds multiple indications, combinations, follow-on RAS assets *and* a PoS well
  above base rate after positive survival data. **The tradeable output is that implied-PoS
  gap, company by company — not a point fair value.** Generic stack output for RVMD today: none.

## 3. Recipes per archetype (proposal)

| Archetype (count) | Fair-value recipe | Why / evidence |
|---|---|---|
| late_clinical_biotech (8) + platform biotech (RVMD-class) | **SOTP rNPV**: per-program launch curve × stage-gated PoS (BIO rates, oncology-adjusted), costs weighted by reach-probability, LOE year + erosion, 11-13% cost of equity, −PV corporate costs, +net cash ÷ diluted shares. Output: value today, success/failure values, implied PoS, runway. | §2.1-2.3. Multiples/DCF/EPV structurally output nothing or nonsense pre-revenue. |
| commercial_pharma (34) | **Product-level DCF with LOE cliffs** (revenue by product from segment disclosures, erosion curves §2.4) + **pipeline rNPV** for late-stage assets + multiples cross-check for the marketed base. | Generic fade-DCF without cliffs overvalues pre-cliff names and misses pipeline entirely. |
| Newly approved / launch phase (subset of above) | **Launch-curve method**: epidemiology funnel → penetration ramp (analogues) × net price; pre-bookings/early uptake (TRx, channel checks from filings/PR) update penetration. | §2.2 launch curve; approval is not peak sales. |
| medical_devices (20) | Installed base × utilization × consumables pull-through DCF when consumables dominate; EV/EBITDA + fade DCF otherwise. Reimbursement (CPT/DRG payment) as moat variable. | Razor/razorblade economics (e.g. ISRG procedures × instruments) — generic multiples miss mix shift. |
| diagnostics (6) | EBITDA multiples + DCF on volume × price/test with payer-price erosion (PAMA-style cuts); recurring-revenue quality. | Profitable, recurring; generic works *with* price-erosion term. |
| life_science_tools (17), upstream_supplier (4), cro (3), distributor (5), services (1) | **Keep current stack** (multiples + fade DCF + EPV/RI), refined: CRO book-to-bill/backlog conversion; CDMO capacity pre-bookings as forward-revenue evidence; distributor thin-margin FCF-yield emphasis. | These are profitable, earnings-backed businesses; generic methods are adequate here (and failures like LIN's intrinsic-vs-multiple spread argue for weighting multiples higher, see §4). |

Cross-cutting outputs for every name (forward-looking, replaces backtest emphasis):
1. **Catalyst calendar**: next readouts (CT.gov primary completion), PDUFA/action dates, label-expansion trials.
2. **Implied probability**: price-implied PoS vs base-rate PoS per lead program (RVMD-style gap).
3. **Runway/financing flag**: cash vs burn to next catalyst; dilutive-raise overhang.
4. **LOE clock** per major product (commercial names).

## 4. What changes in the current stack

- Valuation v3: method set becomes **archetype-recipe-driven** (recipe id + version stored per
  company, like peer_set currently). rNPV/L launch-curve outputs join `company_valuation`
  metrics (per-program table, not just a range).
- Range construction: replace min/median/max across heterogeneous methods with **recipe-native
  ranges** (bear/base/bull scenarios already exist in Phase 6 EV; align: bear = failure/low-PoS,
  base = rNPV/median recipe, bull = success/peak case). This also fixes the entry-rule
  calibration problem at the root instead of by exception.
- Portfolio: backtest demoted to plumbing check (per user direction). Forward snapshot gains
  catalyst/implied-PoS columns; eligibility unchanged (graph gate + confidence).
- Oversubscription/graph work unchanged — it now feeds *which programs/elements matter*, while
  rNPV supplies *what they're worth*.

## 5. Data build plan (all free/public sources)

| Need | Source | Status |
|---|---|---|
| Pipeline by company (phase, indication, enrollment, readout dates) | ClinicalTrials.gov API v2 (keyless; verified reachable; sponsor-name → company mapping via SEC CIK cross-ref) | new ingest |
| Approvals, labels, exclusivity | openFDA Drugs@FDA + DailyMed (label indications); FDA Orange Book / Purple Book patents | new ingest (partial via openFDA extractor exists for labels) |
| Product revenue by segment (for LOE DCF) | SEC filings segment facts already in `fact` table; extend `company_fundamental` curation to segment revenue tags | extension of existing pipeline |
| Epidemiology (patients, prevalence) | CDC WONDER / SEER (cancer incidence), CDC chronic-disease prevalence — curated registry per indication, evidence-linked | manual registry v1 for top indications |
| Net price assumptions | Label WAC where public + gross-to-net registry by class (20-50% bands), analogue launches | registry v1, stated per program |
| Peak penetration / launch ramp | Analogue products (same class launches), registry with source | manual v1 |
| PoS base rates | BIO/Informa/QLS 2011-2020 (§2.1), oncology-adjusted; adjustment policy: start unadjusted, output implied-vs-base gap | config registry |
| Milestones (PDUFA dates, readout PRs) | Company press releases via SEC 8-K exhibits (already ingested filings) + manual registry for covered names | v1 manual for 11 qualified + late-clinical set |

## 6. Decisions requested

1. **Approve rNPV-first build order**: (i) CT.gov pipeline ingest + program table, (ii) rNPV
   engine + SOTP for late_clinical/platform (8 names incl. RVMD), (iii) catalyst calendar +
   implied-PoS output, (iv) LOE-cliff product DCF for commercial pharma, (v) device/diagnostics
   refinements. Generic stack stays for profitable archetypes meanwhile.
2. **PoS policy**: BIO oncology-specific rates where available, overall rates otherwise;
   *no* analyst adjustment in v1 — instead publish base-rate PoS and price-implied PoS side by
   side (the gap is the signal; adjustments come only with cited evidence per program).
3. **Peak sales**: manual curated registry (patients × penetration × net price, each input
   evidence-linked) for v1 programs vs automated epidemiology fetch (slower, broader).
   Recommendation: manual registry for the 8 late-clinical names first, automate after.
4. **Backtest**: confirm demotion to plumbing check; forward snapshot + catalyst calendar
   become the portfolio output (docs/06 amendment).
5. **Discount rate**: single cost-of-equity per archetype (dev-stage biotech 12% per practitioner
   guide; profitable names keep WACC stack), sensitivity shown — never risk-loaded per phase.

## Sources

- BIO/Informa Pharma Intelligence/QLS Advisors, *Clinical Development Success Rates 2011-2020* (Feb 2021), go.bio.org.
- Wong, Siah, Lo, *Estimation of clinical trial success rates*, Biostatistics 2019 (PMC6409418).
- Schuhmacher et al., *Nat Rev Drug Discov* 2022 phase-transition ranges (via Lumanity Oncology PoS review 2023).
- L3VLUP, *Biotech Valuation: rNPV, Launch Curves and the Sum of the Parts* (practitioner guide; Damodaran Jan-2026 US industry cost-of-equity data cited therein).
- WIPO, *Intellectual Property Valuation in Biotechnology and Pharmaceuticals* — income approach/rNPV.
- Ernst et al., *PLoS ONE* 2013 event study (large biopharma, median CAR +0.8%).
- *Scientific Reports* 2023 ML framework (5,436 trial announcements 2018-2022).
- IQVIA, *Economics after Exclusivity* (white paper + 2025 LOE blog: Humira −60% net sales).
- Revolution Medicines daraxonrasib program/press materials; 2L PDAC bottom-up peak-sales build (Substack, 2025); GlobalData expiry model via Pharmaceutical Technology.
- ClinicalTrials.gov API v2 (verified live in this session; e.g. RASolute-309 NCT07805954).


## 7. Addendum: promise regime implemented (Phase 4E, 2026-12-10)

User critique accepted: v1 rNPV (unconditional base rates, US single-indication peaks) cannot
capture how the sector actually reprices — it priced RVMD at $9.61 against a $184 market that
had just doubled on data. Practitioner evidence (M&A Hunter deal practice; Analysis Group
biotech asset valuation guide; L3VLUP conditional-PoS practice) converges on three rulers:
EV = global peak sales x stage multiple (approved first-in-class 4-6x, Phase 2 ~1-2x),
takeout premium, and deal comps — with PoS conditioned on observed data.

Implemented (`src/ii/promise.py`, `config/promise.yaml`): per clinical name, three stated
lenses never blended — conservative SOTP floor (v1), conditional-PoS global-peak rNPV base
(signal multipliers: positive early 1.4x, positive pivotal 1.9x, cap 95%; platform follower
uplift 1.25x), and acquisition-lens ceiling (high global peaks x stage deal multiples).
Regime = undervalued / fairly valued / overvalued vs that [low, high] promise range, plus
implied global-peak scale solved from price. Live first outputs: RVMD base $31.9 / high $177.3
vs $184.3 (overvalued, implied peaks 5.9x registry base); CYTK base $19.1 / high $59.7 vs $60.1
(overvalued); all eight currently overvalued vs promise — the market embeds peaks/PoS above
even strategic-buyer math at registry inputs, in a crashing regime. Fair range for clinical
names is now failure / promise-base / promise-high (metrics.promise carries the lenses).
Known v1 limits: single-lead-program SOTP for most names (platform follow-ons only RVMD),
registry peaks are stated assumptions, signal tiers are manual per program.

## 8. Addendum: biotech Monte Carlo + coverage + indication PoS (Phase 4F, 2026-12-28)

Direction agreed after review of the per-drug Markov-chain proposal: keep the
three stated lenses (§7) as the product surface; add a Monte Carlo
*distribution around* the rNPV base, indication-specific PoS, reimbursement
as a coverage haircut (not a transition probability — penetration in the
registry is pre-coverage, so it is applied exactly once), a financing state,
and calibration helpers. Explicitly **no universe backtest is claimed**:
validation so far is case-style fixtures (Aduhelm-like low coverage, Humira-
like early LOE) plus synthetic calibration tests.

Implemented:

- **Indication PoS** (`config/rnpv.yaml` v1.1.0): BIO 2011-2020 published
  disease-area transitions added for hematology (LOA 23.9%), metabolic
  (15.5%), infectious disease (13.2%) and neurology (5.9%), alongside the
  existing overall/oncology sets. BIO publishes no separate rare-disease
  transition set (non-oncology rare LOA 17.0% only), so none is fabricated:
  rare programs use their indication area or overall. Registry areas updated
  (PRAX→neurology, PTGX→hematology, PCVX→infectious_disease, ARWR→metabolic).
- **Reimbursement coverage** (`rnpv.program_value`): commercial revenue ×
  `coverage_fraction`; per-program override in `config/peak_sales.yaml`.
  Revised 2026-12-28: **no universal haircut — config default 1.0**. Registry
  peaks are already net-price × treated-penetration and promise-lens global
  peaks are realised-sales estimates, so a blanket <1 factor (v1 default was
  0.80) double-counts and was removed; `promise.py` also passes coverage 1.0
  explicitly. Coverage <1 applies only with program-specific evidence
  (bands documented in `rnpv.yaml`; no measured base rate is claimed).
- **Monte Carlo** (`src/ii/biotech_mc.py`, `config/biotech_mc.yaml`): reuses
  `program_value` outputs; deterministic base decomposed into success
  (unrisked) / implied-failure values so path means reconcile to the base.
  Follow-up 2026-12-28 (RVMD review): for promise-registered names the MC is
  anchored to the **conditional promise base** (conditional PoS, global
  peaks) rather than the conservative US SOTP floor — percentiles are then
  comparable to the promise panel instead of sitting under even its base.
  The anchor is labelled (`anchor` field, shown in the UI); unregistered
  names stay on `rnpv_sotp_conservative`.
  Gaussian-copula approval correlation (platform ρ=0.30, default 0.10),
  mean-1 lognormal peak draws, optional evidence-linked `ex_us_multiplier`
  (default 1.0 = US-only, never silently invented), cure pool-depletion
  damping (`cure: true`, factor 0.55 stated assumption), and a financing
  state — cash shortfall vs burn-to-launch sizes dilution (shares up,
  capped 50%); runway <1y paths fail to finance with stated probability
  and collapse to the net-cash floor. Output `metrics.biotech_mc`
  (p10/p50/p90, mean, P(price>value), failure rate, expected dilution)
  **never feeds fair_low/mid/high**.
- **Calibration helpers**: `brier_score` and `reliability_buckets` score
  predicted PoS against realised binary outcomes (synthetic-tested; the
  correct calibration target is realised approvals/sales, not the market
  agreeing with the model — a point-in-time, survivorship-inclusive
  universe backtest remains future work, per docs/01/06 warnings).

Known limits: archetype is still classified per company (migration between
archetypes is not modelled; the MC is per-program within the company
recipe); coverage/correlation/cure/financing constants are stated
assumptions in config, not fitted parameters; `ex_us_multiplier` is unset
for all current registry rows.

## 9. Addendum: full-book audit + approved/partner/staleness tightening (2026-12-28)

Trigger: RVMD review showed its FDA approval (2026-08-26, RASONQUE) and EMA
phased-review start were not in any registry — the model still probability-
weighted a realised approval. Audit of the whole healthcare book (89 names:
34 commercial_pharma, 20 devices, 17 life-science tools, 8 late-clinical,
6 diagnostics, 3 CRO, 1 services) found the same class of flaw — stale or
mismatched conditioning — in both directions. All 8 late-clinical names have
rNPV+promise+MC; the gaps were in evidence currency and economics:

| Ticker | Evidence by Dec 2026 (audited) | Prior assumption error |
|---|---|---|
| RVMD | FDA-approved 2026-08-26 (RASONQUE, 2L PDAC); EMA CHMP phased review | Understated: Phase-3 PoS 84% for an approved drug |
| CYTK | FDA-approved Dec 2025 (MYQORZO), EC Feb 2026, sNDA 2026 | Understated: same |
| PTGX | FDA-approved 2026-08-28 (MIMRYLO); Takeda opt-out: ~21% royalties | Overstated: valued 100% of gross peaks for a royalty-only share |
| PRAX | EMBRAVE Part A positive Apr 2026 (77% seizure reduction); BTD Jun 2026 | Stale note (signal tier unchanged) |
| KYMR | BROADEN2 Phase 2b positive Nov 23 2026 (EASI-75 62% vs 22%) | Stale note; stage updates on rebuild |
| ROIV | IMVT-1402 PoC positive; FDA interaction done; Ph3 start H1 2027 | Signal `none` understated |
| SYRE | SPY001 (anti-α4β7, **not** TL1A — registry error corrected) Part A positive Apr 2026 | Signal `none` understated + wrong mechanism label |
| SMMT | US BLA CRL Nov 15 2026 (HARMONi OS ns, 2L EGFR+) | Overstated: `positive_pivotal` ignored CRL |
| PCVX | VAX-31 pivotal met endpoints Oct 2026; BLA planned H1 2028 | Stale note |
| ARWR | Amgen OCEAN(a) outcomes ongoing, no readout | Unchanged; promise-only (Amgen-sponsored, no SOTP match) |

Systemic fixes shipped (mechanisms, not per-ticker patches):

- **Approved conditioning** (`approved_us` in both registries): `program_value`
  treats approval as realised — PTRS 1.0, no dev segments, ramp from year 0,
  for that indication only. Applied where FDA approval is sourced (RVMD 2L,
  CYTK, PTGX).
- **Partner value-share** (`value_share`): peaks scaled to the company's
  economics share in both SOTP and promise, *including* the acquisition lens
  (previously unscaled). PTGX 0.21 = royalty-equivalent at $1.5B sales;
  milestones excluded (conservative, stated).
- **Signal dating + staleness guard**: every promise entry carries
  `checked_as_of`; metrics expose `signal_checked_as_of` / `signal_stale`
  (>180 days or undated) and the UI warns. Signals/peaks re-evidenced per
  the table above (ROIV/SYRE none→positive_early, SMMT pivotal→early).
- **MC peak-range draws**: programs with registry low/base/high now draw
  triangularly from that stated range (mean-normalised to preserve anchor),
  replacing a generic lognormal where a range exists.
- **Coverage flag**: commercial-pharma names with Phase-3 pipeline but no
  rNPV/promise/LOE recipe now emit `pipeline_not_in_value` in metrics
  instead of silently presenting as pure earnings companies.

**Signal automation (2026-12-28, `src/ii/signals.py`):** manual signals are
now backed by an automated evidence overlay refreshed weekly in the
autonomous refresh chain (`trials_signals` step: CT.gov trials ingest +
`ii signals refresh`). Evidence sources are the ones this app already
ingests: CT.gov `pipeline_program` rows (approved-for-marketing /
terminated Phase-3), openFDA marketed labels (hard FDA-approval evidence),
and SEC 8-K exhibit press releases classified by conservative phrases
(approval / complete-response-letter / met-or-missed primary /
positive topline) with same-sentence + ≤120-char drug attribution and
negation guards (boilerplate approvals of *other* drugs and substring
traps like olpasiran/plozasiran are explicit non-goals, tested). Merge
precedence in `promise.load_registry`: `signal_override` > auto (only
fills manual blanks or confirms the manual tier) > manual `signal`;
`approved_us` is OR-ed; a differing auto tier sets `signal_conflict`
(UI warning) for a human one-line override instead of silently
overwriting setting-specific judgement (e.g. SMMT's CRL vs 1L data).
Every overlay entry carries dated evidence snippets for audit in
`metrics.promise.signal_evidence`. Known limits: subsidiary filings are
not collected (ROIV/Immunovant), program-name variants can miss
(PCVX VAX-31 vs registry VAX-24), and headline classification cannot
judge indication-setting nuance — by design it surfaces conflicts
rather than resolving them.

Remaining known gaps (explicit, not hidden): PTGX's JNJ royalty stream on
approved ICOTYDE (Q1 2026) is not in any registry; ROIV's promise base stays
negative on corporate-cost PV allocation (subsidiary economics need review);
signals are still manual —
the guard makes staleness visible but nothing auto-ingests press releases;
ARWR olpasiran partner economics remain approximated and promise-only;
LOE registry covers 9 mega-cap tickers (2028 Keytruda/Eliquis/Opdiv cliffs
etc.) with the new flag surfacing the rest; ASND/BNTX still produce no fair
value under the generic stack (`insufficient_inputs`, pre-existing);
archetype migration between archetypes is still not modelled.
