"""Deterministic and assisted extraction for the supply-chain graph.

Each extractor answers *what is required to make this node?* using one source:

* ``usgs``    — mineral production, reserves, producing countries, substitutes.
* ``openfda`` — active ingredients and manufacturers from drug labels.
* ``sec``     — required inputs and supplier dependence from 10-K/20-F/40-F text.
* ``llm``     — optional, citation-checked hypothesis candidates (opt-in only).

``engine.run`` expands the graph recursively from a root node, one hop at a time.
"""

from __future__ import annotations

from . import engine, llm, openfda, report, sec_text, usgs
from .models import ExtractedEdge, ExtractedNode, ExtractionResult

__all__ = [
    "ExtractedEdge",
    "ExtractedNode",
    "ExtractionResult",
    "engine",
    "llm",
    "openfda",
    "report",
    "sec_text",
    "usgs",
]
