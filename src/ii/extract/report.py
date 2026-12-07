"""Coverage report for the recursive extraction pipeline.

The report answers the operational questions that matter before scaling a run:
what exists, what has been expanded, why work stopped, and which high-value
nodes are still untouched.
"""

from __future__ import annotations

from typing import Any

from .. import db

HIGH_VALUE_TYPES = ("material", "component", "product", "company")


def collect(conn, *, limit: int = 20) -> dict[str, Any]:
    nodes_by_type = db.fetch_all(
        conn,
        """
        select node_type, count(*) as total,
               count(*) filter (where active) as active
          from graph_nodes
         group by node_type
         order by total desc, node_type
        """,
    )
    coverage = db.fetch_all(
        conn,
        """
        select n.node_type,
               count(*) as total,
               count(*) filter (
                 where exists (
                   select 1 from graph_expansion x
                    where x.node_id = n.node_id and x.status = 'done'
                 )
               ) as expanded
          from graph_nodes n
         group by n.node_type
         order by n.node_type
        """,
    )
    expansion = db.fetch_all(
        conn,
        """
        select extractor, status, count(*) as total
          from graph_expansion
         group by extractor, status
         order by extractor, status
        """,
    )
    stop_reasons = db.fetch_all(
        conn,
        """
        select extractor, status, coalesce(nullif(last_error, ''), '(no reason given)') as reason,
               count(*) as total
          from graph_expansion
         where status in ('skipped', 'failed')
         group by extractor, status, reason
         order by total desc, extractor
         limit %s
        """,
        (limit,),
    )
    edges = db.fetch_all(
        conn,
        """
        select coalesce(extractor, 'seed') as extractor, status, count(*) as total
          from graph_edges
         where valid_to is null
         group by extractor, status
         order by extractor, status
        """,
    )
    sources = db.fetch_all(
        conn,
        """
        select source_type, count(*) as total
          from graph_source_document
         group by source_type
         order by total desc, source_type
        """,
    )
    unexpanded = db.fetch_all(
        conn,
        """
        select n.node_id, n.node_type, n.label
          from graph_nodes n
         where n.node_type = any(%s)
           and not exists (
             select 1 from graph_expansion x
              where x.node_id = n.node_id and x.status = 'done'
           )
         order by n.node_type, n.node_id
         limit %s
        """,
        (list(HIGH_VALUE_TYPES), limit),
    )
    return {
        "nodes_by_type": nodes_by_type,
        "coverage": coverage,
        "expansion": expansion,
        "stop_reasons": stop_reasons,
        "edges": edges,
        "sources": sources,
        "unexpanded": unexpanded,
    }
