"""Bottom-up supply-chain discovery (Phase 4H).

Answers the user's question: are "unmapped" companies actually inside
supply chains we simply have not modelled yet? Mines SEC-extracted
hypothesis edges (company -> candidate component/material, with verbatim
filing quotes), quality-filters boilerplate, clusters candidates across
companies, and classifies each cluster as either attachable to an existing
graph node or a candidate new chain/breakthrough seed. Pipeline (CT.gov)
interventions for graph-unconnected companies are reported alongside.

Breakthrough selection stays human — this layer makes it evidence-fed
instead of brainstormed.
"""

from __future__ import annotations

import re
from typing import Any

from .. import db

_BOILERPLATE = re.compile(
    r"forward[- ]looking|trade secrets?|injunction|defendants?|plaintiffs?|"
    r"litigation|vesting|market criteria|performance criteria|differ materially|"
    r"results could|stock-based compensation|share-based|grant date|"
    r"performance stock units?|restricted stock",
    re.I,
)

# A quote only counts as supply-chain evidence when it names a concrete
# supply noun (not merely "depend on many factors").
_SUPPLY_NOUN = re.compile(
    r"\b(suppliers?|manufacturers?|contract manufactur\w+|raw materials?|"
    r"ingredients?|components?|resins?|membranes?|filters?|polymers?|"
    r"devices?|equipment|third[- ]part(?:y|ies)|single[- ]source|"
    r"active pharmaceutical|excipients?|antibod\w+|cell lines?|chips?|"
    r"syringes?|vials?|closures?|needles?|pumps?|sensors?|motors?|"
    r"compressors?|valves?|tubing|chemistry|reagents?|enzymes?|plasmids?)\b",
    re.I,
)

_GENERIC_SINGLE = {
    "factors",
    "factor",
    "development",
    "availability",
    "circumstances",
    "advisors",
    "consultants",
    "effectiveness",
    "including",
    "such",
    "systems",
    "controls",
    "duration",
    "facts",
    "needs",
    "number",
    "retain",
    "pricing",
    "payors",
    "supply",
    "manufacturers",
    "manufacturer",
    "resources",
    "results",
    "result",
    "operations",
    "business",
    "company",
    "products",
    "services",
    "materials",
    "components",
    "inputs",
    "customers",
    "suppliers",
    "vendors",
    "providers",
    "personnel",
    "employees",
    "management",
    "time",
    "ability",
    "success",
    "risks",
    "risk",
    "costs",
    "cost",
}


def normalize_label(label: str) -> str:
    text = re.sub(r"[^a-z0-9 ]", " ", str(label).lower())
    tokens = []
    for tok in text.split():
        if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        tokens.append(tok)
    return " ".join(sorted(set(tokens)))


def _token_set(label: str) -> set[str]:
    return set(normalize_label(label).split())


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_boilerplate(label: str, quote: str | None) -> bool:
    return bool(_BOILERPLATE.search(label) or (quote and _BOILERPLATE.search(quote)))


def has_supply_signal(quote: str | None) -> bool:
    return bool(quote and _SUPPLY_NOUN.search(quote))


def _label_is_concrete(label: str) -> bool:
    """Require a multi-word specific label ('contract manufacturer',
    'drug substance'); one-word fragments are extractor noise."""
    tokens = [t for t in normalize_label(label).split() if t]
    return len(tokens) >= 2 and not (len(tokens) == 2 and tokens[0] in _GENERIC_SINGLE)


_SERVICE_WORDS = {
    "logistics",
    "warehousing",
    "packaging",
    "distribution",
    "reimbursement",
    "rebate",
    "rebates",
    "investigators",
    "consultants",
    "contractors",
    "authentication",
    "cybersecurity",
    "storage",
    "providers",
    "provider",
    "sites",
    "shipping",
    "shipment",
    "invoicing",
}


def _is_service_candidate(label: str) -> bool:
    return bool(_token_set(label) & _SERVICE_WORDS)


