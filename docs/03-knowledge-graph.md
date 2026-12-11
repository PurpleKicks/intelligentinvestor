# 03 — Knowledge Graph: Supply Chains, Depth and Chokepoints

## 1. Why a graph

A ticker is a leaf. The thesis lives in the edges: who supplies whom, what input is
single-sourced, what happens downstream if a node fails. The graph is the master artifact; every
score, page and portfolio decision reads from it.

Requirements from `Documentation.md`:

- add a node anywhere and update adjacency;
- add/remove a node from a subgraph without breaking others;
- edges are immutable facts with `valid_from`/`valid_to` (create new, never rewrite);
- fast lookup by id, not traversal, for subgraph analytics;
- properties are typed (economic, psychological, quantitative) and extensible.

## 2. Node model

| Node type | Examples | Key properties |
|---|---|---|
| `anchor_demand` | "US GLP-1 obesity market", "US oncology - NSCLC" | TAM, prevalence, growth, payer mix |
| `therapy_area` | oncology, metabolic, immunology, rare disease | parent, prevalence, unmet need |
| `indication` | obesity, type 2 diabetes, NSCLC | prevalence, diagnosis rate, lines of therapy |
| `product` | semaglutide, pembrolizumab, MRI scanner | modality, route, approval status, patent cliff |
| `component` | drug substance, fill-finish, single-use bioreactor, superconducting magnet | criticality, lead time |
| `material` | niobium, cobalt, tantalum, gadolinium, helium, lipids, resins | concentration, substitutability |
| `equipment` | bioreactor, chromatography skid, cyclotron, lithography tool | capacity, lead time |
| `service` | CDMO, fill-finish, cold-chain logistics, irradiation | capacity, qualification |
| `facility` | manufacturing site, reactor, fill-finish line | location, capacity, single-source |
| `company` | Eli Lilly, Lonza, Thermo Fisher, McKesson | archetype, ticker, CIK |
| `geography` | Brazil, China, DRC, Taiwan | political risk, export controls |
| `channel` | wholesaler, pharmacy, hospital, GPO, payer | concentration, formulary |
| `regulation` | FDA approval, IRA negotiation, export ban | scope, date |
| `trial` / `patent` | NCT..., US patents | phase, status, expiry |

Node ids are stable, human-readable slugs (`material:niobium`) plus a UUID. Renames are aliases,
never new ids. A discovered `component:` node is promoted to `material:` only after an exact USGS
commodity match; edges, mineral facts and expansion state move with it, and `promoted_from` keeps
the old id for auditing.

## 3. Edge model

```
graph_edges(
  edge_id,
  src_node_id,
  dst_node_id,
  relation,              -- supplies | manufactures | uses_input | requires_equipment |
                         -- provides_service | operates_facility | located_in | treats |
                         -- approved_for | develops | patents | distributes | pays_for |
                         -- regulates | substitutes | competes_with | depends_on
  criticality,           -- 1.0 sole source, 0.7 primary, 0.4 secondary, 0.2 optional
  share_pct,             -- supplier share of the customer's input, if known
  quantity, unit,
  valid_from, valid_to,
  confidence,            -- 1.0 human, 0.95 structured, 0.8 LLM+validated, 0.5 LLM raw
  evidence_id,
  properties_json
)
```

Rules:

- Every edge needs at least one `evidence_id` to be publishable. Edges without evidence are
  stored as `status='hypothesis'` and excluded from scores.
- An edge is never updated in place. A change closes the old edge (`valid_to`) and inserts a new
  one.
- `substitutes` is a first-class relation; it is what makes a node replaceable.
- `competes_with` is not a supply edge; keep it out of traversal metrics.

## 4. Depth

Depth is a product requirement, not a nice-to-have. The default traversal depth is **6**, the
maximum is **12**. Each edge stores the level at which it was discovered, and each node stores
its minimum depth to each anchor.

Example depths for GLP-1:

