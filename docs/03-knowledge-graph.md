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
never new ids.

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

### 5.2 Structured extraction (deterministic)

- SEC XBRL segment/customer data, 10-K "customers" and "suppliers" disclosures.
- FDA label: manufacturer, ingredient, route, storage.
- ClinicalTrials.gov: sponsor, interventions, sites.
- Patents: assignee, claims, citations.
- USGS: production, reserves, country concentration.
- USITC/Comtrade: trade flows by HS code.
- CMS: reimbursement, ASP, Part D.

### 5.3 LLM extraction (assisted)

Used only on public text: 10-K business/risk sections, earnings call transcripts, press releases,
label sections, trial protocols. Output is a strict JSON schema:

```json
{
  "src": "company:LLY",
  "dst": "product:semaglutide",
  "relation": "manufactures",
  "criticality": 1.0,
  "quote": "...",
  "locator": "10-K 2025, Item 1, p. 12",
  "source_url": "...",
  "confidence": 0.8
}
```

Hard requirements: a verbatim quote, a locator, a source URL. No quote → rejected.

### 5.4 Validators (deterministic)

1. Entity resolution: both ends must resolve to a known node or a reviewed new node.
2. Type check: relation allowed for the node types (e.g., `material` cannot `treat` an
   `indication`).
3. Unit/quantity sanity.
4. Contradiction check against existing edges (e.g., a sole-source claim vs two known suppliers).
5. Source authority: SEC/FDA/USGS > company IR > news > LLM-only.
6. Date check: the source must predate the edge's `valid_from`.

### 5.5 Human review

A queue for: new nodes, edges with confidence < 0.8, edges that change a chokepoint verdict, and
any edge affecting a portfolio name. Review is a first-class workflow with an audit log.

### 5.6 Evaluation

A frozen set of 100 hand-labeled edges per therapy area. Track precision, recall, and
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
