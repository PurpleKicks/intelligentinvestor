"""End-to-end chain computation: traverse, score, persist chokepoints."""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from .. import db
from . import scoring
from . import traversal as T


def compute_chain(
    conn,
    anchor_node: str,
    chain_version: str,
    *,
    max_depth: int = 6,
    demand_weight: float = 1.0,
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Traverse upstream from anchor, score chokepoints, persist results.

    Returns the chain summary dict.
    """
    trav = T.traverse_upstream(conn, anchor_node, max_depth=max_depth)
    dep = T.path_weights(trav, anchor_demand_weight=demand_weight)
    bet = T.betweenness(trav)
    metrics_by_node = scoring.dependency_metrics(dep, bet)

    chokepoints: dict[str, dict[str, Any]] = {}
    for node, depth in trav["nodes"].items():
        if node == anchor_node:
            continue
        metrics = metrics_by_node[node]
        evidence = _evidence_inputs(conn, node)
        sub_scores = _sub_scores(_node_properties(conn, node), evidence)
        # Confidence: minimum evidence confidence on the edges feeding this node.
        confs = _incoming_confidences(trav, node)
        confidence = min(confs) if confs else 0.5

        result = scoring.chokepoint_score(sub_scores, confidence, weights)
        result["dependency_max"] = metrics["dependency_max"]
        result["dependency_sum"] = metrics["dependency_sum"]
        result["betweenness"] = metrics["betweenness"]
        result["depth"] = depth
        result["inputs"] = evidence
        chokepoints[node] = result

        # Persist per-node chokepoint.
        store_upsert_chokepoint(conn, node, anchor_node, chain_version, result, metrics, depth)

    summary = scoring.chain_summary(
        anchor_node,
        chain_version,
        trav["nodes"],
        trav["edges"],
        chokepoints,
        trav["max_depth_seen"],
    )
    store_chain_edges(conn, anchor_node, chain_version, trav, dep)
    store_upsert_chain_summary(conn, summary)
    conn.commit()
    return summary


def _node_properties(conn, node_id: str) -> dict[str, Any]:
    row = db.fetch_one(conn, "select properties from graph_nodes where node_id = %s", (node_id,))
    return dict(row["properties"]) if row else {}


def _evidence_inputs(conn, node_id: str) -> dict[str, Any]:
    """Measured concentration instead of a missing hand-set property.

    Geography shares are real cited observations (for example USGS production
    shares). Company market shares are only used when they are explicit; no
    revenue proxy is allowed to masquerade as a share here.
    """
    geographies = db.fetch_all(
        conn,
        """
        select e.src_node_id, e.share_pct, e.confidence
          from graph_edges e
          join graph_nodes n on n.node_id = e.src_node_id
         where e.valid_to is null
           and e.dst_node_id = %s
           and n.node_type = 'geography'
           and e.share_pct is not null
         order by e.share_pct desc
        """,
        (node_id,),
    )
    companies = db.fetch_all(
        conn,
        """
        select company_id, market_share_pct
          from company_product_position
         where node_id = %s
           and market_share_pct is not null
         order by market_share_pct desc
        """,
        (node_id,),
    )
    geography_shares = [float(row["share_pct"]) for row in geographies]
    company_shares = [float(row["market_share_pct"]) for row in companies]
    all_shares = geography_shares + company_shares
    return {
        "geography_count": len(geography_shares),
        "company_count": len(company_shares),
        "top_geography_share_pct": round(max(geography_shares), 2) if geography_shares else None,
        "top_company_share_pct": round(max(company_shares), 2) if company_shares else None,
        "top_supplier_share_pct": round(max(all_shares), 2) if all_shares else None,
        "geography_hhi": round(
            sum((share / 100.0) ** 2 for share in geography_shares), 4
        )
        if geography_shares
        else None,
        "company_hhi": round(sum((share / 100.0) ** 2 for share in company_shares), 4)
        if company_shares
        else None,
    }


def _sub_scores(props: dict[str, Any], evidence: dict[str, Any] | None = None) -> dict[str, float]:
    """Map structured properties and measured shares to the six 0-1 sub-scores.

    The property wins when the analyst set it explicitly. Otherwise a measured
    top-supplier share is used, so a node with a 93% country share is not scored
    as if concentration were unknown. Missing evidence still scores 0: absence of
    evidence must never look like a chokepoint.
    """
    evidence = evidence or {}
    top_share = evidence.get("top_supplier_share_pct")
    top_geography = evidence.get("top_geography_share_pct")
    hhi = evidence.get("geography_hhi") or evidence.get("company_hhi")
    concentration = props.get("concentration")
    if concentration is None and top_share is not None:
        concentration = max(float(top_share) / 100.0, float(hhi or 0.0))
    geographic = props.get("geographic_concentration")
    if geographic is None and top_geography is not None:
        geographic = float(top_geography) / 100.0

    substitutability = props.get("substitutability")
    qualification_months = props.get("qualification_months")
    return {
        "concentration": _clamp(concentration if concentration is not None else 0.0),
        "substitutability": 0.0 if substitutability is None else 1.0 - _clamp(substitutability),
        "capacity_tightness": _clamp(props.get("capacity_tightness", 0.0)),
        "switching_cost": 0.0 if qualification_months is None else min(float(qualification_months) / 24.0, 1.0),
        "geographic": _clamp(geographic if geographic is not None else 0.0),
        "pricing_power": _clamp(props.get("pricing_power", 0.0)),
    }


def _clamp(value: Any) -> float:
    return max(0.0, min(1.0, float(value)))


def _incoming_confidences(trav: dict[str, Any], node: str) -> list[float]:
    """Evidence confidence on every edge feeding ``node`` in traversal direction."""
    edge_dirs = trav["edge_dirs"]
    confs: list[float] = []
    for edge, _ in trav["edges"]:
        _, to_node = (
            (edge["src_node_id"], edge["dst_node_id"])
            if edge_dirs[edge["edge_id"]] == "forward"
            else (edge["dst_node_id"], edge["src_node_id"])
        )
        if to_node == node:
            confs.append(float(edge["confidence"]))
    return confs


def store_chain_edges(
    conn,
    anchor_node: str,
    chain_version: str,
    trav: dict[str, Any],
    dep: dict[str, dict[str, float]],
) -> None:
    """Persist which edges belong to this chain and at what depth."""
    chain_id = f"{anchor_node}:{chain_version}"
    edge_dirs = trav["edge_dirs"]
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_chain (chain_id, anchor_node, chain_version, max_depth)
            values (%s, %s, %s, %s)
            on conflict (chain_id) do update set max_depth = excluded.max_depth
            """,
            (chain_id, anchor_node, chain_version, trav["max_depth"]),
        )
        cur.execute("delete from graph_chain_edge where chain_id = %s", (chain_id,))
        for edge, depth in trav["edges"]:
            direction = edge_dirs[edge["edge_id"]]
            _, to_node = (
                (edge["src_node_id"], edge["dst_node_id"])
                if direction == "forward"
                else (edge["dst_node_id"], edge["src_node_id"])
            )
            weight = dep.get(to_node, {}).get("dependency_max", 0.0)
            cur.execute(
                """
                insert into graph_chain_edge (chain_id, edge_id, depth, path_weight)
                values (%s, %s, %s, %s)
                on conflict (chain_id, edge_id) do update set
                  depth = excluded.depth,
                  path_weight = excluded.path_weight
                """,
                (chain_id, edge["edge_id"], depth, weight),
            )


