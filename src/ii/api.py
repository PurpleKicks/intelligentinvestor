"""Local API for the Phase 2/3 results UI.

Run with:
    uv run uvicorn ii.api:app --reload --port 8000

GET endpoints read Postgres only and never run a model or an LLM at request time,
so the frontend is fast and reproducible from the published tables. The two POST
review endpoints only change an edge's review status; they never alter evidence.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from dataclasses import asdict as _asdict
from datetime import date
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware

from . import __version__, db, fundamentals, peers, refresh, sectors, valuation
from .graph import deep as graph_deep
from .graph import discover as graph_discover
from .graph import landscape as graph_landscape
from .master_portfolio import latest_master
from .oversubscription import company_detail as oversubscription_detail
from .oversubscription import summary as oversubscription_summary
from .portfolio import latest_snapshot, snapshot_history
from .ranking import latest_ranking
from .sector_portfolio import latest_subportfolio
from .sector_portfolio import performance as sector_performance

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
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _autonomous_refresh_on_open() -> None:
    # Opening the app checks staleness and refreshes decisions in the
    # background (src/ii/refresh.py). Read endpoints stay read-only.
    try:
        refresh.maybe_start_auto_refresh()
    except Exception:
        log.exception("auto-refresh startup check failed")


@app.get("/api/refresh/status")
def refresh_status() -> dict[str, Any]:
    with _connection() as conn:
        return refresh.status(conn)


@app.post("/api/refresh")
def refresh_now() -> dict[str, Any]:
    started = refresh.maybe_start_auto_refresh(force=True)
    with _connection() as conn:
        payload = refresh.status(conn)
    payload["started"] = started
    return payload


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


def _money(value: Any) -> str:
    if value is None:
        return "—"
    number = float(value)
    if abs(number) >= 1e12:
        return f"${number / 1e12:,.2f}T"
    if abs(number) >= 1e9:
        return f"${number / 1e9:,.2f}B"
    if abs(number) >= 1e6:
        return f"${number / 1e6:,.2f}M"
    return f"${number:,.0f}"


def _risk_observations(
    snapshot: dict[str, Any],
    value: dict[str, Any] | None,
    regime_rows: list[dict[str, Any]],
    graph_scores: list[dict[str, Any]],
) -> dict[str, Any]:
    """Explain company-specific and market risk inputs without a composite score."""
    metrics = (value or {}).get("metrics") or {}
    observations: list[dict[str, Any]] = []

    def add(
        key: str,
        label: str,
        active: bool,
        detail: str,
        threshold: str,
    ) -> None:
        observations.append(
            {
                "key": key,
                "label": label,
                "active": active,
                "detail": detail,
                "threshold": threshold,
            }
        )

    fcf = snapshot.get("fcf")
    add(
        "negative_fcf",
        "Negative free cash flow",
        fcf is not None and float(fcf) < 0,
        f"TTM free cash flow {_money(fcf)}",
        "TTM free cash flow < 0",
    )
    runway = metrics.get("cash_runway_years")
    add(
        "short_runway",
        "Cash runway below two years",
        runway is not None and float(runway) < 2,
        f"{float(runway):.2f} years at the current annual burn"
        if runway is not None
        else "No negative operating cash flow, so runway is not applicable",
        "cash runway < 2.0 years",
    )
    margin = snapshot.get("operating_margin")
    add(
        "negative_margin",
        "Negative operating margin",
        margin is not None and float(margin) < 0,
        f"TTM operating margin {100 * float(margin):.2f}%" if margin is not None else "No margin",
        "operating margin < 0",
    )
    growth = snapshot.get("revenue_growth_yoy")
    add(
        "revenue_decline",
        "Revenue shrinking year over year",
        growth is not None and float(growth) < 0,
        f"Latest quarter growth {100 * float(growth):.2f}%" if growth is not None else "No growth",
        "revenue growth < 0",
    )

    for row in regime_rows:
        entity = str(row.get("entity"))
        if entity not in {"market", "healthcare", "biotech"}:
            continue
        crash = row.get("crash_prob")
        if crash is None:
            crash = row.get("prob_crashing")
        state = str(row.get("state") or "unknown")
        active = state == "crashing" or (crash is not None and float(crash) >= 0.5)
        detail = f"state {state}"
        if crash is not None:
            detail += f", crash probability {100 * float(crash):.1f}%"
        add(
            f"regime_{entity}",
            f"{entity.title()} regime",
            active,
            detail,
            "state = crashing or crash probability >= 50%",
        )

    company_ev_sales = metrics.get("company_ev_sales")
    peer_median = (metrics.get("peer_medians") or {}).get("ev_sales")
    add(
        "multiple_above_peers",
        "EV/Sales above the peer median",
        company_ev_sales is not None
        and peer_median is not None
        and float(company_ev_sales) > float(peer_median),
        f"{float(company_ev_sales):.2f}x vs peer median {float(peer_median):.2f}x"
        if company_ev_sales is not None and peer_median is not None
        else "EV/Sales or peer median unavailable",
        "company EV/Sales > peer median EV/Sales",
    )

    fair_mid = (value or {}).get("fair_mid")
    upside = valuation.upside(snapshot.get("price"), fair_mid)
    add(
        "above_peer_fair_value",
        "Trades above the peer fair-value range",
        upside is not None and float(upside) < -0.25,
        f"{100 * float(upside):.1f}% versus peer fair mid" if upside is not None else "No fair value",
        "upside < -25%",
    )

    if graph_scores:
        best = max(graph_scores, key=lambda row: float(row.get("chokepoint_score") or 0))
        score = float(best.get("chokepoint_score") or 0)
        add(
            "chokepoint_exposure",
            "Own chokepoint score",
            score >= 50,
            f"{score:.0f}/100 in {best.get('anchor_node')}",
            "chokepoint score >= 50",
        )
    else:
        add(
            "chokepoint_exposure",
            "Own chokepoint score",
            False,
            "No graph node or chain position for this company yet",
            "chokepoint score >= 50",
        )

    status = metrics.get("valuation_status")
    add(
        "no_peer_value",
        "No peer-multiple fair value",
        fair_mid is None,
        f"Valuation status: {status or 'not built'}",
        "fair value is null (clinical stage or missing inputs)",
    )

    return {
        "observations": observations,
        "active_count": sum(1 for item in observations if item["active"]),
        "note": (
            "Observations with explicit thresholds, not a composite risk score. "
            "A blended score is a Phase 4 decision."
        ),
    }


def _yahoo_url(ticker: str | None) -> str | None:
    if not ticker:
        return None
    return f"https://finance.yahoo.com/quote/{ticker.upper()}"


def _regime_rows(conn, sector: str | None = None) -> list[dict[str, Any]]:
    rows = _rows(
        conn,
        """
        select distinct on (entity)
               entity, as_of, model_version, state, prob_growing, prob_flat,
               prob_crashing, crash_prob, drivers, metrics
          from regime_snapshot
         order by entity, as_of desc, created_at desc
        """,
    )
    for row in rows:
        metrics = row.get("metrics") or {}
        row["level"] = metrics.get("level") or "market"
        row["level_label"] = metrics.get("level_label")
        row["parent"] = metrics.get("parent")
        row["sector_key"] = metrics.get("sector_key")
        row["label"] = metrics.get("label") or row["entity"]
        row["transition_matrix"] = metrics.get("transition_matrix")
        row["empirical_transitions"] = metrics.get("empirical_transitions")
        row["expected_duration_weeks"] = metrics.get("expected_duration_weeks")
        row["state_definitions"] = metrics.get("state_definitions")
        row["drivers_detail"] = metrics.get("drivers_detail")
        row["crash_model_note"] = metrics.get("crash_model_note")
    if sector:
        key = "health_care" if sector in {"healthcare", "health-care"} else sector
        rows = [
            row
            for row in rows
            if row.get("level") == "market" or row.get("sector_key") == key
        ]
    order = {"market": 0, "sector": 1, "context": 2}
    return sorted(rows, key=lambda row: order.get(str(row.get("level")), 3))


def _company_rows(
    conn, *, sector: str | None = None, as_of: date | None = None
) -> list[dict[str, Any]]:
    snapshots = fundamentals.snapshots(conn, as_of=as_of)
    values = {row["company_id"]: row for row in valuation.latest(conn)}
    exposures = {
        row["company_id"]: row
        for row in db.fetch_all(conn, "select * from graph_company_exposure")
    }
    sector_by_id = {
        row["company_id"]: row
        for row in db.fetch_all(
            conn, "select company_id, sector_key, name, ticker from company"
        )
    }
    output = []
    for snapshot in snapshots:
        company_id = snapshot["company_id"]
        sector_row = sector_by_id.get(company_id) or {}
        sector_key = sector_row.get("sector_key")
        if sector and sector_key != ("health_care" if sector in {"healthcare", "health-care"} else sector):
            continue
        value = values.get(company_id)
        metrics = (value or {}).get("metrics") or {}
        exposure = exposures.get(company_id) or {}
        item = {
            "company_id": company_id,
            "ticker": snapshot["ticker"],
            "name": snapshot["company"],
            "archetype": snapshot["archetype"],
            "sector_key": sector_key,
            "market_cap_bucket": snapshot["market_cap_bucket"],
            "price": snapshot["price"],
            "price_date": snapshot["price_date"],
            "market_cap": snapshot["market_cap"],
            "enterprise_value": snapshot["enterprise_value"],
            "total_debt": snapshot["total_debt"],
            "cash": snapshot["cash"],
            "operating_cash_flow": snapshot["operating_cash_flow"],
            "cash_runway_years": metrics.get("cash_runway_years"),
            "revenue_ttm": snapshot["revenue_ttm"],
            "revenue_quarter": snapshot["revenue_quarter"],
            "revenue_growth_yoy": snapshot["revenue_growth_yoy"],
            "gross_margin": snapshot["gross_margin"],
            "net_margin": snapshot["net_margin"],
            "fcf": snapshot["fcf"],
            "yahoo_url": _yahoo_url(snapshot["ticker"]),
            "graph": exposure or None,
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
                "status": metrics.get("valuation_status"),
                "note": metrics.get("valuation_note"),
                "method_count": len(metrics.get("methods") or {}),
                "methods": metrics.get("methods") or {},
                "allowed_methods": metrics.get("allowed_methods") or [],
                "peer_set_method": metrics.get("peer_set_method"),
                "peer_set_weak": metrics.get("peer_set_weak"),
                "trend": metrics.get("trend"),
                "reverse_dcf": metrics.get("reverse_dcf"),
                "risk_flags": metrics.get("risk_flags") or [],
                "composite": metrics.get("composite"),
                "confidence_detail": metrics.get("confidence_detail"),
            }
        output.append(item)
    return jsonable_encoder(output)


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


@app.get("/api/sectors")
def sector_index() -> list[dict[str, Any]]:
    with _connection() as conn:
        return jsonable_encoder(sectors.list_sectors(conn))


@app.get("/api/regime")
def regime(sector: str | None = None) -> list[dict[str, Any]]:
    with _connection() as conn:
        return _regime_rows(conn, sector=sector)


@app.get("/api/chains")
def chains(sector: str | None = Query(None)) -> list[dict[str, Any]]:
    with _connection() as conn:
        return _rows(
            conn,
            """
            select distinct on (cs.anchor_node)
                   cs.anchor_node, cs.chain_version, cs.node_count, cs.edge_count, cs.max_depth,
                   cs.top_chokepoints, cs.single_points, cs.countries, cs.materials,
                   cs.coverage_pct, cs.computed_at
              from graph_chain_summary cs
              join graph_nodes a on a.node_id = cs.anchor_node
             where (%s::text is null or a.properties->>'sector' = %s::text)
             order by cs.anchor_node, cs.computed_at desc
            """,
            (sector, sector),
        )


@app.get("/api/chains/{anchor}")
def chain(
    anchor: str,
    depth: int = Query(8, ge=1, le=12),
    view: str = Query("dependency", pattern="^(dependency|full)$"),
) -> dict[str, Any]:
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
                   cp.dependency_max, cp.dependency_sum, cp.betweenness, cp.inputs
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
        if view == "dependency":
            nodes = [
                node
                for node in nodes
                if node["node_type"] in graph_landscape.DEPENDENCY_TYPES
            ]
        visible = {node["node_id"] for node in nodes if (node.get("depth") or 0) <= depth}
        edges = [
            edge
            for edge in edges
            if edge["src_node_id"] in visible and edge["dst_node_id"] in visible
        ]
        return {"summary": summary, "nodes": nodes, "edges": edges, "view": view}


@app.get("/api/graph/deep")
def graph_deep_nodes(limit: int = Query(25, ge=1, le=200), min_depth: int = Query(3, ge=0, le=12)) -> dict[str, Any]:
    """Deepest shared dependencies across all anchors in the unified graph."""
    with _connection() as conn:
        nodes = graph_deep.deep_dependencies(conn, limit=limit, min_depth=min_depth)
    return jsonable_encoder({"min_depth": min_depth, "nodes": nodes})


@app.get("/api/graph/discover")
def graph_discovery_report() -> dict[str, Any]:
    """Bottom-up discovery report: unmodelled supply-chain candidates."""
    with _connection() as conn:
        report = graph_discover.discover(conn)
    return jsonable_encoder(report)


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
                   pricing_power, confidence, dependency_max, dependency_sum, betweenness,
                   depth, inputs
              from graph_chokepoint where node_id = %s
             order by chokepoint_score desc
            """,
            (node_id,),
        )
        suppliers = graph_landscape.suppliers(conn, node_id)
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
        return {"node": row, "scores": scores, "edges": edges, "suppliers": suppliers}


