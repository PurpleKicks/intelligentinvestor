"""Company exposure, supplier landscapes and product market positions.

The dependency graph answers "what does the product depend on". This module
answers the second question: "who produces that node, how concentrated are they,
and is their position improving?". It deliberately keeps company and geography
nodes out of the primary graph; they appear here.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from psycopg.types.json import Jsonb

from .. import db

log = logging.getLogger(__name__)

# Node types that describe the dependency chain itself. Companies and geographies
# are the *supply landscape* for one of these nodes, not part of the chain picture.
DEPENDENCY_TYPES = (
    "anchor_demand",
    "therapy_area",
    "indication",
    "product",
    "component",
    "material",
    "equipment",
    "service",
    "facility",
    "channel",
    "regulation",
    "trial",
    "patent",
    "platform",
)

COMPANY_ROLES = {"manufactures", "provides_service", "supplies", "depends_on"}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def ensure_company_nodes(conn) -> int:
    """Create a canonical ``company:TICKER`` node for every investable company."""
    companies = db.fetch_all(
        conn,
        "select company_id, ticker, name, archetype from company where ticker is not null",
    )
    created = 0
    with conn.cursor() as cur:
        for company in companies:
            cur.execute(
                """
                insert into graph_nodes (node_id, node_type, label, properties, active)
                values (%s, 'company', %s, %s, true)
                on conflict (node_id) do nothing
                """,
                (
                    f"company:{company['ticker']}",
                    company["name"],
                    Jsonb(
                        {
                            "ticker": company["ticker"],
                            "archetype": company["archetype"],
                            "canonical": True,
                        }
                    ),
                ),
            )
            created += cur.rowcount
    conn.commit()
    return created


def build_exposure(
    conn,
    *,
    chokepoint_threshold: float = 20.0,
    dependency_threshold: float = 0.5,
) -> dict[str, Any]:
    """Persist one graph-qualification row per company.

    A company qualifies when it has a published edge to a dependency node whose
    chokepoint score is at least ``chokepoint_threshold`` or whose path dependency
    is at least ``dependency_threshold``. The rule is intentionally permissive:
    the point is to require a real chain connection, not to pre-rank winners.
    """
    ensure_company_nodes(conn)
    companies = db.fetch_all(
        conn,
        "select company_id, ticker, name from company where ticker is not null",
    )

    best_score: dict[str, float] = {}
    best_dependency: dict[str, float] = {}
    for row in db.fetch_all(
        conn,
        """
        select node_id, max(chokepoint_score) as score, max(dependency_max) as dep
          from graph_chokepoint
         group by node_id
        """,
    ):
        best_score[row["node_id"]] = float(row["score"] or 0)
        best_dependency[row["node_id"]] = float(row["dep"] or 0)

    payload: list[tuple[Any, ...]] = []
    qualified = 0
    for company in companies:
        node_id = f"company:{company['ticker']}"
        edges = db.fetch_all(
            conn,
            """
            select e.src_node_id, e.dst_node_id, e.relation, e.share_pct, e.confidence
              from graph_edges e
              join graph_nodes kind on kind.node_id = e.dst_node_id
             where e.valid_to is null
               and e.status = 'published'
               and e.src_node_id = %s
               and kind.node_type <> 'company'
               and kind.node_type <> 'geography'
            """,
            (node_id,),
        )
        linked: list[dict[str, Any]] = []
        for edge in edges:
            score = best_score.get(edge["dst_node_id"], 0.0)
            dep = best_dependency.get(edge["dst_node_id"], 0.0)
            linked.append(
                {
                    "node_id": edge["dst_node_id"],
                    "relation": edge["relation"],
                    "chokepoint_score": round(score, 2),
                    "dependency_max": round(dep, 4),
                    "share_pct": float(edge["share_pct"]) if edge["share_pct"] is not None else None,
                }
            )
        linked.sort(key=lambda item: item["chokepoint_score"], reverse=True)
        max_score = max((item["chokepoint_score"] for item in linked), default=0.0)
        max_dep = max((item["dependency_max"] for item in linked), default=0.0)
        is_qualified = bool(linked) and (
            max_score >= chokepoint_threshold or max_dep >= dependency_threshold
        )
        if is_qualified:
            qualified += 1
            qualification = "chokepoint" if max_score >= chokepoint_threshold else "dependency"
        elif linked:
            qualification = "below_threshold"
        else:
            qualification = "unmapped"

        chains = sorted(
            {
                row["anchor_node"]
                for row in db.fetch_all(
                    conn,
                    """
                    select distinct c.anchor_node
                      from graph_chain c
                      join graph_chain_edge ce on ce.chain_id = c.chain_id
                      join graph_edges e on e.edge_id = ce.edge_id
                     where e.valid_to is null
                       and (e.src_node_id = %s or e.dst_node_id = %s)
                    """,
                    (node_id, node_id),
                )
            }
        )
        payload.append(
            (
                company["company_id"],
                company["ticker"],
                is_qualified,
                qualification,
                round(max_score, 2) if linked else None,
                round(max_dep, 4) if linked else None,
                Jsonb(linked),
                Jsonb(chains),
            )
        )

    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into graph_company_exposure
              (company_id, ticker, qualified, qualification, best_chokepoint,
               best_dependency, nodes, chains, computed_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s, now())
            on conflict (company_id) do update set
              ticker = excluded.ticker,
              qualified = excluded.qualified,
              qualification = excluded.qualification,
              best_chokepoint = excluded.best_chokepoint,
              best_dependency = excluded.best_dependency,
              nodes = excluded.nodes,
              chains = excluded.chains,
              computed_at = now()
            """,
            payload,
        )
    conn.commit()
    return {
        "companies": len(companies),
        "qualified": qualified,
        "thresholds": {
            "chokepoint": chokepoint_threshold,
            "dependency": dependency_threshold,
        },
    }


