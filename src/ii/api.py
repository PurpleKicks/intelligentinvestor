"""Read-only local API for the Phase 2/3 results UI.

Run with:
    uv run uvicorn ii.api:app --reload --port 8000

The API reads Postgres only. It never runs a model or an LLM at request time, so
the frontend is fast and reproducible from the published tables.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import date
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware

from . import __version__, db, fundamentals, peers, valuation

log = logging.getLogger(__name__)

app = FastAPI(title="Intelligent Investor API", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5678",
        "http://127.0.0.1:5678",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@contextmanager
def _connection():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def _rows(conn, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return jsonable_encoder(db.fetch_all(conn, sql, params))


def _row(conn, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    row = db.fetch_one(conn, sql, params)
    return jsonable_encoder(row) if row else None


@app.get("/api/health")
def health() -> dict[str, Any]:
    try:
        with _connection() as conn:
            db.fetch_one(conn, "select 1 as ok")
        return {"ok": True, "version": __version__}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"database unavailable: {exc}") from exc


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    with _connection() as conn:
        counts = _row(
            conn,
            """
            select
              (select count(*) from company) as companies,
              (select count(*) from company_fundamental) as fundamental_rows,
              (select count(*) from company_valuation) as valuations,
              (select count(*) from prices_daily) as price_rows,
              (select count(distinct symbol) from prices_daily) as price_symbols,
              (select max(date) from prices_daily) as latest_price,
              (select count(*) from graph_nodes where active) as graph_nodes,
              (select count(*) from graph_edges where valid_to is null) as graph_edges,
              (select count(*) from graph_edges where valid_to is null and status = 'hypothesis') as review_edges,
              (select count(*) from graph_source_document) as source_documents,
              (select max(as_of) from company_valuation) as valuation_as_of
            """,
        )
        forms = _rows(
            conn,
            """
            select form, count(*) as filings
              from filing
             where form in ('10-K', '10-Q', '20-F', '40-F')
             group by form order by form
            """,
        )
        return {
            "version": __version__,
            "counts": counts,
            "filings": forms,
            "sources": {
                "prices": "yfinance",
                "filings": "SEC EDGAR",
                "minerals": "USGS Mineral Commodity Summaries",
                "drug_labels": "openFDA",
                "macro": "FRED",
            },
        }


@app.get("/api/regime")
def regime() -> list[dict[str, Any]]:
    with _connection() as conn:
        return _rows(
            conn,
            """
            select distinct on (entity)
                   entity, as_of, model_version, state, prob_growing, prob_flat,
                   prob_crashing, crash_prob, drivers, metrics
              from regime_snapshot
             order by entity, as_of desc, created_at desc
            """,
        )


@app.get("/api/chains")
def chains() -> list[dict[str, Any]]:
    with _connection() as conn:
        return _rows(
            conn,
            """
            select distinct on (anchor_node)
                   anchor_node, chain_version, node_count, edge_count, max_depth,
                   top_chokepoints, single_points, countries, materials,
                   coverage_pct, computed_at
              from graph_chain_summary
             order by anchor_node, computed_at desc
            """,
        )


@app.get("/api/chains/{anchor}")
def chain(anchor: str, depth: int = Query(8, ge=1, le=12)) -> dict[str, Any]:
    with _connection() as conn:
        summary = _row(
            conn,
            """
            select * from graph_chain_summary
             where anchor_node = %s
             order by computed_at desc limit 1
            """,
            (anchor,),
        )
        if not summary:
            raise HTTPException(status_code=404, detail=f"no chain for {anchor}")
        version = summary["chain_version"]
        nodes = _rows(
            conn,
            """
            select n.node_id, n.node_type, n.label, n.properties,
                   cp.depth, cp.chokepoint_score, cp.concentration,
                   cp.substitutability, cp.capacity_tightness, cp.switching_cost,
                   cp.geographic, cp.pricing_power, cp.confidence,
                   cp.dependency_max, cp.dependency_sum, cp.betweenness
              from graph_nodes n
              left join graph_chokepoint cp
                on cp.node_id = n.node_id
               and cp.anchor_node = %s
               and cp.chain_version = %s
             where n.node_id in (
               select e.src_node_id from graph_chain c
                 join graph_chain_edge ce on ce.chain_id = c.chain_id
                 join graph_edges e on e.edge_id = ce.edge_id
                where c.anchor_node = %s and c.chain_version = %s
               union
               select e.dst_node_id from graph_chain c
                 join graph_chain_edge ce on ce.chain_id = c.chain_id
                 join graph_edges e on e.edge_id = ce.edge_id
                where c.anchor_node = %s and c.chain_version = %s
             )
             order by cp.depth nulls last, cp.chokepoint_score desc nulls last, n.node_id
            """,
            (anchor, version, anchor, version, anchor, version),
        )
        edges = _rows(
            conn,
            """
            select e.edge_id, e.src_node_id, e.dst_node_id, e.relation,
                   e.criticality, e.share_pct, e.confidence, e.status, e.extractor,
                   ce.depth, ev.source_type, ev.source_url, ev.quote, ev.locator
              from graph_chain c
              join graph_chain_edge ce on ce.chain_id = c.chain_id
              join graph_edges e on e.edge_id = ce.edge_id
              left join graph_evidence ev on ev.evidence_id = e.evidence_id
             where c.anchor_node = %s and c.chain_version = %s
             order by ce.depth, e.edge_id
            """,
            (anchor, version),
        )
        # Keep the endpoint bounded even if a caller asks for a large depth.
        visible = {node["node_id"] for node in nodes if (node.get("depth") or 0) <= depth}
        edges = [
            edge
            for edge in edges
            if edge["src_node_id"] in visible and edge["dst_node_id"] in visible
        ]
        return {"summary": summary, "nodes": nodes, "edges": edges}


@app.get("/api/nodes/{node_id}")
def node(node_id: str) -> dict[str, Any]:
    with _connection() as conn:
        row = _row(conn, "select * from graph_nodes where node_id = %s", (node_id,))
        if not row:
            raise HTTPException(status_code=404, detail=f"no node {node_id}")
        scores = _rows(
            conn,
            """
            select anchor_node, chain_version, chokepoint_score, concentration,
                   substitutability, capacity_tightness, switching_cost, geographic,
                   pricing_power, confidence, dependency_max, dependency_sum, betweenness
              from graph_chokepoint where node_id = %s
             order by chokepoint_score desc
            """,
            (node_id,),
        )
        edges = _rows(
            conn,
            """
            select e.edge_id, e.src_node_id, e.dst_node_id, e.relation,
                   e.criticality, e.share_pct, e.confidence, e.status, e.extractor,
                   ev.source_type, ev.source_url, ev.quote, ev.locator
              from graph_edges e
              left join graph_evidence ev on ev.evidence_id = e.evidence_id
             where e.valid_to is null and (e.src_node_id = %s or e.dst_node_id = %s)
             order by e.edge_id
            """,
            (node_id, node_id),
        )
        return {"node": row, "scores": scores, "edges": edges}


@app.get("/api/companies")
def companies(as_of: date | None = None) -> list[dict[str, Any]]:
    with _connection() as conn:
        snapshots = fundamentals.snapshots(conn, as_of=as_of)
        values = {row["company_id"]: row for row in valuation.latest(conn)}
        output = []
        for snapshot in snapshots:
            value = values.get(snapshot["company_id"])
            item = {
                "company_id": snapshot["company_id"],
                "ticker": snapshot["ticker"],
                "name": snapshot["company"],
                "archetype": snapshot["archetype"],
                "market_cap_bucket": snapshot["market_cap_bucket"],
                "price": snapshot["price"],
                "price_date": snapshot["price_date"],
                "market_cap": snapshot["market_cap"],
                "revenue_ttm": snapshot["revenue_ttm"],
                "revenue_quarter": snapshot["revenue_quarter"],
                "revenue_growth_yoy": snapshot["revenue_growth_yoy"],
                "gross_margin": snapshot["gross_margin"],
                "net_margin": snapshot["net_margin"],
                "fcf": snapshot["fcf"],
            }
            if value:
                item["valuation"] = {
                    "fair_low": value.get("fair_low"),
                    "fair_mid": value.get("fair_mid"),
                    "fair_high": value.get("fair_high"),
                    "ev_sales": value.get("ev_sales"),
                    "pe": value.get("pe"),
                    "fcf_yield": value.get("fcf_yield"),
                    "confidence": value.get("confidence"),
                    "peer_count": value.get("peer_count"),
                    "upside": valuation.upside(snapshot["price"], value.get("fair_mid")),
                    "metrics": value.get("metrics"),
                }
            output.append(item)
        return jsonable_encoder(output)


@app.get("/api/companies/{ticker}")
def company(ticker: str) -> dict[str, Any]:
    ticker = ticker.upper()
    with _connection() as conn:
        row = _row(
            conn,
            """
            select distinct c.company_id, c.cik, c.ticker, c.name, c.sector,
                   c.archetype, c.market_cap_bucket, c.sic_description
              from company c
              join universe_mapping u on u.cik = c.cik
             where c.ticker = %s and u.in_vertical
            """,
            (ticker,),
        )
        if not row:
            raise HTTPException(status_code=404, detail=f"no company {ticker}")
        snapshot_rows = fundamentals.snapshots(conn, ciks=[row["cik"]])
        snapshot = snapshot_rows[0] if snapshot_rows else None
        value = _row(
            conn,
            """
            select v.*, c.ticker, c.name from company_valuation v
              join company c on c.company_id = v.company_id
             where v.company_id = %s
            """,
            (row["company_id"],),
        )
        facts = _rows(
            conn,
            """
            select metric, value, unit, period_end, period_type, form, filed_at
              from company_fundamental
             where cik = %s
               and metric in ('revenue', 'net_income', 'eps_diluted', 'gross_profit',
                              'operating_income', 'fcf')
               and period_type in ('quarter', 'annual')
             order by period_end desc, filed_at desc
             limit 60
            """,
            (row["cik"],),
        )
        peer_data = peers.for_company(conn, row["company_id"])
        graph_node = _row(
            conn,
            "select * from graph_nodes where node_id = %s",
            (f"company:{ticker}",),
        )
        graph_edges = []
        if graph_node:
            graph_edges = _rows(
                conn,
                """
                select e.edge_id, e.src_node_id, e.dst_node_id, e.relation,
                       e.criticality, e.confidence, e.status, e.extractor,
                       ev.quote, ev.locator, ev.source_url
                  from graph_edges e
                  left join graph_evidence ev on ev.evidence_id = e.evidence_id
                 where e.valid_to is null
                   and (e.src_node_id = %s or e.dst_node_id = %s)
                 order by e.edge_id
                """,
                (graph_node["node_id"], graph_node["node_id"]),
            )
        return jsonable_encoder(
            {
                "company": row,
                "snapshot": snapshot,
                "valuation": value,
                "facts": facts,
                "peers": peer_data,
                "graph_node": graph_node,
                "graph_edges": graph_edges,
            }
        )


@app.get("/api/review")
def review(limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
    with _connection() as conn:
        return _rows(
            conn,
            """
            select e.edge_id, e.src_node_id, e.dst_node_id, e.relation,
                   e.criticality, e.confidence, e.extractor, e.created_at,
                   ev.quote, ev.locator, ev.source_url, ev.source_type
              from graph_edges e
              join graph_evidence ev on ev.evidence_id = e.evidence_id
             where e.valid_to is null and e.status = 'hypothesis'
             order by e.confidence desc, e.edge_id
             limit %s
            """,
            (limit,),
        )


@app.get("/api/search")
def search(q: str = Query(min_length=1), limit: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    term = f"%{q.strip()}%"
    with _connection() as conn:
        companies = _rows(
            conn,
            """
            select ticker, name, archetype from company
             where ticker ilike %s or name ilike %s
             order by ticker limit %s
            """,
            (term, term, limit),
        )
        nodes = _rows(
            conn,
            """
            select node_id, node_type, label from graph_nodes
             where node_id ilike %s or label ilike %s
             order by node_type, node_id limit %s
            """,
            (term, term, limit),
        )
        return {"companies": companies, "nodes": nodes}