```
L0  patient / payer
L1  prescriber → pharmacy → wholesaler
L2  finished dose (pen/vial)
L3  fill-finish + device assembly
L4  drug substance (peptide API)
L5  amino acids, resins, solvents, single-use bags
L6  fermentation capacity, media, equipment
L7  energy, water, specialty chemicals
L8  critical materials (e.g. catalysts, rare inputs)
```

Example depths for radiopharma:

```
L0  patient
L1  hospital nuclear medicine department
L2  Lu-177 PSMA-617 dose
L3  Lu-177 processing / labeling
L4  reactor irradiation
L5  enriched Yb-176 target
L6  Yb-176 enrichment capacity
L7  rare-earth feedstock / separations
L8  mining and refining (geography)
```

The UI renders 2–3 levels at a time; the master graph keeps the full depth. "Depth score" is a
separate metric: the number of levels between an anchor and the node, and whether the node is
the sole path.

## 5. Extraction pipeline

### 5.1 Seeds (human)

Hand-authored YAML chain templates for each anchor therapy: the analyst's prior on the value
chain, with known companies, materials and steps. These are the ground truth used to evaluate
extraction.

### 5.2 Recursive engine

`src/ii/extract/engine.py` walks upstream from one or more roots. For each node it asks every
selected extractor *what is required to make this?*, persists evidence-backed candidates, and
enqueues newly discovered upstream nodes. Expansion state is stored in `graph_expansion`, so a
rerun resumes instead of repeating work. Run it with:

```bash
uv run ii extract run anchor_demand:imaging_mri --max-depth 6 --max-nodes 80
uv run ii extract run material:niobium --extractors usgs --force
uv run ii extract report
```

Stopping rules:

- `--max-depth` / `--max-nodes` cap the tree;
- a candidate is enqueued only when its confidence is at least `min_enqueue_confidence` (0.4);
- each extractor may skip a node type it cannot handle (recorded with a reason);
- `--force` re-parses a node; `--retry-skipped` retries previous skips.

Default source order is **USGS → openFDA → SEC**. The optional LLM extractor is never in the
default path.

### 5.3 Deterministic extractors

- **USGS Mineral Commodity Summaries** (`usgs`): world mine production, reserves, producing-country
  shares, HHI/top-share, and the verbatim "Substitutes" paragraph. Country nodes and
  `graph_mineral_fact` rows are published. The titanium sponge/pigment table is parsed as
  production columns first, capacity columns ignored.
- **openFDA drug labels** (`openfda`): active ingredients and manufacturers for `product` nodes,
  and manufacturer information for `component` nodes searched by `openfda.substance_name`.
- **SEC annual reports** (`sec`): latest 10-K, 20-F or 40-F; business/risk sections; dependency
  sentences and input phrases. Every candidate is a `hypothesis` edge with a verbatim quote and a
  form-specific locator (`10-K Item 1A`, `20-F Item 3.D`, …).

### 5.4 LLM extraction (opt-in, assisted)

`src/ii/extract/llm.py` is a candidate generator, not a publisher. It is enabled only when
`--extractors llm` is requested and a provider is available. Provider order is Gemini,
OpenRouter, Groq, then local Ollama (`LLM_PROVIDER_ORDER`). Missing keys cause a clean skip.

Input is one company node plus a window of filing text. The model must return JSON with `src`,
`dst`, `relation`, `criticality`, `confidence`, `quote`, `locator` and optional node metadata.
The validator enforces: at least one endpoint is the expanded node, the relation is known, the
quote occurs verbatim in the source window, and numeric fields are in range. Invalid items are
rejected with a reason. Accepted edges are always `status='hypothesis'`.

### 5.5 Provenance model

- Raw payloads are written once to `data/raw/{source}/{dataset}/as_of=.../{sha256}.{ext}` and
  recorded in `raw_object`.
- `graph_source_document` catalogs each parsed document (URL, title, sha256, raw path, metadata).
- `graph_evidence` stores the verbatim quote, locator and source URL for every edge.
- `graph_edges.extractor` records which method produced an edge; the edge properties carry an
  `expanded_node` marker so a node's re-parse replaces exactly the edges it produced.
