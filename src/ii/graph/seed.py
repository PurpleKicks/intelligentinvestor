"""Load hand-authored chain templates into the graph.

Chain templates live under `config/graph/*.yaml`. They are the analyst prior and
the ground truth used to evaluate extraction (docs/03 section 5.1).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from ..config import get_settings
from . import Edge, Evidence, Node
from . import store as graph_store

log = logging.getLogger(__name__)


def load_suppliers(conn, doc: dict[str, Any]) -> dict[str, int]:
    """Upsert market/competition data: supplier company nodes + supplies edges.

    Kept separate from BOM templates (View B vs View A): this file carries no
    chain registration and no decomposition edges, only who supplies each
    element node. Shares stay null unless an edge carries a disclosed share.
    """
    counts = {"nodes": 0, "evidence": 0, "edges": 0}
    seen: set[str] = set()
    for nd in doc.get("nodes") or []:
        graph_store.upsert_node(
            conn,
            Node(
                node_id=nd["id"],
                node_type=nd["type"],
                label=nd["label"],
                properties=nd.get("properties") or {},
                active=nd.get("active", True),
            ),
        )
        counts["nodes"] += 1
    for ed in doc.get("edges") or []:
        edge = _edge_from(ed)
        if edge.evidence_id not in seen:
            graph_store.upsert_evidence(conn, _evidence_from(ed))
            seen.add(edge.evidence_id)
            counts["evidence"] += 1
        graph_store.upsert_edge(conn, edge)
        counts["edges"] += 1
    conn.commit()
    return counts


def list_chains() -> list[str]:
    settings = get_settings()
    graph_dir = settings.config_dir / "graph"
    if not graph_dir.exists():
        return []
    # suppliers.yaml is View-B market data (no chain registration), not a BOM template.
    return sorted(p.stem for p in graph_dir.glob("*.yaml") if p.stem != "suppliers")


def load_seed(path: str | Path | None = None) -> dict[str, Any]:
    """Load one chain template file. Returns the parsed document."""
    path = Path(path) if path else None
    settings = get_settings()
    if path is None:
        raise ValueError("provide a chain file path under config/graph/")
    if not path.is_absolute():
        path = settings.config_dir / "graph" / path
    if not path.exists():
        candidates = list_chains()
        raise FileNotFoundError(
            f"chain not found: {path}; known chains: {', '.join(candidates) or '(none)'}"
        )
    doc = yaml.safe_load(path.read_text())
    if "chain" not in doc or "nodes" not in doc or "edges" not in doc:
        raise ValueError(f"{path} must have chain/nodes/edges sections")
    return doc


def _evidence_from(doc_edge: dict[str, Any]) -> Evidence:
    ev = doc_edge.get("evidence") or {}
    source_type = ev.get("source_type", "hand_authored")
    return Evidence(
        evidence_id=f"{doc_edge.get('src', '')}->{doc_edge.get('dst', '')}:{doc_edge.get('relation', '')}",
        source_type=source_type,
        source_url=str(ev.get("source_url", "")),
        quote=str(ev.get("quote", "")),
        locator=str(ev.get("locator", "")),
        source_fact_hash=ev.get("source_fact_hash"),
        properties_json=ev.get("properties_json") or {},
    )


def _edge_from(doc_edge: dict[str, Any]) -> Edge:
    evidence = _evidence_from(doc_edge)
    return Edge(
        edge_id=None,
        src_node_id=doc_edge["src"],
        dst_node_id=doc_edge["dst"],
        relation=doc_edge["relation"],
        criticality=float(doc_edge.get("criticality", 1.0)),
        share_pct=doc_edge.get("share_pct"),
        quantity=doc_edge.get("quantity"),
        unit=doc_edge.get("unit"),
        valid_from=doc_edge.get("valid_from"),
        valid_to=doc_edge.get("valid_to"),
        confidence=float(doc_edge.get("confidence", 1.0)),
        evidence_id=evidence.evidence_id,
        status=doc_edge.get("status", "published"),
        properties_json=doc_edge.get("properties_json") or {},
    )


def ingest_chain(conn, doc: dict[str, Any], *, chain_id: str | None = None) -> dict[str, int]:
    """Upsert all nodes, evidence and edges from a chain template.

    Returns counts: nodes, evidence, edges.
    """
    chain_meta = doc["chain"]
    anchor = chain_meta["anchor"]
    version = chain_meta.get("version", "1.0.0")
    chain_id = chain_id or f"{anchor}:{version}"

    counts = {"nodes": 0, "evidence": 0, "edges": 0}
    seen_evidence: set[str] = set()

    anchor_sector = chain_meta.get("sector")
    for nd in doc["nodes"]:
        props = dict(nd.get("properties") or {})
        if nd["id"] == anchor and anchor_sector:
            props.setdefault("sector", anchor_sector)
        node = Node(
            node_id=nd["id"],
            node_type=nd["type"],
            label=nd["label"],
            properties=props,
            active=nd.get("active", True),
        )
        graph_store.upsert_node(conn, node)
        counts["nodes"] += 1

    for ed in doc["edges"]:
        edge = _edge_from(ed)
        if edge.evidence_id not in seen_evidence:
            graph_store.upsert_evidence(conn, _evidence_from(ed))
            seen_evidence.add(edge.evidence_id)
            counts["evidence"] += 1
        graph_store.upsert_edge(conn, edge)
        counts["edges"] += 1

    # Register the chain version.
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_chain (chain_id, anchor_node, chain_version, description)
            values (%s, %s, %s, %s)
            on conflict (anchor_node, chain_version) do update set
              description = excluded.description,
              max_depth = graph_chain.max_depth
            """,
            (
                chain_id,
                anchor,
                version,
                chain_meta.get("description", ""),
            ),
        )
    conn.commit()
    log.info(
        "chain %s loaded: %d nodes, %d evidence, %d edges",
        chain_id,
        counts["nodes"],
        counts["evidence"],
        counts["edges"],
    )
    return counts