@app.get("/api/nodes/{node_id}/suppliers")
def node_suppliers(node_id: str) -> dict[str, Any]:
    with _connection() as conn:
        try:
            return jsonable_encoder(graph_landscape.suppliers(conn, node_id))
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/companies")
def companies(
    as_of: date | None = None, sector: str | None = Query(None)
) -> list[dict[str, Any]]:
    with _connection() as conn:
        return _company_rows(conn, sector=sector, as_of=as_of)


@app.get("/api/opportunities")
def opportunities(sector: str = Query("health_care")) -> dict[str, Any]:
    """Graph-gated ranking, plus the honest unmapped list."""
    with _connection() as conn:
        rows = _company_rows(conn, sector=sector)
    gated = [row for row in rows if (row.get("graph") or {}).get("qualified")]
    qualified = [
        row for row in gated if (row.get("valuation") or {}).get("fair_mid") is not None
    ]
    # The table is explicitly "largest gaps to fair value", so the graph gate
    # runs first and the surviving names are ordered by gap, not by a blended
    # score that could put a 74% overvalued name at the top.
    qualified.sort(
        key=lambda row: (
            (row.get("valuation") or {}).get("upside")
            if (row.get("valuation") or {}).get("upside") is not None
            else -999
        ),
        reverse=True,
    )
    qualified_without_value = [
        row for row in gated if (row.get("valuation") or {}).get("fair_mid") is None
    ]
    qualified_without_value.sort(key=lambda row: row["ticker"] or "")
    unmapped = [row for row in rows if not (row.get("graph") or {}).get("qualified")]
    unmapped.sort(key=lambda row: row["ticker"] or "")
    return {
        "sector": sector,
        "qualified": qualified,
        "qualified_without_value": qualified_without_value,
        "unmapped": unmapped,
        "counts": {
            "companies": len(rows),
            "gated": len(gated),
            "qualified": len(qualified),
            "qualified_without_value": len(qualified_without_value),
            "unmapped": len(unmapped),
        },
        "gate": {
            "rule": "published edge to a node with chokepoint >= 20 or dependency >= 0.5",
            "note": (
                "Valuation gap alone never qualifies a name. The gate runs before the gap "
                "ranking; unmapped companies are kept visible with the reason."
            ),
        },
    }