- Deterministic re-parses replace their own open edges. Hypothesis sources only replace prior
  unreviewed candidates, never curated edges.
- `graph_mineral_fact` stores structured country/material values with `source_doc_id`.

### 5.6 Review and evaluation

Deterministic USGS/openFDA observations publish directly. SEC and LLM candidates stay
`hypothesis` until a reviewer accepts them; hypothesis edges are excluded from traversal and
chokepoint scores.

```bash
uv run ii graph review --limit 30
uv run ii graph accept 219 220
uv run ii graph reject 221
```

A frozen set of 100 hand-labeled edges per therapy area will track precision, recall and
hallucination rate per extraction version. Below threshold, the batch is quarantined.

## 6. Chokepoint score

A node is a chokepoint when the chain cannot route around it quickly. Six sub-scores, each
normalized to 0–1:

| Sub-score | Definition | Free proxy |
|---|---|---|
| `concentration` | supplier concentration (HHI or top-3 share) | USGS, trade data, filings, patents |
| `substitutability` | inverse of qualified alternatives and time to qualify | `substitutes` edges, qualification cycles in filings |
| `capacity_tightness` | utilization, lead time, backlog, shortage status | FDA shortages, capex, lead times, company commentary |
| `switching_cost` | regulatory revalidation, audits, redesign cost | FDA/EMA filings, device/QA disclosures |
| `geographic_concentration` | share from the top country + political/export risk | USGS, Comtrade, export-control lists |
| `pricing_power` | ability to raise price without losing volume | gross margin, WAC/ASP, price announcements |

Proposed weights (pending sign-off): concentration 25%, substitutability 20%, capacity 20%,
switching 15%, geography 10%, pricing 10%.

```
chokepoint = 100 * Σ w_i * s_i * confidence
```

Confidence is the minimum evidence confidence across the sub-scores, not the average, so a
single unsupported claim cannot inflate a chokepoint.

### 6.1 Dependency weight (depth-aware)

For each anchor demand, traverse upstream. For a node `n`:

- `path_weight(p) = Π criticality(e)` over edges on path `p`.
- `dependency_max(n) = max_p path_weight(p)` — how irreplaceable this node is on its best path.
- `dependency_sum(n) = Σ_p path_weight(p) * demand_weight(anchor)` — systemic exposure, decayed by
  depth (`0.9^depth`) to avoid over-rewarding distant trivia.
- `betweenness(n)` — how many anchor-to-node paths pass through it.

Use `dependency_max` for "is this a chokepoint?", `dependency_sum` for "how much does the
vertical depend on it?", and `betweenness` for "where does the chain break?".

### 6.2 Cycle handling

Supply chains contain cycles (equipment makes materials that make equipment). Detect strongly
connected components; collapse each SCC into a super-node for DAG metrics; keep the raw edges and
label them `cycle=true`. Never let a cycle produce an infinite path weight.

### 6.3 Two graph views

The product shows two deliberately different views:

1. **Primary dependency graph.** Anchor demand → products/components/materials/equipment/services.
   No company or geography nodes. This is the chain picture and the one used for chokepoint
   traversal.
2. **Secondary supplier landscape.** For one selected dependency node, show which companies
   produce it, their disclosed market share (or a revenue-share proxy clearly labelled as such),
   relative growth, geography shares, HHI and sources. Companies and countries belong here, not
   in the primary graph.

Backend edges may still contain company/geography links; the API's `view=dependency` filter keeps
them out of the chain view while `/api/nodes/{node_id}/suppliers` assembles the landscape.

### 6.4 Units

- `share_pct` is **0–100** (93.27 means 93.27%).
- `criticality`, sub-scores, confidence and probabilities are **0–1**.
- Raw quantities keep their source unit (`metric tons`, `tonnes`, `kg`) in node properties; they
  are never silently treated as percentages.
- Presentation helpers must not multiply an already-percentage value by 100. A node with a 93.27%
  country share displays **93.27%**, not **9,327%**.

### 6.5 Chokepoint inputs and the company gate

