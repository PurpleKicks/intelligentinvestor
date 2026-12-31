"""Phase 2 fundamentals: curated XBRL tags, point-in-time snapshots and coverage.

The raw ``fact`` table deliberately keeps every XBRL tag. This module applies a
small, reviewable allowlist from ``config/fundamentals.yaml`` and writes one
``company_fundamental`` row per (fact, metric). Every filed_at version is kept, so
a snapshot at date T only sees what was filed by T.

10-K, 20-F, 40-F and 10-Q facts all flow through the same path. Quarterly values
are not annualized into the annual series; they are labelled as quarter/ytd, and
the snapshot reports the latest quarter alongside the TTM/annual figure.
"""

from __future__ import annotations

import bisect
import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal
from itertools import pairwise
from typing import Any

import yaml

from . import db
from .config import get_settings

log = logging.getLogger(__name__)

SENTINEL = date(1, 1, 1)
MIN_FACT_YEARS = 3

# Some filers tag share counts in thousands while declaring the ``shares`` unit,
# which produces values like 33 trillion shares. The cap is an absurdity guard
# only (unit errors are handled by the cross-source median filter in
# _choose_shares): Alphabet-class diluted counts exceed 10B after splits
# (GOOGL ~12.3B diluted shares were silently dropped at the old cap,
# 2026-12-30), so the ceiling sits at 100B.
MAX_PLAUSIBLE_SHARES = 100_000_000_000
SHARE_METRICS = {"shares_outstanding", "shares_diluted"}

# Only financial reports carry statement-grade XBRL contexts. Proxy statements
# (DEF 14A) and registration statements reuse the same tags for compensation
# tables, which can inject absurd values such as a $1.1T "net income".
FINANCIAL_FORMS = (
    "10-K",
    "10-K/A",
    "10-Q",
    "10-Q/A",
    "20-F",
    "20-F/A",
    "40-F",
    "40-F/A",
    "8-K",
    "8-K/A",
    "6-K",
    "6-K/A",
)


def load_config() -> dict[str, Any]:
    path = get_settings().config_dir / "fundamentals.yaml"
    return yaml.safe_load(path.read_text())


