"""Cross-anchor deep-dependency aggregation.

The healthcare graph is one unified graph; anchors are entry views.
A node that many anchors flow through at depth accumulates dependency
from every subdomain — that accumulation is the "huge dependency at
deeper levels" signal. This module aggregates per-anchor chokepoint
rows into per-node cross-anchor totals.
"""

from __future__ import annotations

from typing import Any

from .. import db


def aggregate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pure aggregation: per-anchor chokepoint rows -> per-node totals.

    Each row needs node_id, anchor_node, chokepoint_score,
    dependency_max, depth (and optionally node_type/label).
    """
    by_node: dict[str, dict[str, Any]] = {}
    for row in rows:
        node_id = row["node_id"]
        entry = by_node.setdefault(
            node_id,
            {
                "node_id": node_id,
                "node_type": row.get("node_type"),
                "label": row.get("label"),
                "anchors": set(),
                "dependency_sum_x": 0.0,
                "dependency_max_x": 0.0,
                "best_chokepoint": 0.0,
                "max_depth": 0,
            },
        )
        entry["anchors"].add(row["anchor_node"])
        entry["dependency_sum_x"] += float(row.get("dependency_max") or 0.0)
        entry["dependency_max_x"] = max(entry["dependency_max_x"], float(row.get("dependency_max") or 0.0))
        entry["best_chokepoint"] = max(entry["best_chokepoint"], float(row.get("chokepoint_score") or 0.0))
        entry["max_depth"] = max(entry["max_depth"], int(row.get("depth") or 0))

    out = []
    for entry in by_node.values():
        out.append(
            {
                "node_id": entry["node_id"],
                "node_type": entry["node_type"],
                "label": entry["label"],
                "anchor_count": len(entry["anchors"]),
                "anchors": sorted(entry["anchors"]),
                "dependency_sum_x": round(entry["dependency_sum_x"], 4),
                "dependency_max_x": round(entry["dependency_max_x"], 4),
                "best_chokepoint": round(entry["best_chokepoint"], 2),
                "max_depth": entry["max_depth"],
            }
        )
    out.sort(key=lambda e: (-e["dependency_sum_x"], -e["best_chokepoint"], e["node_id"]))
    return out


def deep_dependencies(conn, *, limit: int = 25, min_depth: int = 3) -> list[dict[str, Any]]:
    """Top shared deep nodes across all anchors (latest chain version per anchor)."""
    rows = db.fetch_all(
        conn,
        """
        select c.node_id, n.node_type, n.label, c.anchor_node,
               c.chokepoint_score, c.dependency_max, c.depth
          from graph_chokepoint c
          join graph_nodes n on n.node_id = c.node_id
         where c.chain_version = (
                 select cs.chain_version from graph_chain_summary cs
                  where cs.anchor_node = c.anchor_node
                  order by cs.computed_at desc limit 1
               )
           and c.depth >= %s
        """,
        (min_depth,),
    )
    return aggregate(rows)[:limit]