`graph_chokepoint.inputs` stores the measured inputs behind a score: geography count, company
count, top geography share, top company share, top supplier share, geography HHI and company HHI.
Concentration falls back to measured top share/HHI only when the analyst has not set a property.
Missing evidence scores **0**, not 1.

A company is graph-qualified when it has a **published** edge to a dependency node with:

```
chokepoint_score >= 20  OR  dependency_max >= 0.5
```

The qualification is persisted in `graph_company_exposure` with the qualification reason, best
score, best dependency, node list and chains. The ranked valuation table is built only from
qualified rows; unmapped and below-threshold names stay visible in a separate table with the
reason. Valuation gap alone never qualifies a name.

A score of 70 is the "single point of failure" marker.

### 6.6 The two graphs (Phase 3c model)

The product has exactly two graph views. Everything else was clutter and has been removed
(anchor-demand framing nodes, indications, `treats` edges, orphan subtrees).

**View A — bill of materials (what a breakthrough needs).** Rooted at a breakthrough
`platform` node. Layer 1 is what the platform unblocks (products); each product/platform
then decomposes through `uses_input` / `requires_equipment` edges: what elements are needed
to make it, recursively, until fundamental elements (raw materials, elements, gases).
No companies, no geography, no demand categories. Economic analysis (chokepoint score,
dependency, depth) is computed on this graph per platform root (`ii graph compute` discovers
roots via `properties.root = true`; `ii graph deep` aggregates shared nodes across roots).

**View B — market structure (who supplies an element).** For any element node, the supplier
landscape (`GET /api/nodes/{node_id}/suppliers`, explorer "With suppliers" + node panel):
companies with `supplies` edges, disclosed share where a source states it, a labelled
revenue-share proxy only for valued companies, geography shares, and HHI. Data lives in
`config/graph/suppliers.yaml` (`ii graph suppliers`), separate from BOM templates.
**Companies supplying oversubscribed elements are the ones that qualify for idiosyncratic
(company-specific) risk analysis** — the Phase 4 graph gate reads exactly these edges.

Breakthrough platforms carry `breakthrough_year` / `fda_event`: mRNA-LNP (2020), ADC
conjugation (2011), CAR-T (2017), AAV (2017), siRNA/GalNAc (2018-19), radioligand
theranostics (2022), GLP-1 class (2017-23), PD-1 (2014), single-use bioprocessing (2010s),
superconducting MRI, PET imaging, and RAS(ON) inhibition (daraxonrasib/RMC-6236,
Revolution Medicines — a Phase 3 platform inflection: a breakthrough need not wait for approval
when late-stage data unblocks a previously undruggable family). Traversal from a platform root flips `unblocks` to a
forward hop (platform -> products), then follows the decomposition down.

**One graph, many roots.** Breakthroughs are entry points into a single shared graph, not
siloed subgraphs: elastomer closures, single-use film, borosilicate glass, protein A resin
(→ agarose → red algae), PVDF membranes and cell-culture media exist once and accumulate
dependency across every breakthrough that flows through them. `ii graph deep` shows those
cross-root totals (top today: elastomer closures across 6 roots; single-use bags across 8;
multilayer film at depth 7, chokepoint 35).
 Most materials do not reach it, and that is
expected: high dependency with a moderate chokepoint score is still a real constraint.

### 6.7 Discovery: finding chains we have not modelled yet (Phase 4H)

Breakthrough selection is the one subjective step. Discovery makes it evidence-fed instead of
brainstormed, from two directions:

- **SEC hypothesis edges** (`ii extract run company:<T> --extractors sec`): ~680 edges harvested
  across 24 companies (2026-12-11 run), quality-filtered to 101 supply-signal edges in 91
  clusters (`ii graph discover`). Real signals already visible: VRTX relies on third parties for
  Cas9 protein + guide RNA (CRISPR manufacturing chain — unmodelled); UTHR on a *single*
  contract manufacturer (ScinoPharm); BBIO entirely on third parties for approved Attruby/
  Beyonttra manufacturing; REGN on China-based suppliers. Noise level is high (extractor labels
  are sentence fragments; service dependencies like CROs/logistics cluster separately).