def build_positions(conn, *, as_of: date | None = None) -> dict[str, Any]:
    """Derive position rows from published company edges.

    Market share is copied only when the edge carries ``share_pct``. Otherwise the
    position exists as evidence of production, with ``share_basis='not_disclosed'``.
    Revenue and growth are added by the API from the current snapshot so this table
    stays a graph artefact.
    """
    as_of = as_of or date.today()
    rows = db.fetch_all(
        conn,
        """
        select e.src_node_id, e.dst_node_id, e.relation, e.share_pct,
               ev.source_type, ev.source_url, ev.quote, ev.locator,
               kind.node_type
          from graph_edges e
          join graph_nodes kind on kind.node_id = e.dst_node_id
          join graph_evidence ev on ev.evidence_id = e.evidence_id
         where e.valid_to is null
           and e.status = 'published'
           and e.src_node_id like 'company:%%'
           and kind.node_type not in ('company', 'geography')
           and e.relation = any(%s)
        """,
        (list(COMPANY_ROLES),),
    )
    payload: list[tuple[Any, ...]] = []
    for row in rows:
        ticker = row["src_node_id"].split(":", 1)[1]
        company = db.fetch_one(
            conn, "select company_id from company where ticker = %s", (ticker,)
        )
        if not company:
            continue
        payload.append(
            (
                company["company_id"],
                row["dst_node_id"],
                row["relation"],
                float(row["share_pct"]) if row["share_pct"] is not None else None,
                None,
                None,
                None,
                None,
                "edge_share" if row["share_pct"] is not None else "not_disclosed",
                as_of,
                row["source_type"],
                row["source_url"],
                row["quote"],
                row["locator"],
            )
        )
    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into company_product_position
              (company_id, node_id, role, market_share_pct, share_change_pct,
               revenue_usd, revenue_period, growth_yoy, share_basis, as_of,
               source_type, source_url, quote, locator)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (company_id, node_id, as_of) do update set
              role = excluded.role,
              market_share_pct = excluded.market_share_pct,
              share_basis = excluded.share_basis,
              source_type = excluded.source_type,
              source_url = excluded.source_url,
              quote = excluded.quote,
              locator = excluded.locator
            """,
            payload,
        )
    conn.commit()
    return {"positions": len(payload), "as_of": as_of}


def exposure_for(conn, ticker: str) -> dict[str, Any] | None:
    return db.fetch_one(
        conn, "select * from graph_company_exposure where ticker = %s", (ticker.upper(),)
    )


def suppliers(conn, node_id: str) -> dict[str, Any]:
    """Everything the supply-landscape view needs for one dependency node."""
    node = db.fetch_one(conn, "select * from graph_nodes where node_id = %s", (node_id,))
    if not node:
        raise ValueError(f"no node {node_id}")

    geographies = db.fetch_all(
        conn,
        """
        select e.src_node_id as node_id, n.label, e.share_pct, e.criticality,
               e.confidence, ev.source_url, ev.quote, ev.locator
          from graph_edges e
          join graph_nodes n on n.node_id = e.src_node_id
          left join graph_evidence ev on ev.evidence_id = e.evidence_id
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
        select coalesce(c.company_id, e.src_node_id) as company_id,
               coalesce(c.ticker, n.properties->>'ticker', split_part(e.src_node_id, ':', 2)) as ticker,
               coalesce(c.name, n.label) as name, c.archetype,
               (coalesce(n.properties->>'listed', 'true') = 'true') as listed,
               e.relation, e.share_pct, e.confidence,
               ev.source_url, ev.quote, ev.locator
          from graph_edges e
          join graph_nodes n on n.node_id = e.src_node_id
          left join company c on c.ticker = split_part(e.src_node_id, ':', 2)
          left join graph_evidence ev on ev.evidence_id = e.evidence_id
         where e.valid_to is null
           and e.status = 'published'
           and e.dst_node_id = %s
           and n.node_type = 'company'
         order by c.name
        """,
        (node_id,),
    )

    snapshots = {
        row["company_id"]: row for row in db.fetch_all(
            conn,
            """
            select c.company_id, c.ticker,
                   (select v.revenue_ttm from company_valuation v
                     where v.company_id = c.company_id) as revenue_ttm,
                   (select v.fcf_ttm from company_valuation v
                     where v.company_id = c.company_id) as fcf_ttm,
                   (select (v.metrics->>'revenue_growth_yoy')::numeric
                      from company_valuation v
                     where v.company_id = c.company_id) as revenue_growth_yoy
              from company c
            """,
        )
    }
    revenue_total = sum(
        float(snapshots[row["company_id"]]["revenue_ttm"] or 0)
        for row in companies
        if row["company_id"] in snapshots
    )
    for row in companies:
        snapshot = snapshots.get(row["company_id"]) or {}
        revenue = snapshot.get("revenue_ttm")
        row["revenue_ttm"] = revenue
        row["revenue_growth_yoy"] = snapshot.get("revenue_growth_yoy")
        row["revenue_share_proxy_pct"] = (
            round(100.0 * float(revenue) / revenue_total, 1)
            if revenue and revenue_total
            else None
        )
        row["market_share_pct"] = (
            float(row["share_pct"]) if row["share_pct"] is not None else None
        )
        row["share_basis"] = (
            "edge_share"
            if row["share_pct"] is not None
            else "revenue_proxy" if row.get("revenue_share_proxy_pct") is not None else "not_disclosed"
        )

    positions = db.fetch_all(
        conn,
        """
        select p.position_id, p.company_id, p.node_id, p.role,
               p.market_share_pct, p.share_change_pct, p.revenue_usd,
               p.revenue_period,
               coalesce(
                 p.growth_yoy,
                 (v.metrics->>'revenue_growth_yoy')::numeric
               ) as growth_yoy,
               p.share_basis, p.as_of, p.source_type, p.source_url,
               p.quote, p.locator, c.ticker, c.name
          from company_product_position p
          join company c on c.company_id = p.company_id
          left join company_valuation v on v.company_id = p.company_id
         where p.node_id = %s
         order by p.market_share_pct desc nulls last, c.name
        """,
        (node_id,),
    )

    top_share = max(
        [float(row["share_pct"]) for row in geographies]
        + [float(row["market_share_pct"]) for row in companies if row["market_share_pct"] is not None]
        + [float(row["market_share_pct"]) for row in positions if row["market_share_pct"] is not None]
        + [0.0]
    )
    hhi = sum((float(row["share_pct"]) / 100.0) ** 2 for row in geographies) or None
    return {
        "node": node,
        "geographies": geographies,
        "companies": companies,
        "positions": positions,
        "concentration": {
            "top_supplier_share_pct": round(top_share, 2),
            "geography_hhi": round(hhi, 4) if hhi is not None else None,
            "company_count": len(companies),
            "geography_count": len(geographies),
            "note": (
                "Company revenue shares are a proxy: they are only shown when every "
                "major producer is mapped, and are labelled as such. Geography shares "
                "come from the cited edge."
            ),
        },
    }
