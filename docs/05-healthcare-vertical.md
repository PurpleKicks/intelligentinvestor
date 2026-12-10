# 05 — Healthcare Vertical (first build)

Scope: **therapeutics + life-science tools + devices + diagnostics + distributors**.
Excluded at launch: managed care (payers) and providers, because their economics are utilization,
medical loss ratio and reimbursement, not supply-chain capacity. They can be added later as a
separate vertical with their own logic.

The goal of this vertical is not "pick biotech winners". It is to find **nodes in the healthcare
supply chain where demand exceeds capacity, the input is hard to replace, and the price does not
reflect it** — then resolve those nodes to listed companies.

## 1. Therapeutic areas to cover

The user wants the popular areas, not a single disease, so that results can be compared and
inter-relations between dependency assets become visible.

| Area | Why it is in scope | Phase |
|---|---|---|
| **Oncology** | largest pipeline value, richest FDA/trial data, many modalities (small molecule, ADC, bispecific, cell therapy) | 1 |
| **Metabolic / GLP-1** | clearest demand > supply case, manufacturing constraints, payer friction | 1 |
| **Immunology / inflammation** | large commercial market, biologics, subcutaneous convenience, biosimilars | 1 |
| **Rare disease** | orphan exclusivity, high price, single-source manufacturing, gene therapy | 2 |
| **CNS** | large unmet need, high failure rates, oral convenience, difficult trials | 2 |
| **Vaccines / infectious disease** | pandemic capacity, fill-finish, cold chain | 2 (optional) |

Phase 1 builds **oncology, GLP-1/metabolic, immunology** plus the cross-cutting
**biologics manufacturing / CDMO** and **imaging/diagnostics** chains. Phase 2 adds rare disease
and CNS.

### 1.1 Universe reality (from `USmarkcapCompanies.csv`)

The current seed has **900 US-listed names**, of which **100 are healthcare**:

- **83 Health technology**: pharma, biotech, life-science tools, devices, diagnostics, animal
  health. Includes `LLY`, `JNJ`, `ABBV`, `MRK`, `TMO`, `AMGN`, `GILD`, `VRTX`, `REGN`, `MRNA`,
  `RVMD`, `WST`, `RGEN`, `AVTR`, `TECH`, `ILMN`, `NTRA`, `GH`, `QGEN`, `BMRN`, `MDGL`, etc.
- **17 Health services**: payers, providers, labs and services. `UNH`, `HCA`, `ELV`, `CI`, `HUM`,
  `CNC`, `THC`, `EHC`, `DVA`, `MOH`, `ENSG`, `UHS`, `OSCR` are **excluded** from the vertical;
  `LH` and `DGX` (diagnostics/labs) are included; `SOLV`, `MDLN`, `BTSG` are included as
  supplies/distribution/services nodes, subject to archetype review.

### 1.2 Sector labels are not a healthcare filter

TradingView's `sector` column does **not** follow the healthcare value chain. Names that belong
to this vertical are scattered across at least four labels:

| TradingView sector | Healthcare names hidden in it | Role |
|---|---|---|
| `Health technology` | 83 names (pharma, biotech, tools, devices, diagnostics) | core |
| `Health services` | 17 names (payers, providers, labs, supplies) | mixed |
| `Distribution services` | `MCK`, `COR`, `CAH`, `HSIC` | drug/medical distributors |
| `Commercial services` | `CRL`, `ICLR`, `MEDP` | CROs (clinical research) |
| `Process industries` | `LIN`, `APD`, `ALB` | industrial gases, lithium |
| `Electronic technology` | `BWXT` | nuclear components / medical isotopes |

So the universe must be defined by **business model**, not by the seed's sector label. The
100-name count is a lower bound on the vertical, not the vertical itself.

Mapping rules:

- `Health technology` → core healthcare universe.
- `Health services` → include only diagnostics/labs, distributors, and healthcare supplies;
  exclude payers and providers.
- `Distribution services` → include only the three drug/medical wholesalers (`MCK`, `COR`, `CAH`)
  and `HSIC`; the rest are unrelated industrial distributors.
- `Commercial services` → include the CROs (`CRL`, `ICLR`, `MEDP`); exclude financial and
  marketing services.
- `Process industries` / `Electronic technology` / `Non-energy minerals` → include only names
  that are genuine upstream nodes for a healthcare chain (`LIN`, `APD`, `ALB`, `BWXT`, …), and
  keep them as **graph nodes with their own sector**, not as healthcare companies.
