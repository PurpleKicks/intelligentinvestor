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


def upsert_edge(conn, edge: Edge, *, close_existing: bool = True, extractor: str | None = None) -> int:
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
               valid_from, valid_to, confidence, evidence_id, status, extractor, properties_json)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                extractor,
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


def fetch_open_edges_touching(conn, node_id: str) -> list[dict]:
    """Open published edges where ``node_id`` is either endpoint."""
    return db.fetch_all(
        conn,
        """
        select src_node_id, dst_node_id, relation
          from graph_edges
         where valid_to is null
           and status = 'published'
           and (src_node_id = %s or dst_node_id = %s)
        """,
        (node_id, node_id),
    )


def get_node(conn, node_id: str) -> dict | None:
    return db.fetch_one(conn, "select * from graph_nodes where node_id = %s", (node_id,))


def ensure_node(conn, node: Node) -> bool:
    """Insert a node if it does not exist. Returns True when a new row was created.

    Existing nodes are never overwritten: extraction must not clobber curated data.
    """
    _validate_node(node)
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_nodes (node_id, node_type, label, properties, active)
            values (%s, %s, %s, %s, %s)
            on conflict (node_id) do nothing
            returning node_id
            """,
            (node.node_id, node.node_type, node.label, Jsonb(node.properties or {}), node.active),
        )
        created = cur.fetchone() is not None
    conn.commit()
    return created


def merge_node_properties(conn, node_id: str, properties: dict[str, Any]) -> None:
    """Shallow-merge new properties into an existing node."""
    if not properties:
        return
    with conn.cursor() as cur:
        cur.execute(
            """
            update graph_nodes
               set properties = properties || %s::jsonb,
                   updated_at = now()
             where node_id = %s
            """,
            (Jsonb(properties), node_id),
        )
    conn.commit()


def promote_node(
    conn,
    old_id: str,
    new_id: str,
    *,
    node_type: str,
    properties: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Move a node to a more specific id/type, preserving every edge.

    Used when a deterministic source (USGS) proves that a generic component is a
    raw material. The operation is transactional: create/merge the target, repoint
    edges, move expansion state, then delete the old node. Edge ids do not change,
    so chain membership and evidence survive the rename.
    """
    if node_type not in NODE_TYPES:
        raise ValueError(f"unknown node_type {node_type!r}")
    old = get_node(conn, old_id)
    if old is None:
        return None
    if old_id == new_id:
        merge_node_properties(conn, old_id, {**(properties or {}), "node_type": node_type})
        with conn.cursor() as cur:
            cur.execute(
                "update graph_nodes set node_type = %s, updated_at = now() where node_id = %s",
                (node_type, old_id),
            )
        conn.commit()
        return get_node(conn, old_id)

    merged_props = {**dict(old.get("properties") or {}), **(properties or {})}
    merged_props["promoted_from"] = old_id
    with conn.transaction():
        existing = get_node(conn, new_id)
        if existing:
            merged_props = {**dict(existing.get("properties") or {}), **merged_props}
            with conn.cursor() as cur:
                cur.execute(
                    """
                    update graph_nodes
                       set node_type = %s, label = %s, properties = %s, active = true,
                           updated_at = now()
                     where node_id = %s
                    """,
                    (node_type, old["label"], Jsonb(merged_props), new_id),
                )
        else:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    insert into graph_nodes (node_id, node_type, label, properties, active)
                    values (%s, %s, %s, %s, true)
                    """,
                    (new_id, node_type, old["label"], Jsonb(merged_props)),
                )

        with conn.cursor() as cur:
            cur.execute(
                "update graph_edges set src_node_id = %s where src_node_id = %s",
                (new_id, old_id),
            )
            cur.execute(
                "update graph_edges set dst_node_id = %s where dst_node_id = %s",
                (new_id, old_id),
            )
            cur.execute(
                "update graph_mineral_fact set material_node_id = %s where material_node_id = %s",
                (new_id, old_id),
            )
            cur.execute("delete from graph_chokepoint where node_id = %s", (old_id,))
            cur.execute(
                """
                insert into graph_expansion
                  (node_id, extractor, status, attempts, last_error, updated_at)
                select %s, extractor, status, attempts, last_error, updated_at
                  from graph_expansion where node_id = %s
                on conflict (node_id, extractor) do update set
                  status = case
                    when graph_expansion.status = 'done' then graph_expansion.status
                    else excluded.status
                  end,
                  attempts = greatest(graph_expansion.attempts, excluded.attempts),
                  last_error = coalesce(excluded.last_error, graph_expansion.last_error),
                  updated_at = now()
                """,
                (new_id, old_id),
            )
            cur.execute("delete from graph_expansion where node_id = %s", (old_id,))
            cur.execute("delete from graph_nodes where node_id = %s", (old_id,))
    conn.commit()
    return get_node(conn, new_id)



def edge_exists(conn, src: str, dst: str, relation: str) -> bool:
    row = db.fetch_one(
        conn,
        "select 1 from graph_edges where src_node_id=%s and dst_node_id=%s and relation=%s limit 1",
        (src, dst, relation),
    )
    return row is not None


def make_evidence_id(source_url: str, locator: str, quote: str) -> str:
    digest = hashlib.sha256(f"{source_url}|{locator}|{quote}".encode()).hexdigest()[:24]
    return f"ev:{digest}"


def record_extraction_evidence(
    conn,
    *,
    source_type: str,
    source_url: str,
    quote: str,
    locator: str,
    properties: dict[str, Any] | None = None,
) -> str:
    """Insert evidence for an extracted claim and return its deterministic id."""
    evidence_id = make_evidence_id(source_url, locator, quote)
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_evidence
              (evidence_id, source_type, source_url, quote, locator, properties_json)
            values (%s, %s, %s, %s, %s, %s)
            on conflict (evidence_id) do nothing
            """,
            (
                evidence_id,
                source_type,
                source_url,
                quote,
                locator,
                Jsonb(properties or {}),
            ),
        )
    conn.commit()
    return evidence_id


