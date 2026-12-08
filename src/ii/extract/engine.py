"""Recursive graph expansion.

The engine is deliberately source-agnostic. It starts from one or more nodes and,
for each node, asks every selected extractor *what is required to make this?*.
Extractors return evidence-backed candidate edges. Newly discovered upstream nodes
are enqueued one level deeper, so the tree grows from the source text rather than
from a hand-maintained list.

Stopping rules: ``max_depth``, ``max_nodes`` and each extractor's own skip logic.
Expansion state is persisted so a rerun resumes instead of repeating work.
"""

from __future__ import annotations

import logging
from collections import deque
from typing import Any

from ..graph import Edge, Node
from ..graph import store as graph_store
from ..graph import traversal as T
from ..http import HttpClient
from . import llm, openfda, sec_text, usgs
from .models import ExtractionResult

log = logging.getLogger(__name__)

EXTRACTORS = {
    "usgs": usgs.extract,
    "openfda": openfda.extract,
    "sec": sec_text.extract,
    "llm": llm.extract,
}

# LLM extraction is opt-in: it costs money and must never sit in the default path.
DEFAULT_EXTRACTORS = ("usgs", "openfda", "sec")


def run(
    conn,
    roots: list[str],
    *,
    extractors: list[str] | None = None,
    max_depth: int = 4,
    max_nodes: int = 200,
    year: int = usgs.DEFAULT_YEAR,
    min_enqueue_confidence: float = 0.4,
    retry_skipped: bool = False,
    force: bool = False,
    follow_existing: bool = True,
    client: HttpClient | None = None,
) -> dict[str, Any]:
    names = list(extractors) if extractors else list(DEFAULT_EXTRACTORS)
    unknown = [name for name in names if name not in EXTRACTORS]
    if unknown:
        raise ValueError(f"unknown extractors: {', '.join(unknown)}")

    stats: dict[str, Any] = {
        "roots": list(roots),
        "processed": 0,
        "nodes_created": 0,
        "edges_created": 0,
        "skipped": 0,
        "failed": 0,
        "by_extractor": {name: 0 for name in names},
        "discovered": [],
        "promoted": [],
    }

    owns_client = client is None
    if client is None:
        client = HttpClient()

    queue: deque[tuple[str, int]] = deque((root, 0) for root in roots)
    enqueued: set[str] = set(roots)

    try:
        while queue and stats["processed"] < max_nodes:
            node_id, depth = queue.popleft()
            node = graph_store.get_node(conn, node_id)
            if not node:
                log.warning("skipping missing node %s", node_id)
                continue

            # A generic component is promoted only when a deterministic source
            # (USGS) publishes the commodity. The node id moves to material:* so
            # the graph and reports use one vocabulary.
            if "usgs" in names and node["node_type"] == "component":
                available = usgs.commodity_index(client, year)
                commodity = usgs.match_component(node, available)
                if commodity:
                    new_id = f"material:{node_id.split(':', 1)[-1]}"
                    promoted = graph_store.promote_node(
                        conn,
                        node_id,
                        new_id,
                        node_type="material",
                        properties={
                            "usgs_commodity": commodity,
                            "promotion_source": "usgs",
                        },
                    )
                    if promoted:
                        stats["promoted"].append({"from": node_id, "to": new_id})
                        node_id = new_id
                        node = promoted

            stats["processed"] += 1

            # Walk the existing published chain regardless of extractor outcome.
            if follow_existing and depth + 1 <= max_depth:
                for upstream in _existing_upstream(conn, node_id):
                    _enqueue(queue, enqueued, stats, upstream, depth + 1, conn)

            for name in names:
                status = graph_store.expansion_state(conn, node_id, name)
                if not force and (status == "done" or (status == "skipped" and not retry_skipped)):
                    continue
                try:
                    result = EXTRACTORS[name](conn, node, client=client, year=year)
                except Exception as exc:  # one source must not stop the run
                    log.warning("%s failed on %s: %s", name, node_id, exc)
                    graph_store.mark_expansion(conn, node_id, name, "failed", error=str(exc))
                    stats["failed"] += 1
                    continue

                if result.skipped:
                    graph_store.mark_expansion(conn, node_id, name, "skipped", error=result.skipped)
                    stats["skipped"] += 1
                    continue

                created = _persist(conn, result)
                stats["nodes_created"] += created["nodes"]
                stats["edges_created"] += created["edges"]
                stats["by_extractor"][name] += created["edges"]
                graph_store.mark_expansion(conn, node_id, name, "done")

                if depth + 1 > max_depth:
                    continue
                for upstream, confidence in _upstream_neighbors(result):
                    if confidence < min_enqueue_confidence:
                        continue
                    _enqueue(queue, enqueued, stats, upstream, depth + 1, conn)
    finally:
        if owns_client:
            client.close()

    stats["queued"] = len(queue)
    return stats