def store_upsert_chokepoint(
    conn,
    node_id: str,
    anchor_node: str,
    chain_version: str,
    score: dict[str, Any],
    metrics: dict[str, float],
    depth: int,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_chokepoint
              (node_id, anchor_node, chain_version, chokepoint_score,
               concentration, substitutability, capacity_tightness, switching_cost,
               geographic, pricing_power, confidence, dependency_max, dependency_sum,
               betweenness, depth, inputs, computed_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
            on conflict (node_id, anchor_node, chain_version) do update set
              chokepoint_score = excluded.chokepoint_score,
              concentration = excluded.concentration,
              substitutability = excluded.substitutability,
              capacity_tightness = excluded.capacity_tightness,
              switching_cost = excluded.switching_cost,
              geographic = excluded.geographic,
              pricing_power = excluded.pricing_power,
              confidence = excluded.confidence,
              dependency_max = excluded.dependency_max,
              dependency_sum = excluded.dependency_sum,
              betweenness = excluded.betweenness,
              depth = excluded.depth,
              inputs = excluded.inputs,
              computed_at = now()
            """,
            (
                node_id,
                anchor_node,
                chain_version,
                score["chokepoint_score"],
                score["sub_scores"]["concentration"],
                score["sub_scores"]["substitutability"],
                score["sub_scores"]["capacity_tightness"],
                score["sub_scores"]["switching_cost"],
                score["sub_scores"]["geographic"],
                score["sub_scores"]["pricing_power"],
                score["confidence"],
                metrics["dependency_max"],
                metrics["dependency_sum"],
                metrics["betweenness"],
                depth,
                Jsonb(score.get("inputs") or {}),
            ),
        )


def store_upsert_chain_summary(conn, summary: dict[str, Any]) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_chain_summary
              (anchor_node, chain_version, node_count, edge_count, max_depth,
               top_chokepoints, single_points, countries, materials, coverage_pct, computed_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
            on conflict (anchor_node, chain_version) do update set
              node_count = excluded.node_count,
              edge_count = excluded.edge_count,
              max_depth = excluded.max_depth,
              top_chokepoints = excluded.top_chokepoints,
              single_points = excluded.single_points,
              countries = excluded.countries,
              materials = excluded.materials,
              coverage_pct = excluded.coverage_pct,
              computed_at = now()
            """,
            (
                summary["anchor_node"],
                summary["chain_version"],
                summary["node_count"],
                summary["edge_count"],
                summary["max_depth"],
                Jsonb(summary["top_chokepoints"]),
                Jsonb(summary["single_points"]),
                Jsonb(summary["countries"]),
                Jsonb(summary["materials"]),
                summary["coverage_pct"],
            ),
        )