- Everything else → graph nodes (suppliers, materials, equipment) unless it is a genuine
  healthcare pure-play.
- ADRs (`ASND`, `BNTX`, `QGEN`, etc.) are included but flagged; price/share-count handling must
  use the ADR ratio.
- The list is market-cap ranked and stops at ~$7.8B for healthcare. Many chokepoint suppliers
  (small-cap CDMOs, rare-material processors) are **outside** the investable list. They are still
  added to the graph so the chokepoint is visible, but they are not eligible for the portfolio
  until the universe is expanded.

This is a deliberate two-tier design: **visibility is universal, investability is bounded**. The
graph must see the whole chain even when the 900-name list does not.

## 2. Company archetypes

Every company is classified into exactly one primary archetype. The archetype selects the
valuation method and the oversubscription profile. Classification is versioned and reviewable.

| Archetype | Detection | Valuation | Portfolio |
|---|---|---|---|
| `commercial_pharma` | revenue TTM > $500M, ≥1 approved product | peer multiples + reverse DCF | allowed |
| `late_clinical_biotech` | Phase 3 or filed asset, revenue < $500M | rNPV sum-of-parts + EV/pipeline cross-check | allowed, capped |
| `early_clinical_biotech` | max phase ≤ 2 | none (catalyst watchlist) | excluded |
| `life_science_tools` | tools/consumables/instruments | peer multiples + reverse DCF | allowed |
| `cdmo` | contract manufacturing / development | peer multiples + reverse DCF | allowed |
| `medical_devices` | devices/implants/surgical | peer multiples + reverse DCF | allowed |
| `diagnostics` | IVD, lab, imaging agents | peer multiples + reverse DCF | allowed |
| `distributor` | wholesaler/distributor | P/E, FCF yield, route density | allowed |
| `cro` | clinical/preclinical research services | peer multiples + reverse DCF; book-to-bill | allowed |
| `upstream_supplier` | gases, chemicals, isotopes, components sold into healthcare | peer multiples + reverse DCF; cycle-adjusted | allowed, capped |
| `healthcare_services` | home health, pharmacy services, non-provider services | peer multiples + FCF yield | allowed, capped |
| `platform_biotech` | multiple early assets, platform modality | rNPV of lead assets + option value | watchlist / capped |

Edge cases:

- A company with a commercial product and a large pipeline is `commercial_pharma`; pipeline is an
  adjustment, not a separate archetype.
- A tools company with a CDMO segment is classified by majority revenue; the segment is a
  separate node in the graph.
- A pre-revenue device company with FDA clearance is `medical_devices` but valued on
  risk-adjusted revenue, not P/E.

## 3. Valuation methods

### 3.1 Peer multiples (commercial, tools, devices, diagnostics, distributors)

Peer set construction:

1. same archetype;
2. same sub-industry and business model;
3. similar size (0.3×–3× market cap);
4. similar growth and margin profile;
5. exclude outliers (> 3 MAD from median), negative-EBITDA names for EBITDA multiples, and
   companies with a pending merger.

Multiples:

- EV/EBITDA, EV/EBIT, P/E, EV/Sales, EV/Gross Profit, FCF yield.
- Use trailing twelve months (TTM) and forward consensus only if a free consensus source exists;
  otherwise TTM + management guidance, flagged.
- Use the **median**, not the mean.
- Quality adjustment: regress the multiple on growth, ROIC, margin and leverage within the peer
  set; use the residual to adjust the peer median for the target. If the peer set is too small
  (< 5), widen the set and lower confidence.

Fair value range:

```
fair_low   = 25th percentile of peer multiple × target metric
fair_mid   = quality-adjusted peer median × target metric
fair_high  = 75th percentile × target metric
```

For companies with net cash or minority interests, bridge from EV to equity value explicitly.
Never compare an EV multiple to a market cap.

### 3.2 Reverse DCF (commercial, tools, devices, CDMO)

```
FCFF = EBIT × (1 - tax) + D&A - capex - ΔNWC
EV   = Σ FCFF_t / (1 + WACC)^t + TV / (1 + WACC)^n
TV   = FCFF_{n+1} / (WACC - g)
```

Inputs:

- WACC: risk-free (10Y Treasury), equity risk premium 4–5%, beta (2y weekly vs SPY), size premium
  for small caps, after-tax cost of debt.