def record_source_document(
    conn,
    *,
    doc_id: str,
    source_type: str,
    url: str,
    title: str | None,
    sha256: str,
    relative_path: str | None,
    metadata: dict[str, Any] | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_source_document
              (doc_id, source_type, url, title, sha256, relative_path, metadata)
            values (%s, %s, %s, %s, %s, %s, %s)
            on conflict (doc_id) do update set
              retrieved_at = now(),
              metadata = excluded.metadata
            """,
            (doc_id, source_type, url, title, sha256, relative_path, Jsonb(metadata or {})),
        )
    conn.commit()


# These extracts are source-of-truth observations, so a re-parse replaces the
# previous output instead of layering a second version on top of it. Hypothesis
# sources (SEC/LLM) only replace unreviewed candidates; curated edges survive.
AUTO_PUBLISHED_EXTRACTORS = frozenset({"usgs", "openfda"})


def invalidate_extracted(
    conn,
    node_id: str,
    extractor: str,
    *,
    node_type: str | None = None,
) -> int:
    """Close open edges this extractor previously produced for ``node_id``.

    Deterministic extractors replace their published output on a re-parse. Sources
    that propose hypotheses only replace unreviewed candidates, never accepted edges.
    New edges carry an ``expanded_node`` marker so they are replaced by the expansion
    that produced them; the fallback handles rows written before the marker existed.
    """
    replace_published = extractor in AUTO_PUBLISHED_EXTRACTORS
    with conn.cursor() as cur:
        cur.execute(
            """
            update graph_edges
               set valid_to = current_date
             where valid_to is null
               and extractor = %s
               and properties_json->>'expanded_node' = %s
            """,
            (extractor, node_id),
        )
        closed = cur.rowcount
        if closed == 0:
            status_filter = "" if replace_published else "and status = 'hypothesis'"
            if extractor == "openfda" and node_type == "component":
                # A component expansion owns the manufacturer link, not the
                # product -> ingredient link produced by a product expansion.
                scope = "and dst_node_id = %s and relation = 'manufactures'"
                params: tuple[Any, ...] = (extractor, node_id)
            else:
                scope = "and (src_node_id = %s or dst_node_id = %s)"
                params = (extractor, node_id, node_id)
            cur.execute(
                f"""
                update graph_edges
                   set valid_to = current_date
                 where valid_to is null
                   and extractor = %s
                   {scope}
                   {status_filter}
                """,
                params,
            )
            closed = cur.rowcount
    conn.commit()
    return closed


def invalidate_hypotheses(conn, node_id: str, extractor: str) -> int:
    """Backward-compatible alias for :func:`invalidate_extracted`."""
    return invalidate_extracted(conn, node_id, extractor)


def expansion_state(conn, node_id: str, extractor: str) -> str | None:
    row = db.fetch_one(
        conn,
        "select status from graph_expansion where node_id = %s and extractor = %s",
        (node_id, extractor),
    )
    return row["status"] if row else None


def mark_expansion(
    conn,
    node_id: str,
    extractor: str,
    status: str,
    *,
    error: str | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_expansion (node_id, extractor, status, attempts, last_error, updated_at)
            values (%s, %s, %s, 1, %s, now())
            on conflict (node_id, extractor) do update set
              status = excluded.status,
              attempts = graph_expansion.attempts + 1,
              last_error = excluded.last_error,
              updated_at = now()
            """,
            (node_id, extractor, status, error),
        )
    conn.commit()