@app.get("/api/oversubscription")
def oversubscription(sector: str = Query("health_care")) -> dict[str, Any]:
    """Oversubscription scorecard: demand vs capacity, rule by rule.

    Computes a 0-100 composite from the registry in config/oversubscribed.yaml
    for every company in ``sector``. Returns the composite, band, per-driver
    breakdown and per-rule evidence so the UI can show "why this fired".
    """
    with _connection() as conn:
        result = oversubscription_summary(conn, sector)
    return jsonable_encoder(result)


@app.get("/api/oversubscription/{ticker}")
def oversubscription_one(ticker: str) -> dict[str, Any]:
    """Full driver/rule breakdown for one company: every rule value and why it fired."""
    from dataclasses import asdict

    with _connection() as conn:
        detail = oversubscription_detail(conn, ticker)
    if not detail:
        raise HTTPException(status_code=404, detail=f"no oversubscription detail for {ticker}")
    return jsonable_encoder(asdict(detail))


@app.get("/api/portfolio")
def portfolio_latest() -> dict[str, Any]:
    """Latest persisted Phase 6 portfolio snapshot (build with `ii portfolio build`)."""
    with _connection() as conn:
        snap = latest_snapshot(conn)
    if not snap:
        raise HTTPException(status_code=404, detail="no portfolio snapshot yet; run 'ii portfolio build'")
    return jsonable_encoder(snap)