- Terminal growth: 2–3%, never above long-run nominal GDP.
- Fade: explicit high-growth period 5–10 years, then fade to terminal.

Output: the **implied growth** or **implied margin** at the current price. Compare it to history,
peers, and the base rate. If the implied growth is above the 90th percentile of the peer set, the
stock is priced for perfection; if below the 10th, the market may be too pessimistic.

### 3.3 rNPV (late-clinical biotech)

Per asset:

```
rNPV = Σ_t [ (Revenue_t - COGS_t - SG&A_t - R&D_t - royalties_t)
             × PoS_cumulative(t) / (1 + r)^t ]
       + cash - debt
```

Inputs:

- **Eligible patients**: prevalence × diagnosis rate × treatment rate × line-of-therapy share.
- **Peak sales**: eligible patients × peak penetration × annual net price × persistence.
- **Launch curve**: slow (rare/specialty) or fast (large primary care); 3–5 years to peak.
- **Patent/exclusivity runway**: expiry year, loss-of-exclusivity erosion (small molecule 50–80%
  in 2 years; biologic/biosimilar 20–40%).
- **Probability of success**: phase- and therapy-area-specific, cumulative from the current
  phase. Starting table (verify annually against BIO/Informa/QLS; these are config, not truth):

  | Phase | Approx. success to approval |
  |---|---|
  | Phase 1 | ~8% |
  | Phase 2 | ~15% |
  | Phase 3 | ~50–55% |
  | Filed / under review | ~85–90% |

- **Discount rate**: 10–12% for commercial-stage, 12–15% for small biotech. Clinical risk is
  handled by PoS, not by inflating the discount rate.
- **Remaining costs**: probability-weighted at the probability of reaching that phase.
- **Dilution**: assume future equity raises if cash runway < 24 months; model share count growth.
- **Tax**: apply only to profitable scenarios; carry forward NOLs.

Sum-of-parts:

```
equity value = Σ rNPV(assets) + cash - debt - corporate costs
               + option value of earlier pipeline (small, capped)
```

Cross-check: EV per pipeline asset vs peer deals; implied peak sales vs consensus; implied PoS
vs base rates. A > 50% divergence is a review trigger.

### 3.4 Early clinical (watchlist only)

No fair value. Output: catalyst calendar, cash runway, dilution risk, PoS, and a "what would
change our mind" note. Excluded from the portfolio.

### 3.5 Distributors

Thin margins, working capital, route density. Use P/E, EV/EBITDA, FCF yield; adjust for
customer concentration, generic deflation, and inventory turns. Do not apply a software multiple.

### 3.6 Implemented Phase 4 stack

The current local build implements the boring, auditable part of the stack:

| Method | Formula | Use |
|---|---|---|
| EV/Sales | peer median × TTM revenue − debt + cash | relative, revenue businesses |
| P/E | peer median × TTM net income | relative, profitable businesses |
| FCF yield | TTM FCF / peer median FCF yield | relative, cash generators |
| Fade DCF | FCF or NOPAT grown at a fading rate, terminal value, WACC | absolute cross-check |
| Earnings power value | NOPAT / WACC − debt + cash | no-growth Greenwald value |
| Residual income | book equity + PV((ROE − cost of equity) × book) | accounting-based cross-check |
| Reverse DCF | solve for the growth the current price implies | expectations check |

Every method is skipped, not guessed, when inputs are missing. Rejected methods keep their reason
and arithmetic. Peer sets use explicit economic groups for suppliers so specialty chemicals are
not compared with industrial gases or nuclear components.

### 3.7 Risk and trend overlay

The valuation is not the whole decision. Each company also carries explicit observations:

- revenue growth vs the peer median (market-share gain/loss proxy);
- operating-margin trend over three years;
- FCF trend over three years;
- PEG, where a positive growth rate exists;
- implied DCF growth vs the three-year revenue CAGR;
- debt / book equity;
- cash runway for loss-making names;
- a "value trap" flag when a large gap coexists with deteriorating trend.

The composite score combines valuation, graph qualification, quality and trend, then subtracts a
penalty for active flags. It is a **ranking device**, not a probability or a target price. The
"largest gaps" table is sorted by gap among graph-qualified names; the composite is shown for
context, not used to promote an overvalued name to the top.

### 3.8 What is still open

- Full rNPV with probability of success and peak-sales assumptions for clinical assets.
- Scenario/expected-return tables and position sizing, which belong to Phase 6.
- Consensus forward estimates; the current build uses TTM and company history only.
- Watchlists, alerts and monitoring cadence, deferred to Phase 7.

