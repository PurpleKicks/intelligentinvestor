"""Chokepoint scoring and chain-level summaries.

Score: chokepoint = 100 * Σ w_i * s_i * confidence, where confidence is the minimum
evidence confidence across the sub-scores (a single unsupported claim cannot inflate).

Sub-scores (each 0-1):
  concentration     supplier concentration (HHI / top-3 share)
  substitutability  inverse of qualified alternatives + time to qualify
  capacity_tightness utilization, lead time, shortage status
  switching_cost    regulatory revalidation, audits, redesign cost
  geographic        top-country share + export/political risk
  pricing_power     ability to raise price without losing volume
"""

from __future__ import annotations

from typing import Any

from . import CHOKEPOINT_WEIGHTS


def chokepoint_score(
    sub_scores: dict[str, float],
    confidence: float,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compute the weighted chokepoint score.

    Returns the total plus per-sub-score contributions. Confidence is applied once
    to the whole score (minimum-evidence rule).
    """
    weights = weights or CHOKEPOINT_WEIGHTS
    weighted: dict[str, float] = {}
    total = 0.0
    for name, weight in weights.items():
        s = max(0.0, min(1.0, float(sub_scores.get(name, 0.0))))
        contribution = weight * s
        weighted[name] = round(contribution, 4)
        total += contribution
    total = round(100.0 * total * max(0.0, min(1.0, float(confidence))), 2)
    return {
        "chokepoint_score": total,
        "sub_scores": {
            name: round(max(0.0, min(1.0, float(sub_scores.get(name, 0.0)))), 4) for name in weights
        },
        "weighted": weighted,
        "confidence": round(float(confidence), 4),
    }


def dependency_metrics(
    weights: dict[str, dict[str, float]],
    betweenness_scores: dict[str, float],
) -> dict[str, dict[str, float]]:
    """Merge path-weight dependency metrics with betweenness per node."""
    out: dict[str, dict[str, float]] = {}
    for node, dep in weights.items():
        out[node] = {
            "dependency_max": dep["dependency_max"],
            "dependency_sum": dep["dependency_sum"],
            "betweenness": round(betweenness_scores.get(node, 0.0), 6),
        }
    return out


def chain_summary(
    anchor: str,
    chain_version: str,
    nodes: dict[str, int],
    edges: list[tuple[dict, int]],
    chokepoints: dict[str, dict[str, Any]],
    max_depth_seen: int,
) -> dict[str, Any]:
    """Build the per-chain summary published to graph_chain_summary."""
    top = sorted(chokepoints.items(), key=lambda kv: kv[1]["chokepoint_score"], reverse=True)[:10]
    single_points = [
        {
            "node": node,
            "score": data["chokepoint_score"],
            "depth": nodes.get(node, 0),
            "dependency_max": data.get("dependency_max"),
        }
        for node, data in top
        if data["chokepoint_score"] >= 70
    ]
    countries: set[str] = set()
    materials: set[str] = set()
    for node in nodes:
        if node.startswith("geography:"):
            countries.add(node)
        if node.startswith("material:"):
            materials.add(node)
    scored = [
        data
        for data in chokepoints.values()
        if any(value > 0 for value in data["sub_scores"].values())
    ]
    coverage = round(100.0 * len(scored) / len(chokepoints), 1) if chokepoints else 0.0
    return {
        "anchor_node": anchor,
        "chain_version": chain_version,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "max_depth": max_depth_seen,
        "top_chokepoints": [
            {"node": node, "score": data["chokepoint_score"], "depth": nodes.get(node, 0)}
            for node, data in top
        ],
        "single_points": single_points,
        "countries": sorted(countries),
        "materials": sorted(materials),
        "coverage_pct": coverage,
    }
