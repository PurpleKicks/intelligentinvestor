"""Persistent graph store: nodes, edges, evidence."""

from __future__ import annotations

import hashlib
import logging
from datetime import date
from typing import Any

from psycopg.types.json import Jsonb

from .. import db
from . import NODE_TYPES, RELATIONS, STATUSES, Edge, Evidence, Node

log = logging.getLogger(__name__)


def _validate_node(node: Node) -> None:
    if node.node_type not in NODE_TYPES:
        raise ValueError(f"unknown node_type {node.node_type!r}")


def _validate_edge(edge: Edge) -> None:
    if edge.relation not in RELATIONS:
        raise ValueError(f"unknown relation {edge.relation!r}")
    if edge.status not in STATUSES:
        raise ValueError(f"unknown status {edge.status!r}")
    if not 0.0 <= edge.criticality <= 1.0:
        raise ValueError("criticality must be between 0 and 1")
    if edge.share_pct is not None and not 0.0 <= edge.share_pct <= 100.0:
        raise ValueError("share_pct must be between 0 and 100")
    if not 0.0 <= edge.confidence <= 1.0:
        raise ValueError("confidence must be between 0 and 1")


def upsert_node(conn, node: Node) -> None:
    _validate_node(node)
    props = node.properties or {}
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_nodes (node_id, node_type, label, properties, active, updated_at)
            values (%s, %s, %s, %s, %s, now())
            on conflict (node_id) do update set
              node_type = excluded.node_type,
              label = excluded.label,
              properties = excluded.properties,
              active = excluded.active,
              updated_at = now()
            """,
            (node.node_id, node.node_type, node.label, Jsonb(props), node.active),
        )
    conn.commit()


def upsert_evidence(conn, evidence: Evidence) -> None:
    h = (
        evidence.source_fact_hash
        or hashlib.sha256((evidence.source_url + evidence.quote).encode()).hexdigest()
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_evidence
              (evidence_id, source_type, source_url, quote, locator, source_fact_hash, properties_json)
            values (%s, %s, %s, %s, %s, %s, %s)
            on conflict (evidence_id) do update set
              source_type = excluded.source_type,
              source_url = excluded.source_url,
              quote = excluded.quote,
              locator = excluded.locator,
              source_fact_hash = excluded.source_fact_hash,
              properties_json = excluded.properties_json
            """,
            (
                evidence.evidence_id,
                evidence.source_type,
                evidence.source_url,
                evidence.quote,
                evidence.locator,
                h,
                Jsonb(evidence.properties_json or {}),
            ),
        )
    conn.commit()


def _edge_status(edge: Edge) -> str:
    if edge.evidence_id is None:
        return "hypothesis"
    return edge.status or "published"


def upsert_edge(conn, edge: Edge, *, close_existing: bool = True) -> int:
    """Insert an edge. Returns the new edge_id.

    If `close_existing`, any open (valid_to is null) edge with the same
    (src, dst, relation) is closed first, enforcing immutability.
    """
    _validate_edge(edge)
    status = _edge_status(edge)
    if status == "published" and edge.evidence_id is None:
        raise ValueError("published edges require an evidence_id")

    if close_existing:
        with conn.cursor() as cur:
            cur.execute(
                """
                update graph_edges
                   set valid_to = current_date
                 where src_node_id = %s
                   and dst_node_id = %s
                   and relation = %s
                   and valid_to is null
                """,
                (edge.src_node_id, edge.dst_node_id, edge.relation),
            )

    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_edges
              (src_node_id, dst_node_id, relation, criticality, share_pct, quantity, unit,
               valid_from, valid_to, confidence, evidence_id, status, properties_json)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            returning edge_id
            """,
            (
                edge.src_node_id,
                edge.dst_node_id,
                edge.relation,
                edge.criticality,
                edge.share_pct,
                edge.quantity,
                edge.unit,
                edge.valid_from or date.today(),
                edge.valid_to,
                edge.confidence,
                edge.evidence_id,
                status,
                Jsonb(edge.properties_json or {}),
            ),
        )
        row = cur.fetchone()
    conn.commit()
    return int(row["edge_id"])


def open_edges(conn, src_node_id: str | None = None) -> list[dict]:
    sql = "select * from graph_edges where valid_to is null"
    params: list[Any] = []
    if src_node_id:
        sql += " and src_node_id = %s"
        params.append(src_node_id)
    return db.fetch_all(conn, sql, tuple(params))


def edge_exists(conn, src: str, dst: str, relation: str) -> bool:
    row = db.fetch_one(
        conn,
        "select 1 from graph_edges where src_node_id=%s and dst_node_id=%s and relation=%s limit 1",
        (src, dst, relation),
    )
    return row is not None