## 4. Oversubscription scorecard (healthcare)

Adapted from *Oversubscribed*: demand > capacity, plus the four drivers. Each rule is a named,
cited fact. Missing data yields `null`, not zero.

### 4.1 Demand–supply tension (30%)

| Rule | Proxy | Direction | Source |
|---|---|---|---|
| `ost.backlog_growth` | backlog/RPO YoY | positive | 10-Q/10-K, IR |
| `ost.book_to_bill` | orders / revenue | > 1 | IR, 8-K |
| `ost.shortage` | active FDA shortage | positive | FDA shortages |
| `ost.capacity_utilization` | utilization or capex/depreciation | high | 10-K, IR |
| `ost.lead_time` | lead time trend | increasing | filings, IR |
| `ost.inventory_days` | inventory days vs revenue growth | falling while growing | XBRL |
| `ost.volume_growth` | volume vs price decomposition | volume-led | XBRL, CMS |
| `ost.patient_starts` | patient starts / scripts proxy | positive | company disclosures, CMS |
| `ost.allocation_language` | "allocated", "waitlist", "supply constrained" | positive | LLM + quote |
| `ost.price_realization` | ASP/WAC change minus COGS change | positive | CMS, XBRL |

### 4.2 Innovation (20%)

| Rule | Proxy | Source |
|---|---|---|
| `ost.first_in_class` | novel mechanism / first approval | FDA, labels, trials |
| `ost.designation` | breakthrough, orphan, priority review, fast track | FDA |
| `ost.patent_breadth` | citations, family size, remaining life | PatentsView, Orange Book |
| `ost.pipeline_weight` | phase-weighted pipeline / market cap | trials, company |
| `ost.rnd_productivity` | approvals or Phase 3 assets per R&D dollar | trials, XBRL |
| `ost.clinical_superiority` | ORR/OS/PFS vs standard of care | publications, labels |

### 4.3 Relationships (20%)

| Rule | Proxy | Source |
|---|---|---|
| `ost.guideline` | inclusion in NCCN/ASCO/ADA/etc. | public guidelines |
| `ost.pharma_partnership` | option/collaboration/licensing deal | 8-K, IR |
| `ost.payer_coverage` | formulary tiers, prior-auth burden | payer documents, CMS |
| `ost.gpo_contract` | GPO/IDN contract | IR, trade press |
| `ost.customer_concentration` | top-customer share trend | 10-K |
| `ost.kol_network` | trial site footprint, publications | trials, PubMed |

### 4.4 Convenience (15%)

| Rule | Proxy | Source |
|---|---|---|
| `ost.oral_route` | oral vs IV/injectable | label |
| `ost.dosing_interval` | weekly/monthly vs daily | label |
| `ost.at_home` | self-administered | label, IR |
| `ost.rems_burden` | REMS restrictions | FDA |
| `ost.cold_chain` | cold-chain complexity | label, filings |
| `ost.distribution` | specialty pharmacy / broad distribution | IR, 10-K |

### 4.5 Price (15%)

| Rule | Proxy | Source |
|---|---|---|
| `ost.gross_margin` | gross margin vs peers | XBRL |
| `ost.pricing_power` | price increase vs inflation | CMS, IR |
| `ost.gross_to_net` | discount/rebate trend | company disclosures |
| `ost.generic_exposure` | LOE / biosimilar timeline | Orange Book, Purple Book |
| `ost.ira_exposure` | Medicare negotiation list | CMS |

### 4.6 Score

```
raw = Σ driver_weight × driver_score
oversubscription = 100 × raw × confidence_multiplier
```

`driver_score` = weighted average of its rules, renormalized over non-null rules. If a driver has
< 50% of its rules populated, it is `null` and the confidence multiplier drops.

Classification:

- **oversubscribed**: score ≥ 70 and demand–supply ≥ 60;
- **balanced**: 40–70;
- **undersubscribed**: < 40.

## 5. Chokepoint criteria (healthcare)

A healthcare node is a chokepoint when the chain cannot route around it quickly.

