"""Phase 2 valuation preview: peer multiples with an explicit evidence trail.

This is not the Phase 4 stage-aware engine. It produces a defensible first screen
from free data: peer EV/Sales, P/E and FCF yield. A method is skipped when either
the company or its peer set lacks a positive, meaningful input. Missing data is
never silently replaced by zero.
"""

from __future__ import annotations

import logging
import statistics
from datetime import date
from typing import Any

from psycopg.types.json import Jsonb

from . import db, peers
from .fundamentals import load_config, snapshots

log = logging.getLogger(__name__)


def _median(values: list[float]) -> float | None:
    values = [value for value in values if value is not None]
    if not values:
        return None
    return float(statistics.median(values))


def _safe_div(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _company_methods(
    company: dict[str, Any],
    peer_rows: list[dict[str, Any]],
    config: dict[str, Any],
) -> tuple[dict[str, float | None], dict[str, Any]]:
    max_pe = float(config.get("valuation", {}).get("max_pe", 100))
    min_yield = float(config.get("valuation", {}).get("min_fcf_yield", 0.01))

    peer_ev_sales = [
        _safe_div(row.get("enterprise_value"), row.get("revenue"))
        for row in peer_rows
        if row.get("enterprise_value") and row.get("revenue") and row["revenue"] > 0
    ]
    peer_pe = [
        _safe_div(row.get("market_cap"), row.get("net_income"))
        for row in peer_rows
        if row.get("market_cap") and row.get("net_income") and row["net_income"] > 0
    ]
    peer_fcf_yield = [
        _safe_div(row.get("fcf"), row.get("market_cap"))
        for row in peer_rows
        if row.get("fcf") and row.get("market_cap") and row["fcf"] > 0
    ]
    peer_ev_sales = [value for value in peer_ev_sales if value is not None and 0 < value < 50]
    peer_pe = [value for value in peer_pe if value is not None and 0 < value < max_pe]
    peer_fcf_yield = [
        value for value in peer_fcf_yield if value is not None and value > min_yield
    ]

    peer_medians = {
        "ev_sales": _median(peer_ev_sales),
        "pe": _median(peer_pe),
        "fcf_yield": _median(peer_fcf_yield),
    }
    methods: dict[str, float | None] = {}
    shares = company.get("shares")
    debt = company.get("total_debt") or 0.0
    cash = company.get("cash") or 0.0

    ev_sales = peer_medians["ev_sales"]
    revenue = company.get("revenue")
    if ev_sales and revenue and shares:
        equity = ev_sales * revenue - debt + cash
        methods["ev_sales"] = max(0.0, equity / shares)

    pe = peer_medians["pe"]
    net_income = company.get("net_income")
    if pe and net_income and net_income > 0 and shares:
        equity = pe * net_income
        methods["pe"] = max(0.0, equity / shares)

    fcf_yield = peer_medians["fcf_yield"]
    fcf = company.get("fcf")
    if fcf_yield and fcf and fcf > 0 and shares:
        methods["fcf_yield"] = max(0.0, (fcf / fcf_yield) / shares)

    return methods, {
        "peer_medians": peer_medians,
        "peer_counts": {
            "ev_sales": len(peer_ev_sales),
            "pe": len(peer_pe),
            "fcf_yield": len(peer_fcf_yield),
        },
    }


def build(conn, *, as_of: date | None = None) -> dict[str, Any]:
    config = load_config()
    version = str(config.get("valuation", {}).get("version", "preview"))
    as_of = as_of or date.today()
    company_snapshots = snapshots(conn, as_of=as_of)
    by_id = {row["company_id"]: row for row in company_snapshots}
    rows = []
    evaluated = 0
    with_values = 0
    for company in company_snapshots:
        peer_set = peers.for_company(conn, company["company_id"])
        peer_rows = [
            by_id[member["company_id"]]
            for member in (peer_set or {}).get("members", [])
            if member["company_id"] in by_id
        ]
        methods, diagnostics = _company_methods(company, peer_rows, config)
        values = [value for value in methods.values() if value is not None and value > 0]
        fair_low = min(values) if values else None
        fair_high = max(values) if values else None
        fair_mid = _median(values)
        price = company.get("price")
        confidence = 0.0
        if price and values:
            confidence = min(0.8, 0.35 + 0.1 * len(values) + 0.02 * len(peer_rows))
        if company.get("market_cap"):
            evaluated += 1
        if fair_mid is not None:
            with_values += 1

        market_cap = company.get("market_cap")
        ev = company.get("enterprise_value")
        revenue = company.get("revenue")
        net_income = company.get("net_income")
        fcf = company.get("fcf")
        rows.append(
            (
                company["company_id"],
                as_of,
                version,
                price,
                company.get("shares"),
                market_cap,
                ev,
                company.get("revenue_ttm") or company.get("revenue_annual"),
                company.get("net_income_ttm"),
                fcf,
                _safe_div(ev, revenue),
                _safe_div(market_cap, net_income) if net_income and net_income > 0 else None,
                _safe_div(fcf, market_cap) if fcf and market_cap else None,
                fair_low,
                fair_mid,
                fair_high,
                len(peer_rows),
                confidence,
                Jsonb(
                    {
                        **diagnostics,
                        "methods": methods,
                        "fair_value_by_method": methods,
                        "revenue_growth_yoy": company.get("revenue_growth_yoy"),
                        "gross_margin": company.get("gross_margin"),
                        "operating_margin": company.get("operating_margin"),
                        "latest_quarter": _serialise(company.get("latest_quarter")),
                        "latest_annual": _serialise(company.get("latest_annual")),
                        "forms": company.get("forms", []),
                    }
                ),
            )
        )

    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into company_valuation
              (company_id, as_of, method_version, price, shares, market_cap,
               enterprise_value, revenue_ttm, net_income_ttm, fcf_ttm, ev_sales, pe,
               fcf_yield, fair_low, fair_mid, fair_high, peer_count, confidence, metrics,
               updated_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, now())
            on conflict (company_id) do update set
              as_of = excluded.as_of,
              method_version = excluded.method_version,
              price = excluded.price,
              shares = excluded.shares,
              market_cap = excluded.market_cap,
              enterprise_value = excluded.enterprise_value,
              revenue_ttm = excluded.revenue_ttm,
              net_income_ttm = excluded.net_income_ttm,
              fcf_ttm = excluded.fcf_ttm,
              ev_sales = excluded.ev_sales,
              pe = excluded.pe,
              fcf_yield = excluded.fcf_yield,
              fair_low = excluded.fair_low,
              fair_mid = excluded.fair_mid,
              fair_high = excluded.fair_high,
              peer_count = excluded.peer_count,
              confidence = excluded.confidence,
              metrics = excluded.metrics,
              updated_at = now()
            """,
            rows,
        )
    conn.commit()
    return {
        "as_of": as_of,
        "companies": len(rows),
        "evaluated": evaluated,
        "with_fair_value": with_values,
    }


def _serialise(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _serialise(item) for key, item in value.items()}
    if isinstance(value, date):
        return value.isoformat()
    return value


def latest(conn) -> list[dict[str, Any]]:
    return db.fetch_all(
        conn,
        """
        select v.*, c.ticker, c.name, coalesce(c.archetype, 'pending') as archetype
          from company_valuation v
          join company c on c.company_id = v.company_id
         order by v.confidence desc, v.fair_mid desc nulls last
        """,
    )


def upside(price: float | None, fair_mid: float | None) -> float | None:
    if price is None or fair_mid is None or float(price) <= 0:
        return None
    return float(fair_mid) / float(price) - 1.0