@app.get("/api/portfolio/history")
def portfolio_history(limit: int = Query(24, ge=1, le=200)) -> list[dict[str, Any]]:
    with _connection() as conn:
        return jsonable_encoder(snapshot_history(conn, limit))


@app.get("/api/ranking")
def ranking_latest(sector: str = Query("health_care")) -> dict[str, Any]:
    """Latest persisted pre-regime catch ranking (no market/sector overlay)."""
    with _connection() as conn:
        snap = latest_ranking(conn, sector)
    if not snap:
        raise HTTPException(status_code=404, detail="no ranking snapshot yet; run 'ii ranking build'")
    return jsonable_encoder(snap)


@app.get("/api/master-portfolio")
def master_portfolio_latest() -> dict[str, Any]:
    """Latest regime-applied master portfolio + forward performance."""
    with _connection() as conn:
        snap = latest_master(conn)
        if not snap:
            raise HTTPException(status_code=404, detail="no master portfolio yet; run 'ii portfolio master'")
        perf = sector_performance(conn, snap)
    return jsonable_encoder({**snap, "performance": perf})


@app.get("/api/sector-portfolio")
def sector_portfolio_latest(sector: str = Query("health_care")) -> dict[str, Any]:
    """Latest pre-regime sector sub-portfolio + forward performance since inception."""
    with _connection() as conn:
        snap = latest_subportfolio(conn, sector)
        if not snap:
            raise HTTPException(status_code=404, detail="no sector sub-portfolio yet; run 'ii ranking subportfolio'")
        perf = sector_performance(conn, snap)
    return jsonable_encoder({**snap, "performance": perf})