- **CT.gov pipeline candidates**: graph-unconnected companies carry **870 active/future**
  interventions not matching any modelled product (e.g. EXEL XL092, JAZZ zanidatamab Phase 3s).
  Each is a candidate product whose chain either attaches to the existing graph or seeds a new
  breakthrough template — the human selects, the machine enumerates.

Rule: unmapped does not mean unconnected. It means *not yet modelled* — and the discovery
report is the worklist for closing that gap, in priority order (multi-company clusters first).

## 7. Deep-tree examples (healthcare)

### 7.1 GLP-1 / metabolic

```
patient
 → prescriber
 → pharmacy / wholesaler (McKesson, Cencora, Cardinal)
 → finished pen/vial (Lilly, Novo)
 → fill-finish + device assembly (Catalent, West, SiO2)
 → peptide drug substance (Lilly, Novo, CDMOs)
 → amino acids, resins, solvents, single-use bags
 → fermentation capacity, media, equipment
 → energy, water, specialty chemicals
```

Chokepoints to test: fill-finish capacity, peptide API capacity, device/needle supply, cold
chain, wholesaler concentration.

### 7.2 Radiopharma / oncology

```
patient
 → hospital nuclear medicine
 → Lu-177 PSMA-617 dose
 → labeling / processing
 → reactor irradiation (HFIR, HFR, BR2, etc.)
 → enriched Yb-176 target
 → enrichment capacity
 → rare-earth feedstock / separation
 → mining and refining (geography)
```

Chokepoints: reactor capacity, enrichment, isotope half-life logistics, single-site processing.

### 7.3 MRI / diagnostics

```
patient
 → hospital imaging
 → MRI scanner
 → superconducting magnet
 → NbTi wire
 → niobium (Brazil ~90% of supply)
 → titanium sponge
 → helium coolant (US/Qatar)
 → cold chain / cryogenics
```

Chokepoints: niobium, helium, magnet manufacturing, cryogenics.

### 7.4 Orthopedics / devices

```
patient
 → hospital / ASC
 → implant (knee/hip)
 → CoCr / titanium alloy
 → cobalt (DRC), tantalum (DRC/Rwanda), titanium sponge
 → medical-grade machining / coating
 → sterilization (EtO / gamma)
```

Chokepoints: tantalum, cobalt, sterilization capacity, single-source coatings.

### 7.5 Cross-cutting

- semiconductors in devices (Taiwan foundry concentration);
- rare-earth magnets in scanners and robots (China);
- glass vials and stoppers (a small number of qualified suppliers);
- chromatography resins and filters (Cytiva/Danaher, Sartorius, Repligen);
- cold-chain refrigerants and dry ice;
- sterilization capacity (EtO).

These are exactly the "rare metal or hard-to-get input" cases the user asked for. The graph must
be able to surface them even when the listed company is several levels away.

## 8. Graph metrics published to serving

Per node:

- `depth_to_anchor` (min and max);
- `dependency_max`, `dependency_sum`, `betweenness`;
- `chokepoint_score` + six sub-scores + confidence;
- `upstream_concentration`, `downstream_exposure`;
- `evidence_count`, `last_evidence_date`;
- `substitute_count`, `qualification_time_estimate`.

Per chain:

- node/edge/depth counts;
- top-10 chokepoints;
- single points of failure;
- map of countries and materials;
- coverage/confidence score.

## 9. Versioning and reproducibility

- `graph_version = {date}.{seq}` (e.g., `2026-12-06.1`).
- Every build stores the input snapshot ids, code SHA, extraction-model version and review log.
- Diff reports: added/removed/changed edges, new chokepoints, lost evidence.
- A graph is immutable once published; corrections produce a new version.

## 10. What "good" looks like

- Every published edge has a quote and a locator.
- No orphan nodes; every node is reachable from at least one anchor.
- Depth ≥ 5 for each anchor's top-20 dependencies.
- A hand-audited sample of 100 edges has ≥ 90% correctness.
- The top-10 chokepoints for each anchor survive an analyst review.
- A broken source degrades coverage visibly, not silently.