def _persist(conn, result: ExtractionResult) -> dict[str, int]:
    node = graph_store.get_node(conn, result.node_id)
    node_type = node["node_type"] if node else None
    graph_store.invalidate_extracted(
        conn, result.node_id, result.extractor, node_type=node_type
    )
    created_nodes = 0
    for extracted in result.nodes:
        node = Node(
            node_id=extracted.node_id,
            node_type=extracted.node_type,
            label=extracted.label,
            properties=extracted.properties,
        )
        if graph_store.ensure_node(conn, node):
            created_nodes += 1

    if result.properties:
        graph_store.merge_node_properties(conn, result.node_id, result.properties)

    created_edges = 0
    for extracted in result.edges:
        # Ownership marker: a re-parse of this node replaces edges it produced, even
        # when the other endpoint belongs to a different expansion.
        properties = {**extracted.properties, "expanded_node": result.node_id}
        evidence_id = graph_store.record_extraction_evidence(
            conn,
            source_type=extracted.source_type,
            source_url=extracted.source_url,
            quote=extracted.quote,
            locator=extracted.locator,
            properties=properties,
        )
        graph_store.upsert_edge(
            conn,
            Edge(
                edge_id=None,
                src_node_id=extracted.src,
                dst_node_id=extracted.dst,
                relation=extracted.relation,
                criticality=extracted.criticality,
                share_pct=extracted.share_pct,
                confidence=extracted.confidence,
                evidence_id=evidence_id,
                status=extracted.status,
                properties_json=properties,
            ),
            extractor=result.extractor,
        )
        created_edges += 1

    return {"nodes": created_nodes, "edges": created_edges}


def _upstream_neighbors(result: ExtractionResult) -> list[tuple[str, float]]:
    """Nodes one hop upstream of the expanded node, following relation semantics."""
    out: list[tuple[str, float]] = []
    for edge in result.edges:
        direction = T._direction(edge.relation)
        if direction is None:
            continue
        if direction == "forward" and edge.src == result.node_id:
            out.append((edge.dst, edge.confidence))
        elif direction == "backward" and edge.dst == result.node_id:
            out.append((edge.src, edge.confidence))
    return out


def _existing_upstream(conn, node_id: str) -> list[str]:
    """Published upstream neighbours already in the graph, following relation semantics."""
    rows = graph_store.fetch_open_edges_touching(conn, node_id)
    out: list[str] = []
    for row in rows:
        direction = T._direction(row["relation"])
        if direction == "forward" and row["src_node_id"] == node_id:
            out.append(row["dst_node_id"])
        elif direction == "backward" and row["dst_node_id"] == node_id:
            out.append(row["src_node_id"])
    return out


def _enqueue(
    queue: deque[tuple[str, int]],
    enqueued: set[str],
    stats: dict[str, Any],
    node_id: str,
    depth: int,
    conn,
) -> None:
    if node_id in enqueued:
        return
    if not graph_store.get_node(conn, node_id):
        return
    enqueued.add(node_id)
    queue.append((node_id, depth))
    stats["discovered"].append(node_id)