def cluster_candidates(
    edges: list[dict[str, Any]], *, threshold: float = 0.5
) -> list[dict[str, Any]]:
    """Greedy Jaccard clustering of candidate destination labels."""
    clusters: list[dict[str, Any]] = []
    for edge in edges:
        label = edge.get("dst_label") or edge.get("dst_node_id") or ""
        tokens = _token_set(label)
        placed = False
        for cluster in clusters:
            if _jaccard(tokens, cluster["_tokens"]) >= threshold:
                cluster["edges"].append(edge)
                cluster["_tokens"] |= tokens
                placed = True
                break
        if not placed:
            clusters.append({"_tokens": set(tokens), "label": label, "edges": [edge]})
    out = []
    for cluster in clusters:
        companies = sorted({e["src_node_id"].replace("company:", "") for e in cluster["edges"]})
        quotes = [e.get("quote") for e in cluster["edges"] if e.get("quote")][:3]
        out.append(
            {
                "candidate": cluster["label"],
                "normalized": normalize_label(cluster["label"]),
                "companies": companies,
                "company_count": len(companies),
                "edge_count": len(cluster["edges"]),
                "sample_quotes": quotes,
                "edges": cluster["edges"],
                "_tokens": cluster["_tokens"],
            }
        )
    out.sort(key=lambda c: (-c["company_count"], -c["edge_count"], c["candidate"]))
    return out


def _existing_overlap(label: str, node_rows: list[dict[str, Any]]) -> dict[str, Any]:
    tokens = _token_set(label)
    best: tuple[float, dict[str, Any] | None] = (0.0, None)
    for node in node_rows:
        score = _jaccard(tokens, _token_set(node.get("label") or ""))
        # Also try node slug tail (e.g. protein_a_resin -> tokens).
        slug_tail = str(node.get("node_id") or "").split(":", 1)[-1].replace("_", " ")
        score = max(score, _jaccard(tokens, _token_set(slug_tail)))
        if score > best[0]:
            best = (score, node)
    if best[1] is None or best[0] == 0:
        return {"classification": "new_chain_candidate", "best_match": None, "score": 0.0}
    node = best[1]
    return {
        "classification": "attachable" if best[0] >= 0.34 else "new_chain_candidate",
        "best_match": {
            "node_id": node.get("node_id"),
            "label": node.get("label"),
            "node_type": node.get("node_type"),
        },
        "score": round(best[0], 3),
    }


def promotable_clusters(
    clusters: list[dict[str, Any]], *, min_companies: int = 2
) -> list[dict[str, Any]]:
    """Clusters eligible for auto-promotion: attachable to an existing BOM
    node and shared by at least ``min_companies`` distinct companies
    (shared dependency cited in multiple filers' documents is materially
    stronger evidence than a single mention)."""
    return [
        c
        for c in clusters
        if c.get("classification") == "attachable"
        and int(c.get("company_count") or 0) >= min_companies
        and (c.get("best_match") or {}).get("node_id")
    ]


def promote_attachable(conn, *, min_companies: int = 2) -> dict[str, Any]:
    """Publish re-pointed edges for promotable clusters (idempotent).

    For each hypothesis edge in a promotable cluster, insert a *new*
    published edge from the company to the matched existing BOM node,
    citing the original SEC evidence. The hypothesis edge itself is left
    untouched (audit trail). Edges already published to the same target
    are skipped, so weekly re-runs are no-ops once promoted.
    """
    from . import Edge
    from . import store as graph_store

    report = discover(conn)
    promoted = 0
    already = 0
    used_clusters = 0
    for cluster in promotable_clusters(report["clusters"], min_companies=min_companies):
        target = cluster["best_match"]["node_id"]
        used = False
        for edge in cluster.get("edges") or []:
            src = edge["src_node_id"]
            relation = edge["relation"]
            existing = db.fetch_one(
                conn,
                """
                select edge_id from graph_edges
                 where src_node_id = %s and dst_node_id = %s and relation = %s
                   and valid_to is null and status = 'published'
                 limit 1
                """,
                (src, target, relation),
            )
            if existing:
                already += 1
                continue
            if not edge.get("evidence_id"):
                continue
            graph_store.upsert_edge(
                conn,
                Edge(
                    edge_id=None,
                    src_node_id=src,
                    dst_node_id=target,
                    relation=relation,
                    criticality=float(edge.get("criticality") or 1.0),
                    share_pct=edge.get("share_pct"),
                    quantity=edge.get("quantity"),
                    unit=edge.get("unit"),
                    confidence=float(edge.get("confidence") or 0.5),
                    evidence_id=edge["evidence_id"],
                    status="published",
                    properties_json={
                        "promoted_from_hypothesis": True,
                        "candidate_label": cluster.get("candidate"),
                        "candidate_dst": edge.get("dst_node_id"),
                    },
                ),
            )
            promoted += 1
            used = True
        if used:
            used_clusters += 1
    conn.commit()
    return {
        "clusters_promoted": used_clusters,
        "edges_promoted": promoted,
        "edges_already_published": already,
    }


