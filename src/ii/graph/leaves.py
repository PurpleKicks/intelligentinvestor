"""Leaf audit: find BOM nodes that have no inputs yet (Phase 4L).

For every platform-rooted traversal, a node of type product/component/
equipment/service with no outgoing uses_input/requires_equipment edge to
another traversed node is an incomplete leaf — something is required to
make it, and we have not modelled it yet. Materials are acceptable leaves
(fundamental elements/compounds). The report is the deepening worklist:
answer "what else is needed to make this?" for each flagged node until the
only leaves left are fundamental materials.
"""

from __future__ import annotations

from typing import Any

from .. import db

DECOMP_RELATIONS = ("uses_input", "requires_equipment")

# Node types that must decompose further (terminals are materials only).
MUST_DECOMPOSE = {"product", "component", "equipment", "service"}


def incomplete_leaves(conn) -> list[dict[str, Any]]:
    """Per-anchor incomplete leaves from the latest computed traversals."""
    anchors = db.fetch_all(
        conn,
        """
        select distinct anchor_node from graph_chain_summary
         order by anchor_node
        """,
    )
    report: list[dict[str, Any]] = []
    for anchor_row in anchors:
        anchor = anchor_row["anchor_node"]
        # Latest version for this anchor.
        version_row = db.fetch_one(
            conn,
            "select chain_version from graph_chain_summary where anchor_node = %s order by computed_at desc limit 1",
            (anchor,),
        )
        if not version_row:
            continue
        version = version_row["chain_version"]
        nodes = db.fetch_all(
            conn,
            """
            select cp.node_id, n.node_type, n.label, cp.depth
              from graph_chokepoint cp
              join graph_nodes n on n.node_id = cp.node_id
             where cp.anchor_node = %s and cp.chain_version = %s
            """,
            (anchor, version),
        )
        if not nodes:
            continue
        node_ids = {n["node_id"] for n in nodes}
        # Children are read from all open published decomposition edges, not
        # only BFS-tree edges: a node whose child was first discovered via a
        # shorter path is not a leaf (the tree-only reading false-flags it).
        edges = db.fetch_all(
            conn,
            """
            select e.src_node_id, e.dst_node_id
              from graph_edges e
             where e.valid_to is null and e.status = 'published'
               and e.relation = any(%s)
            """,
            (list(DECOMP_RELATIONS),),
        )
        has_child = {e["src_node_id"] for e in edges if e["dst_node_id"] in node_ids}
        leaves = [
            {
                "anchor": anchor,
                "node_id": n["node_id"],
                "node_type": n["node_type"],
                "label": n["label"],
                "depth": n["depth"],
            }
            for n in nodes
            if n["node_type"] in MUST_DECOMPOSE and n["node_id"] not in has_child
        ]
        leaves.sort(key=lambda leaf: (leaf["depth"], leaf["node_id"]))
        report.append({
            "anchor": anchor,
            "anchor_label": next((n["label"] for n in nodes if n["node_id"] == anchor), anchor),
            "node_count": len(nodes),
            "incomplete_leaves": leaves,
        })
    return report
