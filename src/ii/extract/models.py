"""Typed results returned by deterministic and LLM extractors.

An extractor receives one node and answers a single question: *what is required to
make this?* It returns candidate nodes, candidate edges and (optionally) property
updates for the expanded node. The engine persists the result and decides which
new nodes to expand next.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExtractedNode:
    node_id: str
    node_type: str
    label: str
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedEdge:
    """A candidate supply-chain edge with a verbatim quote and locator.

    Edges are authored subject -> object, exactly like the seed YAML. The engine
    resolves traversal direction from the relation.
    """

    src: str
    dst: str
    relation: str
    criticality: float
    confidence: float
    source_type: str
    source_url: str
    quote: str
    locator: str
    status: str = "hypothesis"
    share_pct: float | None = None
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractionResult:
    extractor: str
    node_id: str
    nodes: list[ExtractedNode] = field(default_factory=list)
    edges: list[ExtractedEdge] = field(default_factory=list)
    properties: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    skipped: str | None = None
    document: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return self.skipped is None