def discover(conn) -> dict[str, Any]:
    """Full discovery report over SEC hypothesis edges + CT.gov pipeline."""
    edges = db.fetch_all(
        conn,
        """
        select e.src_node_id, e.dst_node_id, dn.label as dst_label, e.relation,
               e.criticality, e.confidence, e.status, e.evidence_id,
               e.share_pct, e.quantity, e.unit,
               ev.quote, ev.source_url, ev.locator
          from graph_edges e
          join graph_nodes dn on dn.node_id = e.dst_node_id
          left join graph_evidence ev on ev.evidence_id = e.evidence_id
         where e.valid_to is null
           and e.extractor = 'sec'
           and e.status = 'hypothesis'
           and e.src_node_id like 'company:%'
        """,
    )
    kept = [
        e
        for e in edges
        if _label_is_concrete(e.get("dst_label") or "")
        and not is_boilerplate(e.get("dst_label") or "", e.get("quote"))
        and has_supply_signal(e.get("quote"))
    ]
    clusters = cluster_candidates(kept)

    node_rows = db.fetch_all(
        conn,
        """
        select distinct n.node_id, n.node_type, n.label
          from graph_nodes n
          join graph_edges e on e.valid_to is null and e.status = 'published'
           and (e.src_node_id = n.node_id or e.dst_node_id = n.node_id)
         where n.active and n.node_type <> 'company'
        """,
    )
    clean_clusters = []
    for cluster in clusters:
        overlap = _existing_overlap(cluster["candidate"], node_rows)
        cluster.pop("_tokens", None)
        cluster.update(overlap)
        if cluster["classification"] == "new_chain_candidate" and _is_service_candidate(
            cluster["candidate"]
        ):
            cluster["classification"] = "service_dependency"
        clean_clusters.append(cluster)

    # Pipeline candidates: interventions of companies with no published
    # graph edge into a BOM node (graph-unconnected), future catalyst first.
    pipeline = db.fetch_all(
        conn,
        """
        select p.ticker, p.intervention_name, p.phases, p.overall_status, p.primary_completion_date
          from pipeline_program p
          join company c on c.company_id = p.company_id
         where c.sector_key = 'health_care'
           and not exists (
             select 1 from graph_company_exposure g
              where g.company_id = p.company_id and g.qualified
           )
         order by p.primary_completion_date nulls last, p.ticker
        """,
    )
    product_labels = [n for n in node_rows if n.get("node_type") == "product"]
    from datetime import date as _date

    _today = _date.today()
    _seen_pipe: set[tuple[str, str]] = set()
    pipeline_candidates = []
    for row in pipeline:
        if str(row.get("overall_status") or "").upper() not in {
            "RECRUITING",
            "ACTIVE_NOT_RECRUITING",
            "ENROLLING_BY_INVITATION",
            "NOT_YET_RECRUITING",
        }:
            continue
        pcd = row.get("primary_completion_date")
        if pcd is not None:
            try:
                pcd_date = pcd if hasattr(pcd, "year") else _date.fromisoformat(str(pcd)[:10])
                if (pcd_date - _today).days < -180:
                    continue
            except ValueError:
                continue
        key = (str(row["ticker"]), normalize_label(row["intervention_name"]))
        if key in _seen_pipe:
            continue
        _seen_pipe.add(key)
        overlap = _existing_overlap(row["intervention_name"], product_labels)
        if overlap["classification"] == "new_chain_candidate":
            pipeline_candidates.append(
                {
                    "ticker": row["ticker"],
                    "intervention": row["intervention_name"],
                    "phases": row["phases"],
                    "status": row["overall_status"],
                    "primary_completion_date": str(row["primary_completion_date"])
                    if row.get("primary_completion_date")
                    else None,
                }
            )

    return {
        "sec_hypothesis_edges": len(edges),
        "sec_edges_after_quality_filter": len(kept),
        "clusters": clean_clusters,
        "attachable_clusters": sum(
            1 for c in clean_clusters if c["classification"] == "attachable"
        ),
        "new_chain_clusters": sum(
            1 for c in clean_clusters if c["classification"] == "new_chain_candidate"
        ),
        "service_dependency_clusters": sum(
            1 for c in clean_clusters if c["classification"] == "service_dependency"
        ),
        "pipeline_new_candidates": pipeline_candidates[:40],
        "pipeline_new_candidate_count": len(pipeline_candidates),
        "note": (
            "Hypothesis edges are unreviewed machine extraction. Attachable = candidate label "
            "overlaps an existing BOM node (reviewer can accept + repoint). New-chain = candidate "
            "breakthrough seed requiring human selection (the only subjective step)."
        ),
    }