def _tag_pairs(config: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Return (taxonomy, tag, metric) in priority order."""
    pairs: list[tuple[str, str, str]] = []
    for metric, spec in config["metrics"].items():
        for item in spec["tags"]:
            pairs.append((str(item["taxonomy"]), str(item["tag"]), metric))
    return pairs


def classify_period(start: date | None, end: date) -> str:
    if not start or start == SENTINEL:
        return "instant"
    days = (end - start).days
    if 330 <= days <= 400:
        return "annual"
    if days <= 110:
        return "quarter"
    return "ytd"


def normalize(
    conn,
    *,
    ciks: list[str] | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Rebuild the curated fundamental rows for the selected companies.

    This is a derived table, so a rebuild is idempotent. The source ``fact`` table
    is never modified.
    """
    config = config or load_config()
    pairs = _tag_pairs(config)
    taxonomy_for = {(taxonomy, tag): metric for taxonomy, tag, metric in pairs}
    priority = {
        (taxonomy, tag): index
        for index, (taxonomy, tag, _) in enumerate(pairs)
    }
    unit_for = {metric: str(spec["unit"]) for metric, spec in config["metrics"].items()}

    where = "where (f.taxonomy || '|' || f.tag) = any(%s) and f.form = any(%s)"
    params: list[Any] = [
        [f"{taxonomy}|{tag}" for taxonomy, tag, _ in pairs],
        list(FINANCIAL_FORMS),
    ]
    if ciks:
        where += " and f.cik = any(%s)"
        params.append(ciks)
    else:
        where += " and exists (select 1 from company c where c.cik = f.cik)"

    rows = db.fetch_all(
        conn,
        f"""
        select f.fact_id, f.cik, f.taxonomy, f.tag, f.unit, f.value,
               f.period_start, f.period_end, f.filed_at, f.form,
               f.fiscal_year, f.fiscal_period
          from fact f
          {where}
         order by f.cik, f.period_end, f.filed_at
        """,
        tuple(params),
    )

    # EUR->USD conversion for IFRS filers (20-F): FRED DEXUSEU (USD per EUR)
    # at period end, latest observation on/before that date. Without FX
    # coverage EUR facts are skipped (previous behaviour), never mixed raw.
    fx_rows = db.fetch_all(
        conn,
        "select observation_date, value from macro_series "
        "where series_id = 'DEXUSEU' and value is not null order by observation_date",
    )
    fx_dates = [r["observation_date"] for r in fx_rows]
    fx_values = [Decimal(str(r["value"])) for r in fx_rows]

    def _fx_on(day: date) -> Decimal | None:
        idx = bisect.bisect_right(fx_dates, day) - 1
        return fx_values[idx] if idx >= 0 else None

    # One row per (cik, metric, period, filed_at): the highest-priority tag wins.
    # Different filed_at values are preserved as restatement history.
    chosen: dict[tuple[str, str, date, date, date], dict[str, Any]] = {}
    for row in rows:
        metric = taxonomy_for.get((row["taxonomy"], row["tag"]))
        if not metric:
            continue
        unit = unit_for.get(metric)
        if unit and row["unit"] != unit and not (
            metric in {"eps_diluted", "shares_diluted"} and row["unit"] == "shares"
        ):
            if row["unit"] == "EUR" and unit == "USD":
                fx_day = row["period_end"] if row["period_end"] != SENTINEL else row["filed_at"]
                fx = _fx_on(fx_day)
                if fx is None:
                    continue
                row = {**row, "value": Decimal(str(row["value"])) * fx, "unit": "USD"}
            else:
                continue
        if metric in SHARE_METRICS and not 0 < float(row["value"]) <= MAX_PLAUSIBLE_SHARES:
            continue
        end = row["period_end"] if row["period_end"] != SENTINEL else row["filed_at"]
        start = None if row["period_start"] == SENTINEL else row["period_start"]
        key = (row["cik"], metric, start or SENTINEL, end, row["filed_at"])
        rank = priority[(row["taxonomy"], row["tag"])]
        existing = chosen.get(key)
        if existing is None or rank < existing["rank"]:
            chosen[key] = {**row, "rank": rank, "metric": metric, "start": start, "end": end}

    target_ciks = ciks or sorted({row["cik"] for row in rows})
    if target_ciks:
        with conn.cursor() as cur:
            cur.execute("delete from company_fundamental where cik = any(%s)", (target_ciks,))
        conn.commit()

    payload = []
    for item in chosen.values():
        payload.append(
            (
                item["cik"],
                item["fact_id"],
                item["metric"],
                item["value"],
                item["unit"],
                item["start"],
                item["end"],
                classify_period(item["start"], item["end"]),
                item["fiscal_year"],
                item["fiscal_period"],
                item["form"],
                item["filed_at"],
                item["tag"],
            )
        )
    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into company_fundamental
              (cik, fact_id, metric, value, unit, period_start, period_end,
               period_type, fiscal_year, fiscal_period, form, filed_at, source_tag)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (fact_id, metric) do update set
              value = excluded.value,
              period_type = excluded.period_type,
              source_tag = excluded.source_tag
            """,
            payload,
        )
    conn.commit()
    return {
        "companies": len(target_ciks),
        "facts_scanned": len(rows),
        "rows": len(payload),
        "by_metric": dict(
            sorted(
                {
                    metric: sum(1 for p in payload if p[2] == metric)
                    for metric in config["metrics"]
                }.items()
            )
        ),
    }


# ---------------------------------------------------------------- snapshots


def _latest(rows: list[dict[str, Any]], period_type: str | None = None) -> dict[str, Any] | None:
    selected = [row for row in rows if period_type is None or row["period_type"] == period_type]
    if not selected:
        return None
    return max(selected, key=lambda row: (row["period_end"], row["filed_at"]))


def _distinct_periods(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Latest filing for each (period_end, period_type).

    A 10-K reports the fourth quarter and the full year at the same period_end.
    Keying only on the date would discard one of them and make the annual value
    (and its YTD roll-forward) disappear.
    """
    by_period: dict[tuple[date, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["period_end"], row["period_type"])
        current = by_period.get(key)
        if current is None or row["filed_at"] > current["filed_at"]:
            by_period[key] = row
    return sorted(by_period.values(), key=lambda row: row["period_end"], reverse=True)


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _contiguous_quarters(quarters: list[dict[str, Any]]) -> bool:
    """True when the quarters are consecutive three-month periods.

    XBRL company facts do not always tag every quarter. Summing the four most
    recent quarter rows can silently skip a period and mix in an older one, so
    the gaps must look like real quarters before a TTM sum is accepted.
    """
    for newer, older in pairwise(quarters):
        gap = (newer["period_end"] - older["period_end"]).days
        if not 70 <= gap <= 110:
            return False
    return True


def _ttm(rows: list[dict[str, Any]]) -> tuple[float | None, dict[str, Any] | None]:
    """Trailing-twelve-month value with a stale-period guard.

    XBRL company facts do not tag every quarter for every filer, so summing the
    four newest quarter rows can silently mix in a year-old period. Prefer:
    1. four consecutive quarters newer than the latest annual;
    2. otherwise the latest annual, when it is the newest datapoint;
    3. otherwise roll the latest annual forward with YTD figures:
       annual + current YTD - prior-year YTD.
    """
    periods = _distinct_periods(rows)
    if not periods:
        return None, None
    quarters = [row for row in periods if row["period_type"] == "quarter"]
    ytds = [row for row in periods if row["period_type"] == "ytd"]
    annuals = [row for row in periods if row["period_type"] == "annual"]
    annual = annuals[0] if annuals else None
    newest = periods[0]

    if len(quarters) >= 4 and _contiguous_quarters(quarters[:4]):
        newest_quarter = quarters[0]
        if annual is None or newest_quarter["period_end"] >= annual["period_end"]:
            return sum(float(row["value"]) for row in quarters[:4]), newest_quarter
    if annual and annual["period_end"] >= newest["period_end"]:
        return float(annual["value"]), annual
    if annual and ytds:
        latest_ytd = ytds[0]
        prior_ytd = next(
            (
                row
                for row in ytds[1:]
                if 345 <= abs((latest_ytd["period_end"] - row["period_end"]).days) <= 385
            ),
            None,
        )
        if prior_ytd:
            value = (
                float(annual["value"]) + float(latest_ytd["value"]) - float(prior_ytd["value"])
            )
            return value, latest_ytd
    if annual:
        return float(annual["value"]), annual
    return None, None


def _growth(rows: list[dict[str, Any]]) -> float | None:
    periods = _distinct_periods(rows)
    quarters = [row for row in periods if row["period_type"] == "quarter"]
    if len(quarters) >= 5 and _contiguous_quarters(quarters[:5]):
        newest, year_ago = quarters[0], quarters[4]
        if float(year_ago["value"]):
            return float(newest["value"]) / float(year_ago["value"]) - 1.0
    annual = [row for row in periods if row["period_type"] == "annual"]
    if len(annual) >= 2 and float(annual[1]["value"]):
        return float(annual[0]["value"]) / float(annual[1]["value"]) - 1.0
    return None


def _latest_price(conn, ticker: str, as_of: date | None) -> tuple[float | None, date | None]:
    if not ticker:
        return None, None
    row = db.fetch_one(
        conn,
        """
        select date, close, adj_close from prices_daily
         where symbol = %s and (%s::date is null or date <= %s)
         order by date desc limit 1
        """,
        (ticker.upper(), as_of, as_of),
    )
    if not row:
        return None, None
    price = _number(row["close"]) or _number(row["adj_close"])
    return price, row["date"]


def _choose_shares(
    candidates: list[tuple[str, Any, float]],
) -> tuple[float | None, str | None, Any | None]:
    """D5 share-count sanity (pure): drop >10x-from-median unit errors
    (e.g. counts reported in thousands), then take the most recent sane
    candidate. Returns (shares, source_label, period_end)."""
    if not candidates:
        return None, None, None
    vals = sorted(v for _l, _d, v in candidates)
    mid = len(vals) // 2
    median = vals[mid] if len(vals) % 2 else 0.5 * (vals[mid - 1] + vals[mid])
    sane = [c for c in candidates if 0.1 * median <= c[2] <= 10 * median]
    label, period_end, value = max(sane or candidates, key=lambda c: c[1])
    return value, label, period_end


def _company_snapshot(
    conn,
    company: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    as_of: date | None,
) -> dict[str, Any]:
    by_metric: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_metric[row["metric"]].append(row)

    instant = {metric: _latest(values, "instant") for metric, values in by_metric.items()}
    annual = {metric: _latest(values, "annual") for metric, values in by_metric.items()}
    quarter = {metric: _latest(values, "quarter") for metric, values in by_metric.items()}
    ttm: dict[str, float | None] = {}
    ttm_period: dict[str, Any | None] = {}
    for metric, values in by_metric.items():
        ttm[metric], ttm_period[metric] = _ttm(values)

    def instant_value(metric: str) -> float | None:
        row = instant.get(metric)
        return _number(row["value"]) if row else None

    def annual_value(metric: str) -> float | None:
        row = annual.get(metric)
        return _number(row["value"]) if row else None

    def quarter_value(metric: str) -> float | None:
        row = quarter.get(metric)
        return _number(row["value"]) if row else None

    def ttm_value(metric: str) -> float | None:
        return ttm.get(metric)

    debt_current = instant_value("debt_current")
    debt_noncurrent = instant_value("debt_noncurrent")
    total_debt = None
    if debt_current is not None or debt_noncurrent is not None:
        total_debt = (debt_current or 0.0) + (debt_noncurrent or 0.0)

    revenue = ttm_value("revenue") or annual_value("revenue")
    gross_profit = ttm_value("gross_profit") or annual_value("gross_profit")
    operating_income = ttm_value("operating_income") or annual_value("operating_income")
    net_income = ttm_value("net_income") or annual_value("net_income")
    rnd = ttm_value("rnd") or annual_value("rnd")
    sga = ttm_value("sga") or annual_value("sga")
    depreciation = ttm_value("depreciation_amortization") or annual_value("depreciation_amortization")
    ocf = ttm_value("operating_cash_flow") or annual_value("operating_cash_flow")
    capex = ttm_value("capex") or annual_value("capex")
    fcf = ocf - capex if ocf is not None and capex is not None else None
    eps = ttm_value("eps_diluted") or annual_value("eps_diluted")

    price, price_date = _latest_price(conn, company.get("ticker") or "", as_of)
    # Share counts are stocks, not flows: never sum four quarters of them.
    # D5 sanity mechanism (2026-12-30): cover-page counts are sometimes
    # reported in thousands or go stale for years (SPG's latest outstanding
    # count is a 2012 artifact at 8,000 while diluted shares are current at
    # ~324M), so candidates from all three sources are pooled, candidates
    # more than 10x from the cross-source median are dropped as unit errors,
    # and the most recent sane candidate wins. Source/date are recorded
    # (shares_source/shares_as_of) so a stale-but-consistent count (BRK-B,
    # 2011-15 facts in thousands) stays auditable instead of silently used.
    _share_rows = [
        ("shares_outstanding_instant", instant.get("shares_outstanding")),
        ("shares_diluted_quarter", quarter.get("shares_diluted")),
        ("shares_diluted_annual", annual.get("shares_diluted")),
        # Weighted-average diluted counts often arrive as YTD durations
        # (10-Q filers like Alphabet never tag a discrete quarter).
        ("shares_diluted_ytd", _latest(by_metric.get("shares_diluted", []), "ytd")),
    ]
    _share_candidates = [
        (label, row["period_end"], float(row["value"]))
        for label, row in _share_rows
        if row is not None and row.get("value") is not None and float(row["value"]) > 0
    ]
    shares, shares_source, shares_as_of = _choose_shares(_share_candidates)
    market_cap = price * shares if price is not None and shares else None
    cash = instant_value("cash")
    enterprise_value = None
    if market_cap is not None:
        enterprise_value = market_cap + (total_debt or 0.0) - (cash or 0.0)

    latest_quarter = _latest(by_metric.get("revenue", []), "quarter")
    latest_annual = _latest(by_metric.get("revenue", []), "annual")
    return {
        "company_id": company["company_id"],
        "cik": company["cik"],
        "ticker": company.get("ticker"),
        "company": company.get("name"),
        "archetype": company.get("archetype"),
        "sector_key": company.get("sector_key"),
        "market_cap_bucket": company.get("market_cap_bucket"),
        "as_of": as_of,
        "price": price,
        "price_date": price_date,
        "shares": shares,
        "shares_source": shares_source,
        "shares_as_of": shares_as_of,
        "market_cap": market_cap,
        "cash": cash,
        "debt_current": debt_current,
        "debt_noncurrent": debt_noncurrent,
        "total_debt": total_debt,
        "enterprise_value": enterprise_value,
        "revenue": revenue,
        "revenue_ttm": ttm_value("revenue"),
        "revenue_annual": annual_value("revenue"),
        "revenue_quarter": quarter_value("revenue"),
        "revenue_growth_yoy": _growth(by_metric.get("revenue", [])),
        "gross_profit": gross_profit,
        "gross_margin": _ratio(gross_profit, revenue),
        "operating_income": operating_income,
        "operating_margin": _ratio(operating_income, revenue),
        "net_income": net_income,
        "net_income_ttm": ttm_value("net_income"),
        "net_margin": _ratio(net_income, revenue),
        "rnd": rnd,
        "sga": sga,
        "depreciation_amortization": depreciation,
        "rnd_intensity": _ratio(rnd, revenue),
        "operating_cash_flow": ocf,
        "capex": capex,
        "fcf": fcf,
        "eps_diluted": eps,
        "inventory": instant_value("inventory"),
        "share_based_compensation": (
            ttm_value("share_based_compensation")
            or annual_value("share_based_compensation")
        ),
        "dividends_paid": ttm_value("dividends_paid") or annual_value("dividends_paid"),
        "equity": instant_value("equity"),
        "assets": instant_value("assets"),
        "latest_quarter": _period(latest_quarter),
        "latest_annual": _period(latest_annual),
        "forms": sorted({row["form"] for row in rows if row.get("form")}),
        "facts": len(rows),
    }


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or not denominator:
        return None
    return numerator / denominator


def _period(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "period_end": row["period_end"],
        "period_type": row["period_type"],
        "form": row["form"],
        "filed_at": row["filed_at"],
        "value": _number(row["value"]),
    }


def snapshots(
    conn,
    *,
    as_of: date | None = None,
    ciks: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Return one point-in-time snapshot per mapped company (all sectors)."""
    where = "where (u.in_vertical or c.sector_key is not null)"
    params: list[Any] = []
    if ciks:
        where += " and c.cik = any(%s)"
        params.append(ciks)
    companies = db.fetch_all(
        conn,
        f"""
        select distinct c.company_id, c.cik, c.ticker, c.name, c.archetype,
               c.sector_key, c.market_cap_bucket
          from company c
          join universe_mapping u on u.cik = c.cik
          {where}
         order by c.name
        """,
        tuple(params),
    )
    if not companies:
        return []
    company_ciks = [row["cik"] for row in companies]
    rows = db.fetch_all(
        conn,
        """
        select cik, metric, value, unit, period_start, period_end, period_type,
               fiscal_year, fiscal_period, form, filed_at
          from company_fundamental
         where cik = any(%s)
           and (%s::date is null or filed_at <= %s)
         order by cik, metric, period_end, filed_at
        """,
        (company_ciks, as_of, as_of),
    )
    by_cik: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_cik[row["cik"]].append(row)
    return [
        _company_snapshot(conn, company, by_cik.get(company["cik"], []), as_of=as_of)
        for company in companies
    ]


# ---------------------------------------------------------------- coverage


def verification(
    conn,
    *,
    tickers: list[str] | None = None,
    as_of: date | None = None,
) -> list[dict[str, Any]]:
    """Return the source row behind the headline fundamentals.

    This is the hand-check surface: each row names the XBRL tag, form, period and
    filing date so a reviewer can open the filing and tie the number out.
    """
    metric_types = {
        "revenue": "annual",
        "net_income": "annual",
        "cash": "instant",
        "debt_current": "instant",
        "debt_noncurrent": "instant",
        "shares_outstanding": "instant",
    }
    sql = """
        select distinct on (c.ticker, f.metric)
               c.ticker, c.name, f.metric, f.value, f.unit, f.period_end,
               f.period_type, f.form, f.filed_at, f.source_tag
          from company c
          join company_fundamental f on f.cik = c.cik
         where c.ticker is not null
           and f.metric = any(%s)
           and f.period_type = any(%s)
           and (f.form like '10-K%%' or f.form like '10-Q%%'
                or f.form like '20-F%%' or f.form like '40-F%%')
           and (%s::date is null or f.filed_at <= %s)
    """
    params: list[Any] = [
        list(metric_types),
        sorted(set(metric_types.values())),
        as_of,
        as_of,
    ]
    if tickers:
        sql += " and c.ticker = any(%s)"
        params.append([ticker.upper() for ticker in tickers])
    sql += " order by c.ticker, f.metric, f.period_end desc, f.filed_at desc"
    rows = db.fetch_all(conn, sql, tuple(params))
    allowed = {(metric, period): metric for metric, period in metric_types.items()}
    return [
        row
        for row in rows
        if allowed.get((row["metric"], row["period_type"])) is not None
    ]


def coverage(conn, *, as_of: date | None = None) -> dict[str, Any]:
    snapshots_by_ticker = {row["ticker"]: row for row in snapshots(conn, as_of=as_of)}
    rows = db.fetch_all(
        conn,
        """
        select c.ticker, c.name, coalesce(c.archetype, u.archetype_hint, 'pending') as archetype,
               c.market_cap_bucket,
               exists (
                 select 1 from company_fundamental f
                  where f.cik = c.cik and f.filed_at <= coalesce(%s::date, current_date)
               ) as has_fundamentals,
               (select count(distinct date_trunc('year', f.period_end))
                  from company_fundamental f
                 where f.cik = c.cik
                   and f.period_type = 'annual'
                   and f.filed_at <= coalesce(%s::date, current_date)) as fact_years,
               exists (
                 select 1 from prices_daily p
                  where p.symbol = c.ticker and p.date <= coalesce(%s::date, current_date)
               ) as has_price,
               exists (select 1 from peer_set s where s.company_id = c.company_id) as has_peers,
               exists (select 1 from company_valuation v where v.company_id = c.company_id) as has_valuation
          from company c
          join universe_mapping u on u.cik = c.cik
         where (u.in_vertical or c.sector_key is not null)
         order by c.name
        """,
        (as_of, as_of, as_of),
    )
    by_archetype: dict[str, dict[str, Any]] = {}
    for row in rows:
        bucket = by_archetype.setdefault(
            row["archetype"] or "pending",
            {
                "archetype": row["archetype"] or "pending",
                "companies": 0,
                "fundamentals": 0,
                "three_year_facts": 0,
                "prices": 0,
                "peers": 0,
                "valuation": 0,
            },
        )
        bucket["companies"] += 1
        bucket["fundamentals"] += int(row["has_fundamentals"])
        bucket["three_year_facts"] += int(row["fact_years"] >= MIN_FACT_YEARS)
        bucket["prices"] += int(row["has_price"])
        bucket["peers"] += int(row["has_peers"])
        bucket["valuation"] += int(row["has_valuation"])
    total = {
        "companies": len(rows),
        "fundamentals": sum(1 for row in rows if row["has_fundamentals"]),
        "three_year_facts": sum(1 for row in rows if row["fact_years"] >= MIN_FACT_YEARS),
        "prices": sum(1 for row in rows if row["has_price"]),
        "peers": sum(1 for row in rows if row["has_peers"]),
        "valuation": sum(1 for row in rows if row["has_valuation"]),
    }
    return {
        "as_of": as_of,
        "total": total,
        "by_archetype": sorted(by_archetype.values(), key=lambda item: item["companies"], reverse=True),
        "companies": [{**row, **snapshots_by_ticker.get(row["ticker"], {})} for row in rows],
    }


def prune_unreferenced_facts(conn) -> int:
    """Delete fact rows no normalized fundamental references (retention policy, docs/22).

    The fact table is a working set for normalization, not an archive: raw SEC
    payloads live immutably in the raw zone, so pruned facts can always be
    re-derived by re-ingest. Runs at the end of every fundamentals build.
    """
    cur = conn.execute(
        """
        delete from fact f
         where not exists (select 1 from company_fundamental cf where cf.fact_id = f.fact_id)
        """
    )
    deleted = cur.rowcount or 0
    conn.commit()
    return int(deleted)