@app.get("/api/pipeline")
def pipeline_list(
    sector: str = Query("health_care"),
    ticker: str | None = Query(None),
    limit: int = Query(200, ge=1, le=1000),
) -> list[dict[str, Any]]:
    """Clinical pipeline programs (ClinicalTrials.gov) with catalyst dates."""
    with _connection() as conn:
        rows = _rows(
            conn,
            """
            select p.ticker, c.name, p.nct_id, p.intervention_name, p.other_names,
                   p.phases, p.overall_status, p.primary_completion_date,
                   p.completion_date, p.enrollment, p.conditions
              from pipeline_program p
              join company c on c.company_id = p.company_id
             where c.sector_key = %s and (%s::text is null or p.ticker = %s::text)
             order by p.primary_completion_date nulls last, p.ticker, p.intervention_name
             limit %s
            """,
            (sector, ticker, ticker, limit),
        )
    return jsonable_encoder(rows)


@app.get("/api/companies/{ticker}")
def company(ticker: str) -> dict[str, Any]:
    ticker = ticker.upper()
    with _connection() as conn:
        row = _row(
            conn,
            """
            select distinct c.company_id, c.cik, c.ticker, c.name, c.sector, c.sector_key,
                   c.archetype, c.market_cap_bucket, c.sic_description
              from company c
              join universe_mapping u on u.cik = c.cik
             where c.ticker = %s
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
            select metric, value, unit, period_start, period_end, period_type,
                   fiscal_year, fiscal_period, form, filed_at, source_tag
              from company_fundamental
             where cik = %s
               and metric in ('revenue', 'gross_profit', 'operating_income',
                              'net_income', 'eps_diluted', 'rnd',
                              'operating_cash_flow', 'capex', 'fcf',
                              'cash', 'inventory', 'equity', 'assets',
                              'debt_current', 'debt_noncurrent',
                              'shares_outstanding', 'shares_diluted')
               and period_type in ('instant', 'quarter', 'annual')
             order by period_end desc, filed_at desc
             limit 240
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
        graph_scores = []
        chains = []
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
            graph_scores = _rows(
                conn,
                """
                select anchor_node, chain_version, chokepoint_score, concentration,
                       substitutability, capacity_tightness, switching_cost, geographic,
                       pricing_power, confidence, dependency_max, dependency_sum, betweenness
                  from graph_chokepoint
                 where node_id = %s
                 order by chokepoint_score desc
                """,
                (graph_node["node_id"],),
            )
            chains = _rows(
                conn,
                """
                select distinct c.anchor_node
                  from graph_chain c
                  join graph_chain_edge ce on ce.chain_id = c.chain_id
                  join graph_edges e on e.edge_id = ce.edge_id
                 where e.valid_to is null
                   and (e.src_node_id = %s or e.dst_node_id = %s)
                 order by c.anchor_node
                """,
                (graph_node["node_id"], graph_node["node_id"]),
            )
        regime_rows = _regime_rows(conn)
        metrics = (value or {}).get("metrics") or {}
        exposure = graph_landscape.exposure_for(conn, ticker)
        positions = _rows(
            conn,
            """
            select p.*, n.node_type, n.label
              from company_product_position p
              join graph_nodes n on n.node_id = p.node_id
             where p.company_id = %s
             order by p.market_share_pct desc nulls last, n.label
            """,
            (row["company_id"],),
        )
        pipeline_rows = _rows(
            conn,
            """
            select nct_id, intervention_name, other_names, phases, overall_status,
                   primary_completion_date, completion_date, enrollment, conditions
              from pipeline_program
             where company_id = %s
             order by primary_completion_date nulls last, intervention_name
            """,
            (row["company_id"],),
        )
        oversub_detail = oversubscription_detail(conn, ticker)
        if value is not None:
            value["upside"] = valuation.upside(
                (snapshot or {}).get("price"), value.get("fair_mid")
            )
        return jsonable_encoder(
            {
                "company": row,
                "snapshot": snapshot,
                "valuation": value,
                "facts": facts,
                "peers": peer_data,
                "peer_members": metrics.get("peer_members")
                or (peer_data or {}).get("members", []),
                "regime": regime_rows,
                "risk": _risk_observations(snapshot or {}, value, regime_rows, graph_scores),
                "graph_node": graph_node,
                "graph_edges": graph_edges,
                "graph_scores": graph_scores,
                "graph_exposure": exposure,
                "oversubscription": _asdict(oversub_detail) if oversub_detail else None,
                "pipeline": pipeline_rows,
                "positions": positions,
                "chains": chains,
                "yahoo_url": _yahoo_url(ticker),
                "sec_url": (
                    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany"
                    f"&CIK={row['cik']}&type=10-&dateb=&owner=include&count=40"
                ),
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


def _review_edge(edge_id: int, *, accept: bool) -> dict[str, Any]:
    """Publish or close one hypothesis edge. Evidence is never modified."""
    with _connection() as conn:
        with conn.cursor() as cur:
            if accept:
                cur.execute(
                    """
                    update graph_edges
                       set status = 'published'
                     where edge_id = %s and valid_to is null
                       and status = 'hypothesis'
                    """,
                    (edge_id,),
                )
            else:
                cur.execute(
                    """
                    update graph_edges
                       set valid_to = current_date
                     where edge_id = %s and valid_to is null
                       and status = 'hypothesis'
                    """,
                    (edge_id,),
                )
            changed = cur.rowcount
        conn.commit()
    if not changed:
        raise HTTPException(
            status_code=404,
            detail=f"edge {edge_id} is not an open hypothesis edge",
        )
    return {
        "edge_id": edge_id,
        "status": "published" if accept else "rejected",
        "changed": changed,
        "next": "run `uv run ii graph compute --yes` to rescore affected chains",
    }


@app.post("/api/review/{edge_id}/accept")
def accept_edge(edge_id: int) -> dict[str, Any]:
    return _review_edge(edge_id, accept=True)


@app.post("/api/review/{edge_id}/reject")
def reject_edge(edge_id: int) -> dict[str, Any]:
    return _review_edge(edge_id, accept=False)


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