| Criterion | What we measure | Free evidence |
|---|---|---|
| Manufacturing concentration | qualified sites, single-source API, fill-finish, sterile capacity | 10-K, FDA site inspections, shortage data |
| Regulatory exclusivity | patent life, orphan/data exclusivity, biosimilar entry | Orange Book, Purple Book, PatentsView |
| Clinical differentiation | efficacy/safety vs SoC, biomarker-defined population | trials, labels, publications |
| Payer lock-in | formulary placement, prior auth, reimbursement | CMS, payer documents |
| Supply single point | one reactor, one site, one isotope source, one resin supplier | USGS, trade data, filings |
| Rare material | niobium, helium, cobalt, tantalum, gadolinium, lutetium, Yb-176, PGMs | USGS, Comtrade, company disclosures |
| Qualification time | ANDA/BLA, site transfer, validation, audits | FDA, company filings |
| Substitutability | generics, biosimilars, alternative modality, oral vs injectable | Orange Book, trials, guidelines |

Proposed weights: manufacturing concentration 25%, substitutability 20%, capacity tightness 20%,
qualification/switching 15%, geography 10%, pricing 10%.

## 6. Deep-chain templates

### 6.1 GLP-1 / metabolic

```
patient
 → prescriber (PCP, endocrinologist)
 → pharmacy / specialty pharmacy
 → wholesaler (McKesson, Cencora, Cardinal)
 → finished pen/vial (Lilly, Novo)
 → fill-finish + device assembly (Catalent, West, SiO2)
 → peptide drug substance (Lilly, Novo, CDMOs)
 → amino acids, resins, solvents, single-use bags
 → fermentation capacity, media, equipment
 → energy, water, specialty chemicals
```

Chokepoints: fill-finish, peptide API, device/needle, cold chain, wholesaler concentration.
Rare inputs: none obvious at the surface, but fermentation capacity and single-use consumables
are the binding constraints.

### 6.2 Oncology — small molecule / biologic / ADC / cell therapy

```
patient
 → academic/community oncology
 → product (small molecule | mAb | ADC | CAR-T)
 → for ADC: payload + linker + conjugation + antibody
 → for CAR-T: apheresis → viral vector / LNP → cell processing → cryopreservation
 → drug substance / plasmid / capsid / lipids
 → CDMO capacity, single-use bioreactors, resins, media
 → specialty chemicals, enzymes, nucleotides
```

Chokepoints: viral vector capacity, plasmid DNA, LNP lipids, conjugation capacity, apheresis
network, cold chain. Rare inputs: platinum (platinum-based chemo), lutetium-177 (radiopharma),
iodine-131.

### 6.3 Immunology / inflammation

```
patient
 → rheumatologist / gastroenterologist / dermatologist
 → subcutaneous autoinjector or IV infusion
 → fill-finish / device assembly
 → mAb drug substance (CHO cells)
 → media, resins, filters, single-use bags
 → glass vials, stoppers, syringes
 → sterilization / cold chain
```

Chokepoints: CHO cell culture capacity, Protein A resin, fill-finish, autoinjector components.
Rare inputs: none critical, but resin and filter supply are concentrated.

### 6.4 Rare disease / gene therapy

```
patient
 → specialist center
 → gene therapy / enzyme replacement
 → AAV vector or lentiviral vector
 → plasmid DNA, helper plasmids, packaging cells
 → HEK293 / suspension culture, media
 → CDMO capacity, single-use bioreactors
 → cryopreservation, cold chain
```

Chokepoints: AAV manufacturing capacity, plasmid DNA, capsid expertise, single-site CDMOs.

### 6.5 Imaging / diagnostics

```
patient
 → hospital imaging / lab
 → MRI / CT / PET scanner or IVD test
 → superconducting magnet (NbTi), X-ray tube, PET detector
 → niobium, titanium, helium, scintillator crystals, radioisotopes
 → electronics / semiconductors
 → contrast agent (gadolinium, iodine) or reagent (antibodies, enzymes)
```

Chokepoints: niobium (Brazil), helium (US/Qatar), PET isotopes (reactors), scintillator crystals,
antibody reagents.

### 6.6 Orthopedics / devices

```
patient
 → hospital / ASC
 → implant / instrument / robot
 → CoCr, titanium, PEEK, ceramics
 → cobalt (DRC), tantalum (DRC/Rwanda), titanium sponge
 → machining, coating, sterilization (EtO/gamma)
 → semiconductors, magnets, sensors
```

Chokepoints: tantalum, cobalt, sterilization capacity, single-source coatings, precision machining.

### 6.7 Tools / CDMO (cross-cutting)

