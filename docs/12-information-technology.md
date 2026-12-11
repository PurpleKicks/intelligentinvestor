# 12 — Information Technology: Breakthroughs, Graphs and Fair Value

Companion to docs/03 (graph model) and docs/11 (healthcare method). Sector order follows
`config/sectors.yaml`. Research synthesis, 2026-12-11 — no code built from this yet.

## 1. How this sector makes money

IT is three businesses wearing one label:
- **Compute substrates** (semis, equipment): sell the machines everyone else's breakthrough runs on.
- **Software/platforms** (SaaS, cloud, OS): near-zero marginal cost, revenue is a rent on workflow position.
- **Services/hardware resale**: people- and balance-sheet-intensive, genuinely DCF-able.

The recurring pattern: value concentrates at whichever layer suddenly becomes scarce when a
new platform arrives (mainframe → PC → internet → mobile → cloud → AI accelerators). The
investable question is never "is tech growing" — it is **which layer is the bottleneck this
cycle, and who owns it**.

## 2. Identifying breakthroughs (the logic, and how to hear it early)

A breakthrough here is a *substrate shift*: a new way of computing that makes the previous
bottleneck obsolete and creates a new one. Intuition heuristics that survive contact with data:

1. ** follow the scarce layer, not the headline product.** GPUs made headlines; the binding
   constraints were HBM stacks, CoWoS advanced packaging, ABF substrates, and datacenter power/
   cooling. Whoever sells the constraint captures the rent (the healthcare analogue: closures
   and films under every biologic).
2. **Watch capex of the buyers.** Hyperscaler capex guides lead substrate orders by 2-4 quarters.
   A breakthrough is real when customers pre-pay for capacity ("pre-bookings" in our healthcare
   language) — purchase commitments in 10-Ks are the tell.
3. **Open standards diffuse, proprietary stacks concentrate.** Transformer architectures and
   CUDA-ecosystem effects compound; a proprietary node without ecosystem lock-in decays.
4. **Second-order beneficiaries beat first-order storytellers.** Power, cooling, networking,
   testing, substrates — boring layers with pricing power beat chip-design flagships on
   risk-adjusted economics once design wins commoditize.

Historical substrate shifts, each creating a new scarce layer: mainframe → minicomputer →
PC (Wintel) → internet protocols → mobile SoC/app stores → cloud virtualization → **AI training
inference accelerators (2020s, current)** → likely next: inference-optimized silicon +memory
architecture (HBM4/5, near-memory compute), optical interconnect, and power systems for
gigawatt datacenters.

**Early signals checklist** (score each candidate platform): hyperscaler capex acceleration;
lead times extending (CoWoS, HBM); allocation/prepayment behavior; second-source qualification
spend by customers; standards-body momentum; talent migration. Two or more = platform is real.

## 3. Candidate breakthrough platforms and BOM sketches

| Platform | Unblocks | Layer 1 elements | Deep / fundamental |
|---|---|---|---|
| `platform:ai_accelerators` | AI training/inference clusters | GPU/ASIC dies, HBM stacks, CoWoS packaging, advanced substrates, liquid cooling, datacenter power | EUV lithography (ASML scanners → lasers, optics, tin droplets), silicon wafers (quartz sand → polysilicon), ABF films, copper interconnect, electricity |
| `platform:cloud_virtualization` | Elastic rent-a-computer | hypervisors, datacenter shells, fiber networking, power distribution | diesel/gas turbines, copper busbar, fiber glass (silica) |
| `platform:mobile_soc` | Smartphone computing | ARM IP cores, foundry wafers, camera modules, displays | EUV lithography, photoresist chemicals, rare-earth phosphors |
| `platform:llm_models` | Generative software products | GPU clusters (above), training data pipelines, inference serving | same compute subtree + human annotation/data centers |

Graph shape per docs/03: platform root → product systems (accelerator modules, servers,
clusters) → elements → fundamental materials. The money nodes by our logic are the *shared deep
nodes*: HBM, advanced packaging, substrates, power/cooling — they accumulate dependency across
every AI platform variant, exactly like elastomer closures in healthcare.

