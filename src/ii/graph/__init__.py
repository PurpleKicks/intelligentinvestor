"""Supply-chain knowledge graph: nodes, edges, evidence, traversal and chokepoint scoring.

Design follows `docs/03-knowledge-graph.md`:

* Nodes are stable slugs (`material:niobium`, `company:LLY`) with typed properties.
* Edges are immutable: a change closes the old row (`valid_to`) and inserts a new one.
* Every published edge cites evidence (quote + locator); hypothesis edges have no score.
* Traversal is upstream from an anchor demand, default depth 6, max 12.
* Cycles are detected and collapsed into super-nodes for DAG metrics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

# ---------------------------------------------------------------- node/edge model


NODE_TYPES = (
    "anchor_demand",
    "therapy_area",
    "indication",
    "product",
    "component",
    "material",
    "equipment",
    "service",
    "facility",
    "company",
    "geography",
    "channel",
    "regulation",
    "trial",
    "patent",
    "platform",
)

RELATIONS = (
    "supplies",
    "manufactures",
    "uses_input",
    "requires_equipment",
    "provides_service",
    "operates_facility",
    "located_in",
    "treats",
    "approved_for",
    "develops",
    "patents",
    "distributes",
    "pays_for",
    "regulates",
    "substitutes",
    "competes_with",
    "depends_on",
    "unblocks",
)

STATUSES = ("published", "hypothesis")

# Edges are authored in natural subject -> object order (e.g. `company:LLY manufactures
# product:semaglutide`, `component:peptide_api uses_input material:amino_acids`). To walk
# upstream from demand toward raw materials, traversal follows different relations in
# different directions:
#
#   forward  (src -> dst)  the subject consumes/depends on the object
#   backward (dst -> src)  the subject supplies/produces the object
#
# Non-supply relations (`located_in`, `substitutes`, `competes_with`, `regulates`,
# `pays_for`) are excluded from chokepoint traversal.
FORWARD_RELATIONS = frozenset(
    {"treats", "approved_for", "uses_input", "requires_equipment", "depends_on"}
)
BACKWARD_RELATIONS = frozenset(
    {
        "manufactures",
        "supplies",
        "provides_service",
        "distributes",
        "operates_facility",
        "develops",
        "patents",
        # platform --unblocks--> product: walking upstream from the enabled
        # product reaches the breakthrough platform, then its own inputs.
        "unblocks",
    }
)
TRAVERSAL_RELATIONS = FORWARD_RELATIONS | BACKWARD_RELATIONS


@dataclass(frozen=True)
class Node:
    node_id: str
    node_type: str
    label: str
    properties: dict[str, Any] = field(default_factory=dict)
    active: bool = True


@dataclass(frozen=True)
class Edge:
    edge_id: int | None
    src_node_id: str
    dst_node_id: str
    relation: str
    criticality: float
    share_pct: float | None = None
    quantity: float | None = None
    unit: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    confidence: float = 1.0
    evidence_id: str | None = None
    status: str = "published"
    properties_json: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    source_type: str
    source_url: str
    quote: str
    locator: str
    source_fact_hash: str | None = None
    properties_json: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- defaults


DEFAULT_MAX_DEPTH = 6
MAX_DEPTH = 12

# Chokepoint sub-score weights (config/regime-style; sign-off pending, see docs/09 section 4).
CHOKEPOINT_WEIGHTS = {
    "concentration": 0.25,
    "substitutability": 0.20,
    "capacity_tightness": 0.20,
    "switching_cost": 0.15,
    "geographic": 0.10,
    "pricing_power": 0.10,
}

# Depth decay applied to dependency_sum so distant trivia doesn't dominate.
DEPTH_DECAY = 0.9