```
bioprocessing
 → bioreactors, chromatography skids, filters, resins, media
 → single-use bags, tubing, connectors
 → specialty polymers, membranes, ligands
 → precision machining, cleanrooms, automation
 → semiconductors, sensors
```

Chokepoints: resins, filters, single-use film, bioreactor capacity, cleanroom construction.

## 7. Competition and replaceability

For every node, answer:

1. **Clinical substitution**: is there another product with equal/better efficacy, safety or
   convenience?
2. **Modality substitution**: small molecule vs biologic vs ADC vs cell therapy vs gene therapy.
3. **Generic/biosimilar entry**: when does exclusivity lapse, and how fast is erosion?
4. **Manufacturing substitution**: can another qualified site make it, and how long does
   qualification take?
5. **Material substitution**: is there a qualified alternative material, and what redesign does it
   require?
6. **Payer substitution**: will the payer force a switch to a cheaper alternative?
7. **Geographic substitution**: can the input be sourced from another country, and at what cost?

Replaceability is a **time-to-substitute** estimate, not a binary. Store:
`alternatives_count`, `qualification_months`, `redesign_cost`, `regulatory_barrier`,
`confidence`.

## 8. Data sources specific to healthcare

| Need | Source |
|---|---|
| Filings, financials | SEC EDGAR, XBRL |
| Approvals, labels, pathways | openFDA, Drugs@FDA |
| Patents, exclusivity | Orange Book, Purple Book, PatentsView |
| Trials, phases, enrollment, results | ClinicalTrials.gov v2, AACT |
| Shortages | FDA Drug Shortages |
| Pricing / reimbursement | CMS ASP, Part D, Medicare negotiation list |
| Guidelines / KOL | NCCN/ASCO/ADA public summaries, PubMed/Europe PMC |
| Device recalls / adverse events | openFDA device endpoints, MAUDE |
| Mineral concentration | USGS Mineral Commodity Summaries |
| Trade flows | USITC DataWeb, UN Comtrade |
| Prices | yfinance (daily OHLCV) |
| Macro / rates | FRED, US Treasury |

## 9. Known limitations

- **Prescription volumes** are paid (IQVIA). Use company-reported volumes, CMS, shortage data and
  launch disclosures; lower confidence.
- **Net pricing / gross-to-net** is opaque. Use gross margin trend and commentary; lower
  confidence.
- **Formulary coverage** is fragmented. Use public plan documents and company disclosures.
- **Private suppliers** (CDMOs, material processors) have little disclosure. Use trade data,
  patents, site lists, industry associations; mark as low confidence.
- **Foreign issuers** file 6-K/20-F, not 10-K; XBRL coverage is thinner. Handle separately.
- **Clinical trial results** are often reported at conferences before the registry updates. Use
  the announcement date, not the registry update date, for point-in-time.
- **ADRs**: price and share count need careful handling; use the ADR ratio.

## 10. First release scope

In scope:

- the 100 healthcare names from `USmarkcapCompanies.csv`, mapped to CIK and archetype;
- 3 therapeutic anchors (oncology NSCLC, GLP-1 obesity, immunology IBD) + 2 cross-cutting chains
  (biologics manufacturing, imaging/diagnostics);
- deep graphs to at least level 5 for each anchor's top-20 dependencies;
- valuation for commercial, tools, devices, diagnostics, distributors and late-clinical biotech;
- watchlist for early clinical;
- oversubscription and chokepoint scores with evidence;
- a 10–20 name model portfolio with a paper track record.

Out of scope for the first release:

- payers and providers;
- rare disease and CNS (phase 2);
- gene therapy manufacturing depth beyond the core nodes;
- international listed companies (US-listed ADRs only, flagged);
- intraday prices, options, short interest.

## 11. Acceptance tests for this vertical

1. ≥ 95% of the healthcare universe maps to a CIK and an archetype; the rest are quarantined with
   a reason.
2. Each anchor has ≥ 50 cited edges and depth ≥ 5 for its top-20 dependencies.
3. A hand audit of 100 edges achieves ≥ 90% correctness.
4. 20 well-known names have valuation ranges that a domain expert considers plausible, with the
   assumptions visible.
5. The oversubscription ranking puts known supply-constrained names (e.g., GLP-1 manufacturers,
   CDMOs with backlog) in the top decile and known commodity names lower.
6. The top-10 chokepoints per anchor survive analyst review.
7. Every published score has a clickable evidence chain.
8. The point-in-time backtest runs without look-ahead violations.