## 4. Fair value recipes by company type

| Company type | Primary recipe | Cross-checks | Why (evidence) |
|---|---|---|---|
| SaaS/software | EV/Sales growth-adjusted; **Rule-of-40 on FCF-margin basis** (growth + FCF margin correlates ~0.7 with EV/Sales, stronger than either alone — Aventis/Compound 2026 samples); SBC-adjusted FCF (stock comp is real dilution cost; median SBC explains ~16pp of the EBITDA-vs-FCF gap) | EV/EBITDA on SBC-adjusted EBITDA; reverse DCF implied growth | Practitioner samples: median EV/Sales ~3.6× (2026); growth weight ≈3.6× FCF-margin weight in explains-variance terms |
| Semiconductors (fabless/foundry/memory) | **Mid-cycle earnings** (normalize through the cycle: average peak/trough margins, never capitalize peak EPS); EV/peak-sales for design wins pre-revenue | Replacement-cost/EV per wafer capacity (foundry); P/E on mid-cycle EPS | Semi earnings swing ±50%+ cyclically; peak-EPS capitalization is the classic trap (memory 2018, 2022) |
| AI infrastructure (hyperscaler-adjacent) | Scenario DCF on contracted capex backlog + takeout-lens cross-check (EV/peak sales like healthcare promise lens) | EV/backlog, EV/gigawatt deployed | Revenue visibility comes from customer commitments, not end-demand forecasts |
| IT hardware/services/resellers | Standard multiples/DCF (this archetype behaves like industrials) | FCF yield | Earnings-backed; generic stack appropriate |
| Payments/tech-adjacent platforms | Take-rate × volume DCF; EV/EBITDA | SBC-adjusted FCF | Volume × take-rate is the actual production function |

Key calibration choices (stated, not hidden): SBC treated as expense (non-GAAP EBITDA add-back
rejected); semi earnings normalized over a full cycle window (5-7 yrs) with the cycle position
(from oversubscription-style capacity signals) as a scenario weight, not a point adjustment.

## 5. Intuition checklist & failure modes
- **Rule-of-40 on EBITDA basis** flatters SBC-heavy firms; use FCF basis.
- **Peak-cycle capitalization**: buying semis on trough multiples of peak earnings.
- **Story without scarce layer**: a model company with no bottleneck ownership is a feature, not a platform.
- **Customer concentration**: single hyperscaler >40% revenue = equity option on one capex budget.
- Human check that catches what models miss: *"If this platform wins, what physically runs out first, and who sells it?"* — then check the graph for that node.

## 6. Alternatives considered
- **Pure EV/Sales percentiles** (buy cheapest decile): ignores growth/quality mix; rejected — growth explains more multiple variance than cheapness predicts.
- **DCF with hockey-stick terminal growth for SaaS**: terminal assumptions dominate; rejected in favor of implied-growth reverse DCF + Rule-of-40 discipline.
- **Peak-sales promise lens for pre-revenue semis (like healthcare rNPV)**: partially adopted via backlog/capex-commitment lens for infra plays, but design-win revenue is nearer-term than drug pipelines; stage-gated rNPV machinery is overkill — design wins + qualification cycles are observable in orders.

## 7. Data sources to build (free)
SEC segment revenue + SBC (XBRL in our fact table already); hyperscaler capex guides (10-K);
WSTS/SEMIcon equipment billings (paid — use company disclosures instead); lead-time signals
from earnings calls (10-K/10-Q text, our sec extractor); datacenter power interconnection
queues (public utility filings, later).

## Sources
- Aventis Advisors, *Rule of 40 in SaaS: 2026 Data* (median EV/Sales 3.6×; SBC gap ~16pp).
- Compound/Lever6 SaaS multiple correlation notes (Rule-of-40 rank correlation 0.73 vs growth 0.58).
- Epoch AI, *AI chip components explorer* (CoWoS/HBM bottleneck sequencing 2024-25).
- Deloitte, *AI memory chip crunch* (2027 outlook: HBM/DRAM/NAND capacity reallocation).
- WSTS via industry press: semiconductor market +26.2% in 2025 to $795.6B.
