"""Stage-aware valuation with an explicit evidence trail.

The Phase 4 method stack is deliberately boring:

* peer multiples (EV/Sales, P/E, FCF yield) for relative value;
* a fade DCF for absolute value;
* earnings power value (Greenwald) for a no-growth cross-check;
* residual income (Ohlson/Penman) for accounting-based value;
* a reverse DCF that reports the growth the market price already implies.

Every method is skipped, never guessed, when its inputs are missing. A company
also gets a quality/trend overlay so a cheap, deteriorating business is not
mistaken for an opportunity. Risk enters through method selection, the discount
rate, the peer set and explicit flags rather than a generic haircut.
"""

from __future__ import annotations

import logging
import statistics
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import numpy as np
from psycopg.types.json import Jsonb

from . import biotech_mc, db, peers, rnpv
from . import promise as promise_mod
from .fundamentals import load_config, snapshots

log = logging.getLogger(__name__)

METHOD_LABELS = {
    "ev_sales": "EV / Sales",
    "pe": "P / E",
    "pe_normalized": "P / E on normalized (median 3y) earnings",
    "fcf_yield": "FCF yield",
    "dividend_yield": "Dividend yield",
    "book_value": "Book value / share",
    "dcf": "Fade DCF",
    "epv": "Earnings power value",
    "residual_income": "Residual income",
    "midcycle_ebitda": "Mid-cycle EBITDA",
    "ffo": "FFO (proxy: NI + D&A)",
    "pv10_nav": "PV-10 standardized measure (SEC deck, cross-check)",
}


def _loe_entries(company: dict[str, Any]) -> list[dict[str, Any]]:
    """Registered LOE products for a ticker (any cliff year, past or future)."""
    try:
        import yaml as _yaml

        from .config import get_settings as _gs

        doc = _yaml.safe_load((_gs().config_dir / "loe.yaml").read_text())
    except Exception:
        return []
    ticker = str(company.get("ticker") or "").upper()
    return ((doc or {}).get("products") or {}).get(ticker) or []


def _loe_cliffs(company: dict[str, Any]) -> list[tuple[int, float]]:
    """(offset_years_from_price_date, drop_fraction) per registered product."""
    entries = _loe_entries(company)
    price_date = company.get("price_date")
    base_year = price_date.year if isinstance(price_date, date) else date.today().year
    cliffs: list[tuple[int, float]] = []
    for entry in entries:
        offset = int(entry["cliff_year"]) - base_year
        if offset >= 1:
            drop = float(entry["revenue_share"]) * (1.0 - float(entry["retained_share"]))
            cliffs.append((offset, round(drop, 4)))
    return cliffs


def _median(values: list[float]) -> float | None:
    values = [value for value in values if value is not None]
    if not values:
        return None
    return float(statistics.median(values))


def _safe_div(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _primary_mid(
    methods: dict[str, Any], archetype: str, config: dict[str, Any]
) -> tuple[float | None, str]:
    """(primary method value, method name) for configured archetypes."""
    order = (
        ((config.get("valuation") or {}).get("primary_methods") or {}).get(archetype) or []
    )
    for name in order:
        value = methods.get(str(name))
        if value is not None and value > 0:
            return float(value), str(name)
    return None, "median"


def _confidence(
    n_methods: int,
    fair_low: float | None,
    fair_mid: float | None,
    fair_high: float | None,
    *,
    weak_peers: bool = False,
) -> float:
    """Decision confidence (docs/23 P0 repair).

    The previous formula paid a full agreement bonus to single-method
    names (agreement is trivially 1.0 when low=high=mid) and let method
    count dominate a 3-5x value range — single-method outputs printed
    0.65 and wide-range compounders 0.72. Now: agreement only counts
    with >=2 independent methods, single-method outputs cap at 0.35,
    and any range wider than 2.5x caps at 0.55 regardless of count.
    """
    if not n_methods or not fair_mid or fair_mid <= 0:
        return 0.0
    agreement = 0.0
    if n_methods >= 2 and fair_low is not None and fair_high is not None:
        agreement = max(0.0, 1.0 - (fair_high - fair_low) / fair_mid)
    conf = 0.20 + 0.08 * min(n_methods, 6) + 0.35 * agreement
    if weak_peers:
        conf *= 0.7
    ratio = (fair_high / fair_low) if (fair_low and fair_high and fair_low > 0) else 1.0
    if n_methods < 2:
        conf = min(conf, 0.35)
    if ratio > 2.5:
        conf = min(conf, 0.55)
    return _clamp(conf, 0.0, 0.90)


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


# ---------------------------------------------------------------- history / trend


def annual_history(
    conn, cik: str, *, as_of: date | None = None
) -> dict[str, list[dict[str, Any]]]:
    """Annual series for the trend overlay, point-in-time at ``as_of``.

    Only facts filed by ``as_of`` are visible, and restatements collapse to the
    latest filing known at that date — one row per (metric, period_end). The
    old version had no as-of filter, which silently leaked future annuals into
    historical valuations and double-counted restated periods.
    """
    rows = db.fetch_all(
        conn,
        """
        select metric, value, period_end, filed_at
          from company_fundamental
         where cik = %s
           and period_type = 'annual'
           and metric = any(%s)
           and (%s::date is null or filed_at <= %s)
         order by metric, period_end, filed_at
        """,
        (
            cik,
            [
                "revenue",
                "gross_profit",
                "operating_income",
                "net_income",
                "operating_cash_flow",
                "capex",
                "equity",
                "depreciation_amortization",
                "inventory",
                "dividends_paid",
                "share_based_compensation",
            ],
            as_of,
            as_of,
        ),
    )
    history: dict[str, list[dict[str, Any]]] = {}
    latest: dict[tuple[str, Any], dict[str, Any]] = {}
    for row in rows:
        key = (row["metric"], row["period_end"])
        current = latest.get(key)
        if current is None or row["filed_at"] >= current["filed_at"]:
            latest[key] = row
    for row in sorted(latest.values(), key=lambda r: (str(r["metric"]), r["period_end"])):
        history.setdefault(row["metric"], []).append(row)
    return history


def _by_period(
    history: dict[str, list[dict[str, Any]]], metric: str
) -> dict[Any, float]:
    return {
        row["period_end"]: float(row["value"])
        for row in history.get(metric, [])
        if row["value"] is not None
    }


def _series(history: dict[str, list[dict[str, Any]]], metric: str) -> list[float]:
    return [float(row["value"]) for row in history.get(metric, []) if row["value"] is not None]


def _cagr(values: list[float], years: int = 3) -> float | None:
    if len(values) <= years or values[-1 - years] <= 0 or values[-1] <= 0:
        return None
    return (values[-1] / values[-1 - years]) ** (1.0 / years) - 1.0


def _normalized_net_income(
    history: dict[str, list[dict[str, Any]]], years: int = 3
) -> dict[str, Any]:
    """Median of the last ``years`` annual net incomes (period-ordered).

    The cyclical recipe (mission: mid-cycle earnings, never spot): a single
    annual value is spot, not normalized, so fewer than two annuals cannot
    form a normalized figure and are reported as absent, not guessed.
    """
    by_period = _by_period(history, "net_income")
    values = [by_period[p] for p in sorted(by_period)]
    tail = values[-years:] if values else []
    median = float(statistics.median(tail)) if len(tail) >= 2 else None
    return {
        "median_3y": median,
        "latest_annual": values[-1] if values else None,
        "n_years": len(tail),
        "values": tail,
    }


def _coefficient_of_variation(values: list[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = statistics.fmean(values)
    if mean == 0:
        return None
    return statistics.pstdev(values) / abs(mean)


def _growth_between(first: float | None, last: float | None) -> float | None:
    if first is None or last is None or first == 0:
        return None
    return last / first - 1.0


# Archetypes whose primary physics is a depleting reserve / commodity spread:
# no NAV/reserve data exists in schema, so the gap is flagged, never faked.
_NAV_GAP_ARCHETYPES = {
    "upstream", "integrated", "mining", "metals", "chemicals",
    "oilfield_services", "energy_other",
}
# Contract/backlog economics drive value but no backlog/book-to-bill fact or
# deterministic sec_text field exists: flagged missing, never estimated.
_BACKLOG_GAP_ARCHETYPES = {
    "aerospace_defense", "electrical", "machinery", "it_services",
    "telecom_carrier", "industrial_diversified", "transport", "logistics",
    "upstream_supplier", "satellite_operator",
}
# JV/royalty/MLP-like economics where parent share can differ from consolidated.
_VALUE_SHARE_GAP_ARCHETYPES = {
    "midstream", "integrated", "asset_manager", "diversified_financial",
    "reit_equity", "upstream", "energy_other",
}


def sector_recipe_diagnostics(
    company: dict[str, Any],
    history: dict[str, list[dict[str, Any]]],
    *,
    peer_growth: float | None = None,
    norm_years: int = 3,
) -> dict[str, Any]:
    """Honest per-archetype recipe inputs/flags (pure; no DB).

    Computes the spot-vs-midcycle gap, SBC drag, capex intensity, NI
    volatility, inventory build, ROTCE proxy and dividend yield from facts
    already in the snapshot/history, and lists ``*_not_in_value`` gaps for
    economics the schema cannot hold (reserve NAV, credit reserves,
    allowed ROE, backlog, JV value-share, REIT cap-rate NAV, rate
    sensitivity). A missing input is stated, never estimated silently.
    """
    archetype = str(company.get("archetype") or "pending")
    norm = _normalized_net_income(history, years=norm_years)
    current_ni = company.get("net_income")
    median_ni = norm["median_3y"]
    spot_ratio = (
        float(current_ni) / median_ni
        if current_ni is not None and median_ni and median_ni > 0
        else None
    )
    ni_values = norm["values"]
    ni_cv = _coefficient_of_variation(ni_values)

    sbc = company.get("share_based_compensation")
    sbc_to_ni = (
        float(sbc) / float(current_ni)
        if sbc is not None and current_ni and float(current_ni) > 0
        else None
    )
    capex = company.get("capex")
    revenue = company.get("revenue")
    capex_to_revenue = (
        float(capex) / float(revenue)
        if capex is not None and revenue and float(revenue) > 0
        else None
    )
    equity = company.get("equity")
    roe_proxy = (
        float(current_ni) / float(equity)
        if current_ni is not None and equity and float(equity) > 0
        else None
    )
    dividends = company.get("dividends_paid")
    dividend_yield = (
        float(dividends) / float(company["market_cap"])
        if dividends is not None and company.get("market_cap")
        else None
    )

    inv_by = _by_period(history, "inventory")
    rev_by = _by_period(history, "revenue")
    inv_periods = sorted(inv_by)
    rev_periods = sorted(rev_by)
    inventory_growth = (
        _growth_between(inv_by[inv_periods[-2]], inv_by[inv_periods[-1]])
        if len(inv_periods) >= 2
        else None
    )
    revenue_growth_annual = (
        _growth_between(rev_by[rev_periods[-2]], rev_by[rev_periods[-1]])
        if len(rev_periods) >= 2
        else None
    )
    inventory_build = (
        inventory_growth is not None
        and revenue_growth_annual is not None
        and inventory_growth > revenue_growth_annual
    )

    revenue_growth_yoy = company.get("revenue_growth_yoy")
    same_store_proxy_gap = (
        float(revenue_growth_yoy) - peer_growth
        if revenue_growth_yoy is not None and peer_growth is not None
        else None
    )

    # Staleness guard (signal_stale pattern): dated recipe inputs decay.
    latest_periods = sorted(
        {row["period_end"] for rows in history.values() for row in rows
         if isinstance(row.get("period_end"), date)}
    )
    price_date = company.get("price_date")
    input_stale = None
    if latest_periods and isinstance(price_date, date):
        input_stale = (price_date - latest_periods[-1]).days > 540

    flags: list[dict[str, Any]] = []

    def flag(key: str, active: bool, detail: str, threshold: str) -> None:
        flags.append(
            {"key": key, "label": key, "active": bool(active),
             "detail": detail, "threshold": threshold}
        )

    if spot_ratio is not None:
        flag("peak_cycle_earnings", spot_ratio > 1.5,
             f"spot NI is {spot_ratio:.2f}x the median normalized NI (mid-cycle, {norm_years}y window)",
             "current NI / median normalized NI > 1.5x = peak-cycle flag")
        flag("trough_cycle_earnings", spot_ratio < 0.6,
             f"spot NI is {spot_ratio:.2f}x the median normalized NI (mid-cycle, {norm_years}y window)",
             "current NI / median normalized NI < 0.6x = trough flag")
    if sbc_to_ni is not None:
        flag("sbc_drag", sbc_to_ni > 0.25,
             f"share-based compensation is {sbc_to_ni:.0%} of net income",
             "SBC / net income > 25%")
    if capex_to_revenue is not None:
        flag("heavy_capex_intensity", capex_to_revenue > 0.25,
             f"capex is {capex_to_revenue:.0%} of revenue",
             "capex / revenue > 25% (heavy-investment flag)")
    if ni_cv is not None:
        flag("ni_volatility", ni_cv > 0.5,
             f"3y net-income coefficient of variation is {ni_cv:.2f}; "
             "non-recurring items likely (insurance normalization warning)",
             "normalized-window NI coefficient of variation > 0.5")
    if inventory_growth is not None and revenue_growth_annual is not None:
        flag("inventory_build", inventory_build,
             f"inventory {inventory_growth:+.0%} vs revenue "
             f"{revenue_growth_annual:+.0%} (latest annual pair)",
             "inventory growth > revenue growth")

    not_in_value: list[str] = []
    if archetype in _NAV_GAP_ARCHETYPES:
        not_in_value.append("reserve_nav_not_in_value")
    if archetype in _BACKLOG_GAP_ARCHETYPES:
        not_in_value.append("backlog_not_in_value")
    if archetype in _VALUE_SHARE_GAP_ARCHETYPES:
        not_in_value.append("partner_value_share_not_in_value")
    if archetype == "bank":
        not_in_value.append("credit_reserve_not_in_value")
    if "utility" in archetype:
        not_in_value.append("allowed_roe_not_in_value")
    if archetype == "reit_equity":
        not_in_value += ["reit_nav_not_in_value", "cash_rate_sensitivity_not_modelled"]
    if archetype in {"internet_platform", "media_broadcast"}:
        not_in_value.append("ad_cycle_not_in_value")

    notes: dict[str, str] = {}
    if "reserve_nav_not_in_value" in not_in_value:
        notes["reserve_nav_not_in_value"] = (
            "No reserve/NAV data in schema (no proved-reserve or price-deck "
            "fact): normalized-earnings multiple only, NAV not faked."
        )
    if "backlog_not_in_value" in not_in_value:
        notes["backlog_not_in_value"] = (
            "No backlog/book-to-bill fact in schema and deterministic "
            "sec_text extraction surfaces dependency sentences, not backlog "
            "dollars: backlog is missing, not estimated."
        )
    if "partner_value_share_not_in_value" in not_in_value:
        notes["partner_value_share_not_in_value"] = (
            "JV/royalty/partner value share is not separately scaled "
            "(no value_share registry outside healthcare): consolidated "
            "net income is used unscaled; flag, don't assume 100% economics."
        )
    if "credit_reserve_not_in_value" in not_in_value:
        notes["credit_reserve_not_in_value"] = (
            "ROTCE proxy is NI/equity only; credit-reserve/ACL data is not "
            "in schema, so credit quality is not modelled."
        )
    if "allowed_roe_not_in_value" in not_in_value:
        notes["allowed_roe_not_in_value"] = (
            "Allowed-ROE / rate-case data is not in schema: regulatory "
            "risk is not_in_value; P/E + dividend cross-check only."
        )
    if "reit_nav_not_in_value" in not_in_value:
        notes["reit_nav_not_in_value"] = (
            "Property NOI/cap-rate NAV is not in schema: FFO-proxy multiple "
            "only, premium/discount to NAV not modelled."
        )
    if "cash_rate_sensitivity_not_modelled" in not_in_value:
        notes["cash_rate_sensitivity_not_modelled"] = (
            "Cash-rate sensitivity (FFO-multiple compression when rates "
            "rise) is stated, not modelled."
        )
    if "ad_cycle_not_in_value" in not_in_value:
        notes["ad_cycle_not_in_value"] = (
            "Ad-cycle position is proxied only by revenue-growth trend vs "
            "peers; ad-spend cycle data is not in schema."
        )
    if archetype == "payments":
        notes["volume_growth_proxy"] = (
            "Volume growth proxied by revenue growth vs peers (trend); "
            "transaction-volume facts are not in schema."
        )

    return {
        "archetype": archetype,
        "normalized_net_income_years": norm_years,
        "normalized_net_income_3y_median": median_ni,
        "normalized_net_income_n_years": norm["n_years"],
        "latest_annual_net_income": norm["latest_annual"],
        "spot_vs_midcycle_ratio": spot_ratio,
        "net_income_cv_3y": ni_cv,
        "sbc_to_net_income": sbc_to_ni,
        "capex_to_revenue": capex_to_revenue,
        "roe_proxy_ni_over_equity": roe_proxy,
        "dividend_yield_company": dividend_yield,
        "inventory_growth": inventory_growth,
        "revenue_growth_annual": revenue_growth_annual,
        "same_store_proxy_gap_vs_peers": same_store_proxy_gap,
        "latest_fact_period_end": latest_periods[-1].isoformat() if latest_periods else None,
        "recipe_inputs_stale": input_stale,
        "flags": flags,
        "not_in_value": not_in_value,
        "not_in_value_notes": notes,
    }


def trend_metrics(
    company: dict[str, Any], history: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    """Period-aligned trend overlay.

    Series are joined on period_end, never by list index: independent filters
    can drop different years per metric, and zipping by position pairs the
    wrong years (the old implementation did exactly that for FCF and margin).
    """
    revenue = _by_period(history, "revenue")
    operating = _by_period(history, "operating_income")
    ocf = _by_period(history, "operating_cash_flow")
    capex = _by_period(history, "capex")
    equity = _by_period(history, "equity")
    net_income = _by_period(history, "net_income")

    periods = sorted(revenue)
    fcf_by_period = {p: ocf[p] - capex[p] for p in sorted(ocf) if p in capex}
    margin_by_period = {
        p: operating[p] / revenue[p]
        for p in sorted(operating)
        if revenue.get(p)
    }

    def value_at(series: dict[Any, float], periods_sorted: list[Any], years_ago: int) -> float | None:
        """Value of the earliest period at least ~``years_ago`` before the latest.

        Date-based (not index-based) so sparse series still resolve: with
        periods [2022, 2023, 2025], "3y ago" correctly returns the 2022 value
        even though only three aligned periods exist.
        """
        if not periods_sorted:
            return None
        target = periods_sorted[-1]
        for candidate in periods_sorted:
            if (target - candidate).days >= 365 * years_ago:
                return series.get(candidate)
        if len(periods_sorted) > years_ago:
            return series.get(periods_sorted[-1 - years_ago])
        return None

    margin_latest = margin_by_period[sorted(margin_by_period)[-1]] if margin_by_period else None
    margin_prior = value_at(margin_by_period, sorted(margin_by_period), 3)
    fcf_latest = fcf_by_period.get(sorted(fcf_by_period)[-1]) if fcf_by_period else None
    fcf_prior = value_at(fcf_by_period, sorted(fcf_by_period), 3)
    roe = None
    common = sorted(set(equity) & set(net_income))
    if common and equity[common[-1]]:
        roe = net_income[common[-1]] / equity[common[-1]]
    rev_series = [revenue[p] for p in periods]
    return {
        "revenue_cagr_3y": _cagr(rev_series, 3),
        "revenue_growth_yoy": company.get("revenue_growth_yoy"),
        "operating_margin_latest": margin_latest,
        "operating_margin_3y_ago": margin_prior,
        "margin_trend": (margin_latest - margin_prior)
        if margin_latest is not None and margin_prior is not None
        else None,
        "fcf_latest": fcf_latest,
        "fcf_3y_ago": fcf_prior,
        "fcf_trend": (fcf_latest - fcf_prior)
        if fcf_latest is not None and fcf_prior is not None
        else None,
        "fcf_yield": _safe_div(fcf_latest, company.get("market_cap")),
        "fcf_yield_3y_ago": _safe_div(fcf_prior, company.get("market_cap")),
        "roe": roe,
        "years": len(periods),
    }


def cost_of_capital(company: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    discount = (config.get("valuation", {}) or {}).get("discount", {}) or {}
    risk_free = float(discount.get("risk_free", 0.042))
    erp = float(discount.get("equity_risk_premium", 0.045))
    tax = float(discount.get("tax_rate", 0.21))
    beta_map = discount.get("beta") or {}
    beta = float(beta_map.get(company.get("archetype")) or beta_map.get("default", 1.0))
    equity = float(company.get("market_cap") or 0.0)
    debt = float(company.get("total_debt") or 0.0)
    weight_equity = equity / (equity + debt) if equity + debt else 1.0
    cost_equity = risk_free + beta * erp
    cost_debt = risk_free + 0.02
    wacc = weight_equity * cost_equity + (1 - weight_equity) * cost_debt * (1 - tax)
    return {
        "wacc": wacc,
        "cost_equity": cost_equity,
        "beta": beta,
        "risk_free": risk_free,
        "equity_risk_premium": erp,
        "tax_rate": tax,
        "weight_equity": weight_equity,
        "cost_debt": cost_debt,
    }


# ---------------------------------------------------------------- intrinsic models


def _projected_value(
    *,
    base: float,
    growth0: float,
    years: int,
    terminal_growth: float,
    wacc: float,
    shares: float,
    debt: float,
    cash: float,
    cliffs: list[tuple[int, float]] | None = None,
) -> dict[str, float]:
    """Fade growth linearly to the terminal rate and discount the cash flows."""
    flows: list[float] = []
    pv = 0.0
    level = float(base)
    for year in range(1, years + 1):
        growth = growth0 + (terminal_growth - growth0) * (year - 1) / max(years - 1, 1)
        # Cumulative compounding: each year grows last year's level. (The old
        # base * (1+g_t)**t form understated value whenever growth fades down.)
        level *= 1.0 + growth
        # Loss-of-exclusivity cliffs (docs/11): at each cliff year the level
        # drops by that product's eroded revenue share, once.
        for cliff_year, drop in cliffs or []:
            if year == cliff_year and drop > 0:
                level *= 1.0 - min(drop, 0.95)
        flow = level
        discounted = flow / (1.0 + wacc) ** year
        flows.append(flow)
        pv += discounted
    terminal = flows[-1] * (1.0 + terminal_growth) / (wacc - terminal_growth)
    terminal_pv = terminal / (1.0 + wacc) ** years
    enterprise = pv + terminal_pv
    equity = enterprise - debt + cash
    return {
        "enterprise_value": enterprise,
        "equity_value": equity,
        "per_share": equity / shares if shares else 0.0,
        "pv_explicit": pv,
        "pv_terminal": terminal_pv,
        "terminal_value": terminal,
    }


def dcf_value(
    company: dict[str, Any],
    config: dict[str, Any],
    history: dict[str, list[dict[str, Any]]],
    *,
    base_override: float | None = None,
) -> tuple[float | None, dict[str, Any]]:
    discount = (config.get("valuation", {}) or {}).get("discount", {}) or {}
    years = int(discount.get("years", 10))
    terminal = float(discount.get("terminal_growth", 0.025))
    max_growth = float(discount.get("max_growth", 0.35))
    min_growth = float(discount.get("min_growth", -0.15))
    tax = float(discount.get("tax_rate", 0.21))
    cost = cost_of_capital(company, config)
    wacc = cost["wacc"]

    fcf = company.get("fcf")
    nopat = (
        float(company["operating_income"]) * (1 - tax)
        if company.get("operating_income") is not None and company["operating_income"] > 0
        else None
    )
    base = base_override if base_override is not None else (fcf if fcf and fcf > 0 else nopat)
    shares = company.get("shares")
    detail: dict[str, Any] = {
        "label": METHOD_LABELS["dcf"],
        "formula": (
            "FCF_t = base x (1 + g_t)^t, g fades linearly to terminal; "
            "EV = PV(FCF) + PV(terminal); equity = EV - debt + cash"
        ),
        "assumptions": {
            "base_cash_flow": base,
            "base_source": "TTM free cash flow" if fcf and fcf > 0 else "NOPAT (operating income x (1-tax))",
            "years": years,
            "terminal_growth": terminal,
            "wacc": round(wacc, 4),
            **cost,
        },
    }
    if not base or base <= 0 or not shares or wacc <= terminal + 0.02:
        detail["reason"] = "missing positive cash flow, shares, or a WACC above terminal growth"
        return None, detail

    growth0 = company.get("revenue_growth_yoy")
    if growth0 is None:
        growth0 = _cagr(_series(history, "revenue"), 3)
    if growth0 is None:
        growth0 = terminal
    growth0 = _clamp(float(growth0), min_growth, max_growth)
    cliffs = _loe_cliffs(company)
    if cliffs:
        detail["assumptions"]["loe_cliffs"] = [
            {"offset_years": off, "drop_fraction": drop} for off, drop in cliffs
        ]
    result = _projected_value(
        base=float(base),
        growth0=growth0,
        years=years,
        terminal_growth=terminal,
        wacc=wacc,
        shares=float(shares),
        debt=float(company.get("total_debt") or 0.0),
        cash=float(company.get("cash") or 0.0),
        cliffs=cliffs,
    )
    detail.update(
        {
            "growth0": round(growth0, 4),
            "calculation": (
                f"base {base:,.0f}, growth {growth0:.1%} fading to {terminal:.1%}, "
                f"WACC {wacc:.2%} -> EV {result['enterprise_value']:,.0f}, "
                f"equity {result['equity_value']:,.0f}, ${result['per_share']:,.2f}/share"
            ),
        }
    )
    return result["per_share"], detail


def implied_growth_from_price(
    company: dict[str, Any],
    config: dict[str, Any],
    *,
    base_override: float | None = None,
) -> dict[str, Any] | None:
    """Reverse DCF: the 10-year FCF growth the current price implies."""
    price = company.get("price")
    shares = company.get("shares")
    discount = (config.get("valuation", {}) or {}).get("discount", {}) or {}
    years = int(discount.get("years", 10))
    terminal = float(discount.get("terminal_growth", 0.025))
    tax = float(discount.get("tax_rate", 0.21))
    fcf = company.get("fcf")
    nopat = (
        float(company["operating_income"]) * (1 - tax)
        if company.get("operating_income") is not None and company["operating_income"] > 0
        else None
    )
    base = base_override if base_override is not None else (fcf if fcf and fcf > 0 else nopat)
    if not price or not shares or not base or base <= 0:
        return None
    cost = cost_of_capital(company, config)
    wacc = cost["wacc"]
    if wacc <= terminal + 0.02:
        return None

    cliffs = _loe_cliffs(company)

    def value(growth0: float) -> float:
        return _projected_value(
            base=float(base),
            growth0=growth0,
            years=years,
            terminal_growth=terminal,
            wacc=wacc,
            shares=float(shares),
            debt=float(company.get("total_debt") or 0.0),
            cash=float(company.get("cash") or 0.0),
            cliffs=cliffs,
        )["per_share"]

    low, high = -0.50, 1.50
    if value(low) > price:
        return {"implied_growth": None, "note": "price is below the no-growth DCF"}
    if value(high) < price:
        return {"implied_growth": None, "note": "price needs more than 150% growth to clear"}
    for _ in range(80):
        mid = (low + high) / 2
        if value(mid) < price:
            low = mid
        else:
            high = mid
    implied = (low + high) / 2
    return {
        "implied_growth": implied,
        "wacc": round(wacc, 4),
        "base_cash_flow": base,
        "note": (
            "Growth the current price implies under the same fade, WACC and terminal "
            "assumptions as the DCF. Compare with history; it is not a forecast."
        ),
    }


def epv_value(
    company: dict[str, Any], config: dict[str, Any]
) -> tuple[float | None, dict[str, Any]]:
    """Greenwald earnings power value: no-growth NOPAT / WACC."""
    tax = float(((config.get("valuation", {}) or {}).get("discount", {}) or {}).get("tax_rate", 0.21))
    operating = company.get("operating_income")
    shares = company.get("shares")
    cost = cost_of_capital(company, config)
    detail: dict[str, Any] = {
        "label": METHOD_LABELS["epv"],
        "formula": "NOPAT / WACC - debt + cash, / shares",
        "assumptions": {"operating_income": operating, "tax_rate": tax, "wacc": round(cost["wacc"], 4)},
    }
    if operating is None or operating <= 0 or not shares or cost["wacc"] <= 0:
        detail["reason"] = "operating income is missing or non-positive"
        return None, detail
    nopat = float(operating) * (1 - tax)
    enterprise = nopat / cost["wacc"]
    equity = enterprise - float(company.get("total_debt") or 0.0) + float(company.get("cash") or 0.0)
    if equity <= 0:
        detail["reason"] = "EV less debt plus cash is non-positive"
        return None, detail
    detail["calculation"] = (
        f"NOPAT {nopat:,.0f} / WACC {cost['wacc']:.2%} = EV {enterprise:,.0f}; "
        f"equity {equity:,.0f}; / {shares:,.0f} shares = ${equity / shares:,.2f}"
    )
    return equity / float(shares), detail


def residual_income_value(
    company: dict[str, Any], config: dict[str, Any]
) -> tuple[float | None, dict[str, Any]]:
    """Residual income with ROE fading to the cost of equity."""
    discount = (config.get("valuation", {}) or {}).get("discount", {}) or {}
    years = int(discount.get("years", 10))
    equity = company.get("equity")
    net_income = company.get("net_income")
    shares = company.get("shares")
    cost = cost_of_capital(company, config)
    cost_equity = cost["cost_equity"]
    detail: dict[str, Any] = {
        "label": METHOD_LABELS["residual_income"],
        "formula": (
            "Book equity + PV((ROE_t - cost of equity) x book equity); "
            "ROE fades linearly to the cost of equity"
        ),
        "assumptions": {
            "book_equity": equity,
            "net_income": net_income,
            "cost_equity": round(cost_equity, 4),
            "years": years,
        },
    }
    if not equity or equity <= 0 or net_income is None or not shares:
        detail["reason"] = "book equity is missing or non-positive"
        return None, detail
    roe = float(net_income) / float(equity)
    roe = _clamp(roe, -1.0, 1.0)
    payout = 0.5
    book = float(equity)
    pv = 0.0
    for year in range(1, years + 1):
        roe_t = cost_equity + (roe - cost_equity) * max(1 - (year - 1) / max(years - 1, 1), 0)
        residual = (roe_t - cost_equity) * book
        pv += residual / (1 + cost_equity) ** year
        # Book grows by retained earnings (ROE x book x (1-payout)), not by
        # residual income. The old form understated book growth ~10x.
        book += roe_t * book * (1 - payout)
    value_equity = float(equity) + pv
    detail["calculation"] = (
        f"ROE {roe:.1%} fading to {cost_equity:.2%}; book {equity:,.0f} + "
        f"PV residual {pv:,.0f} = {value_equity:,.0f}; / {shares:,.0f} shares "
        f"= ${value_equity / shares:,.2f}"
    )
    return value_equity / float(shares), detail


def _dcf_quality(company: dict[str, Any], config: dict[str, Any]) -> float | None:
    """A transparent 0-100 quality score from available fundamentals."""
    score = 50.0
    margin = company.get("operating_margin")
    fcf = company.get("fcf")
    equity = company.get("equity")
    debt = company.get("total_debt")
    if margin is not None:
        score += 15 if margin > 0.15 else 5 if margin > 0 else -15
    if fcf is not None:
        score += 10 if fcf > 0 else -10
    if equity and debt is not None and equity > 0:
        leverage = float(debt) / float(equity)
        score += 10 if leverage < 0.5 else -15 if leverage > 1.5 else 0
    return _clamp(score, 0.0, 100.0)


def _company_methods(
    company: dict[str, Any],
    peer_rows: list[dict[str, Any]],
    peer_set: dict[str, Any] | None,
    config: dict[str, Any],
    *,
    history: dict[str, list[dict[str, Any]]] | None = None,
    peer_growth: float | None = None,
    peer_norm_ni: dict[str, float | None] | None = None,
) -> tuple[dict[str, float], dict[str, Any]]:
    history = history or {}
    valuation_config = config.get("valuation", {})
    max_pe = float(valuation_config.get("max_pe", 100))
    min_yield = float(valuation_config.get("min_fcf_yield", 0.01))
    max_price_multiple = float(valuation_config.get("max_multiple_of_price", 10.0))
    peer_min = int(valuation_config.get("peer_min", 5))
    min_comparable = int(valuation_config.get("peer_min_comparable", 2))
    peer_groups = dict(valuation_config.get("peer_groups") or {})
    archetype = str(company.get("archetype") or "pending")
    allowed_methods = list(
        valuation_config.get("archetype_methods", {}).get(
            archetype, valuation_config.get("methods", [])
        )
    )

    group = peer_groups.get(company.get("ticker"))
    if group:
        peer_rows = [row for row in peer_rows if peer_groups.get(row.get("ticker")) == group]
    peer_set_method = (peer_set or {}).get("method")
    peer_set_weak = bool(group or peer_set_method == "peer_group") and len(peer_rows) < min_comparable
    # A two-ticker peer group (e.g. APD/LIN industrial gases) has exactly one
    # comparable per name, so gating multiples at peer_min_comparable=2 made
    # group multiples unreachable and left APD with no fair value at all.
    # Policy: group multiples run with >=1 comparable, stay labelled weak
    # (confidence x0.7, explicit note); zero comparables still skips.
    group_no_peers = bool(group or peer_set_method == "peer_group") and len(peer_rows) == 0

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
    # Normalized peer P/E: each peer's market cap over ITS median-3y NI.
    # A spot peer P/E at a cyclical peak is compressed exactly when the
    # subject's normalized earnings need a through-cycle multiple; using
    # spot peer P/E was the structural reason pe_normalized screened
    # majors/semis at 0.2-0.4x price (live RVMD test, 2026-12-29).
    # Falls back to spot peer P/E when peer histories were not supplied
    # (pure-function callers/tests), labelled in the method detail.
    peer_pe_normalized: list[float] = []
    if peer_norm_ni:
        for row in peer_rows:
            norm_ni = peer_norm_ni.get(str(row.get("ticker") or "").upper())
            mult = _safe_div(row.get("market_cap"), norm_ni) if norm_ni else None
            if mult is not None and 0 < mult < max_pe:
                peer_pe_normalized.append(mult)
    peer_medians = {
        "ev_sales": _median(peer_ev_sales),
        "pe": _median(peer_pe),
        "pe_normalized": _median(peer_pe_normalized) if peer_pe_normalized else _median(peer_pe),
        "fcf_yield": _median(peer_fcf_yield),
    }
    peer_counts = {
        "ev_sales": len(peer_ev_sales),
        "pe": len(peer_pe),
        "fcf_yield": len(peer_fcf_yield),
    }

    # Keep the individual peer observations in the stored diagnostics. Without
    # them the reviewer can only see a median and has to trust the build.
    peer_members: list[dict[str, Any]] = []
    for row in peer_rows:
        ev_sales = _safe_div(row.get("enterprise_value"), row.get("revenue"))
        pe = _safe_div(row.get("market_cap"), row.get("net_income"))
        fcf_yield = _safe_div(row.get("fcf"), row.get("market_cap"))
        peer_members.append(
            {
                "ticker": row.get("ticker"),
                "name": row.get("company"),
                "market_cap": row.get("market_cap"),
                "enterprise_value": row.get("enterprise_value"),
                "revenue": row.get("revenue"),
                "net_income": row.get("net_income"),
                "fcf": row.get("fcf"),
                "ev_sales": ev_sales,
                "pe": pe,
                "fcf_yield": fcf_yield,
                "included": {
                    "ev_sales": ev_sales is not None and 0 < ev_sales < 50,
                    "pe": pe is not None and 0 < pe < max_pe,
                    "fcf_yield": fcf_yield is not None and fcf_yield > min_yield,
                },
            }
        )

    shares = company.get("shares")
    debt = company.get("total_debt") or 0.0
    cash = company.get("cash") or 0.0
    price = company.get("price")
    price_cap = float(price) * max_price_multiple if price else None

    details: dict[str, dict[str, Any]] = {}
    methods: dict[str, float] = {}

    def accept(method: str, value: float | None, detail: dict[str, Any]) -> None:
        detail.setdefault("label", METHOD_LABELS.get(method, method))
        if value is None or value <= 0:
            detail["reason"] = detail.get("reason") or "missing or non-positive input"
            details[method] = {**detail, "accepted": False}
            return
        if price_cap and value > price_cap:
            detail["reason"] = (
                f"rejected: ${value:,.0f} is more than {max_price_multiple:.0f}x the "
                f"${float(price):,.0f} market price; peer median is likely distorted"
            )
            details[method] = {**detail, "accepted": False, "value": value}
            return
        if price and price_cap and value < price / max_price_multiple:
            detail["reason"] = (
                f"rejected: ${value:,.0f} is less than 1/{max_price_multiple:.0f} of the "
                f"${float(price):,.0f} market price; the company and peer median are "
                "not comparable enough for this method"
            )
            details[method] = {**detail, "accepted": False, "value": value}
            return
        methods[method] = value
        details[method] = {**detail, "accepted": True, "value": value}

    multiple_enabled = not group_no_peers

    if "ev_sales" in allowed_methods:
        median = peer_medians["ev_sales"]
        revenue = company.get("revenue")
        equity_value = (
            median * revenue - debt + cash if median and revenue and revenue > 0 else None
        )
        value = (
            max(0.0, equity_value / shares)
            if equity_value is not None and shares and equity_value > 0
            else None
        )
        accept(
            "ev_sales",
            value if multiple_enabled else None,
            {
                "median": median,
                "peer_count": peer_counts["ev_sales"],
                "company_input": revenue,
                "input_label": "TTM revenue",
                "debt": debt,
                "cash": cash,
                "shares": shares,
                "equity_value": equity_value,
                "formula": "peer median EV/Sales x TTM revenue - debt + cash, / shares",
                "reason": None if multiple_enabled else "peer set is not comparable enough",
                "calculation": (
                    f"{median:.3f}x applied to {revenue:,.0f} revenue - {debt:,.0f} debt "
                    f"+ {cash:,.0f} cash = {equity_value:,.0f} equity; "
                    f"/ {shares:,.0f} shares = ${value:,.2f}/share"
                    if median and revenue and revenue > 0 and equity_value is not None
                    and shares and value is not None
                    else None
                ),
            },
        )

    if "pe" in allowed_methods:
        median = peer_medians["pe"]
        net_income = company.get("net_income")
        equity_value = median * net_income if median and net_income and net_income > 0 else None
        value = (
            max(0.0, equity_value / shares)
            if equity_value is not None and shares and equity_value > 0
            else None
        )
        accept(
            "pe",
            value if multiple_enabled else None,
            {
                "median": median,
                "peer_count": peer_counts["pe"],
                "company_input": net_income,
                "input_label": "TTM net income",
                "shares": shares,
                "equity_value": equity_value,
                "formula": "peer median P/E x TTM net income / shares",
                "reason": None if multiple_enabled else "peer set is not comparable enough",
                "calculation": (
                    f"{median:.3f}x applied to {net_income:,.0f} net income "
                    f"= {equity_value:,.0f} equity; / {shares:,.0f} shares "
                    f"= ${value:,.2f}/share"
                    if median and net_income and net_income > 0
                    and equity_value is not None and shares and value is not None
                    else None
                ),
            },
        )

    if "fcf_yield" in allowed_methods:
        median = peer_medians["fcf_yield"]
        fcf = company.get("fcf")
        implied_equity = fcf / median if median and fcf and fcf > 0 else None
        value = (
            max(0.0, implied_equity / shares)
            if implied_equity is not None and shares and implied_equity > 0
            else None
        )
        accept(
            "fcf_yield",
            value if multiple_enabled else None,
            {
                "median": median,
                "peer_count": peer_counts["fcf_yield"],
                "company_input": fcf,
                "input_label": "TTM free cash flow",
                "shares": shares,
                "implied_equity": implied_equity,
                "formula": "(TTM free cash flow / peer median FCF yield) / shares",
                "reason": None if multiple_enabled else "peer set is not comparable enough",
                "calculation": (
                    f"{fcf:,.0f} free cash flow / {median:.3%} peer yield "
                    f"= {implied_equity:,.0f} equity; / {shares:,.0f} shares "
                    f"= ${value:,.2f}/share"
                    if median and fcf and fcf > 0 and implied_equity is not None
                    and shares and value is not None
                    else None
                ),
            },
        )

    if "pe_normalized" in allowed_methods:
        # Mid-cycle earnings (mission/core lesson): peer-median P/E x median
        # of last 3 annual net incomes. Requires >=2 annuals; a single year
        # is spot earnings, not normalized, and is skipped, never guessed.
        median = peer_medians["pe_normalized"]
        _norm_years_cfg = valuation_config.get("normalized_years_by_archetype") or {}
        _norm_years = int(_norm_years_cfg.get(archetype, 3))
        norm_ni = _normalized_net_income(history, years=_norm_years)
        median_ni = norm_ni["median_3y"]
        equity_value = (
            median * median_ni
            if median and median_ni and median_ni > 0
            else None
        )
        value = (
            equity_value / shares
            if equity_value is not None and shares and equity_value > 0
            else None
        )
        accept(
            "pe_normalized",
            value if multiple_enabled else None,
            {
                "median": median,
                "peer_count": peer_counts["pe"],
                "peer_multiple_basis": (
                    "peer market cap / peer median-3y NI"
                    if peer_pe_normalized
                    else "peer spot P/E (peer histories not supplied)"
                ),
                "company_input": median_ni,
                "input_label": f"median of last {_norm_years} annual net incomes (normalized window)",
                "n_years": norm_ni["n_years"],
                "shares": shares,
                "equity_value": equity_value,
                "formula": (
                    "peer median normalized P/E x median(last N annual net income) / shares"
                ),
                "reason": None
                if multiple_enabled
                else "peer set is not comparable enough",
                "calculation": (
                    f"{median:.3f}x applied to normalized net income "
                    f"{median_ni:,.0f} (median of {norm_ni['values']}) "
                    f"= {equity_value:,.0f} equity; / {shares:,.0f} shares "
                    f"= ${value:,.2f}/share"
                    if median and median_ni and median_ni > 0
                    and equity_value is not None and shares and value is not None
                    else None
                ),
            },
        )

    if "dividend_yield" in allowed_methods:
        peer_yields = [
            _safe_div(row.get("dividends_paid"), row.get("market_cap"))
            for row in peer_rows
            if row.get("dividends_paid") and row.get("market_cap")
        ]
        peer_yields = [
            y for y in peer_yields if y is not None and 0 < y < 0.15
        ]
        median_yield = _median(peer_yields)
        dividends = company.get("dividends_paid")
        implied_equity = (
            float(dividends) / median_yield
            if median_yield and dividends and float(dividends) > 0
            else None
        )
        value = (
            implied_equity / shares
            if implied_equity is not None and shares and implied_equity > 0
            else None
        )
        accept(
            "dividend_yield",
            value if multiple_enabled else None,
            {
                "median": median_yield,
                "peer_count": len(peer_yields),
                "company_input": dividends,
                "input_label": "TTM dividends paid",
                "shares": shares,
                "implied_equity": implied_equity,
                "formula": "(dividends paid / peer median dividend yield) / shares",
                "reason": None
                if multiple_enabled
                else "peer set is not comparable enough",
            },
        )

    if "book_value" in allowed_methods:
        equity_book = company.get("equity")
        value = (
            float(equity_book) / shares
            if equity_book and float(equity_book) > 0 and shares
            else None
        )
        accept(
            "book_value",
            value,
            {
                "company_input": equity_book,
                "input_label": "book equity",
                "shares": shares,
                "formula": "book equity / shares (cross-check only)",
                "reason": None,
            },
        )

    if "dcf" in allowed_methods:
        value, detail = dcf_value(company, config, history)
        accept("dcf", value, detail)

    if "epv" in allowed_methods:
        value, detail = epv_value(company, config)
        accept("epv", value, detail)

    if "residual_income" in allowed_methods:
        value, detail = residual_income_value(company, config)
        accept("residual_income", value, detail)

    if "midcycle_ebitda" in allowed_methods:
        # Through-cycle EBITDA: average annual (operating income + D&A),
        # period-aligned, at the peer median EV/EBITDA. The cyclical-sector
        # recipe (docs/12-21): never capitalize spot peak/trough earnings.
        _oi = _by_period(history, "operating_income")
        _depr = _by_period(history, "depreciation_amortization")
        _ebitda_years = [_oi[p] + _depr[p] for p in sorted(_oi) if p in _depr]
        _avg_ebitda = (
            sum(_ebitda_years[-5:]) / len(_ebitda_years[-5:])
            if len(_ebitda_years) >= 2
            else None
        )
        _peer_multiples = []
        for _row in peer_rows:
            _ebitda = None
            if _row.get("operating_income") is not None and _row.get("depreciation_amortization") is not None:
                _ebitda = float(_row["operating_income"]) + float(_row["depreciation_amortization"])
            _mult = _safe_div(_row.get("enterprise_value"), _ebitda) if _ebitda else None
            if _mult is not None and 0 < _mult < 40:
                _peer_multiples.append(_mult)
        _median_mult = _median(_peer_multiples)
        _equity_value = (
            _median_mult * _avg_ebitda - debt + cash
            if _median_mult and _avg_ebitda and _avg_ebitda > 0
            else None
        )
        _value = (
            _equity_value / shares
            if _equity_value is not None and shares and _equity_value > 0
            else None
        )
        accept(
            "midcycle_ebitda",
            _value if multiple_enabled else None,
            {
                "median": _median_mult,
                "peer_count": len(_peer_multiples),
                "company_input": _avg_ebitda,
                "input_label": "avg annual EBITDA (last <=5y, operating income + D&A)",
                "debt": debt,
                "cash": cash,
                "shares": shares,
                "equity_value": _equity_value,
                "formula": "peer median EV/EBITDA x avg annual EBITDA - debt + cash, / shares",
                "reason": None if multiple_enabled else "peer set is not comparable enough",
            },
        )

    if "ffo" in allowed_methods:
        # FFO proxy (REITs): NI + D&A. XBRL company facts do not carry reported
        # FFO/AFFO uniformly; labelled proxy, peer P/FFO from same construction.
        def _ffo_of(row: dict[str, Any]) -> float | None:
            if row.get("net_income") is None or row.get("depreciation_amortization") is None:
                return None
            return float(row["net_income"]) + float(row["depreciation_amortization"])

        _peer_yields = []
        for _row in peer_rows:
            _f = _ffo_of(_row)
            _y = _safe_div(_f, _row.get("market_cap")) if _f else None
            if _y is not None and 0 < _y < 0.25:
                _peer_yields.append(_y)
        _median_yield = _median(_peer_yields)
        _company_ffo = _ffo_of(company)
        _implied_equity = (
            _company_ffo / _median_yield
            if _median_yield and _company_ffo and _company_ffo > 0
            else None
        )
        _value = (
            _implied_equity / shares
            if _implied_equity is not None and shares and _implied_equity > 0
            else None
        )
        accept(
            "ffo",
            _value if multiple_enabled else None,
            {
                "median": _median_yield,
                "peer_count": len(_peer_yields),
                "company_input": _company_ffo,
                "input_label": "FFO proxy (net income + D&A)",
                "shares": shares,
                "implied_equity": _implied_equity,
                "formula": "(NI + D&A) / peer median FFO yield, / shares",
                "reason": None if multiple_enabled else "peer set is not comparable enough",
            },
        )

    trend = trend_metrics(company, history)
    reverse = implied_growth_from_price(company, config)
    peg = None
    if company.get("market_cap") and company.get("net_income") and company["net_income"] > 0:
        pe = float(company["market_cap"]) / float(company["net_income"])
        growth = trend.get("revenue_cagr_3y") or company.get("revenue_growth_yoy")
        if growth and growth > 0:
            peg = pe / (growth * 100)
    trend["peg"] = peg
    trend["peer_revenue_growth"] = peer_growth
    trend["growth_vs_peers"] = (
        float(company["revenue_growth_yoy"]) - peer_growth
        if company.get("revenue_growth_yoy") is not None and peer_growth is not None
        else None
    )

    cash = company.get("cash")
    ocf = company.get("operating_cash_flow")
    burn = abs(float(ocf)) if ocf is not None and float(ocf) < 0 else None
    runway = float(cash) / burn if cash and burn and burn > 0 else None
    clinical = None
    if archetype in {"late_clinical_biotech", "early_clinical_biotech", "platform_biotech"}:
        clinical = {
            "cash": cash,
            "annual_burn": burn,
            "cash_runway_years": runway,
            "revenue_ttm": company.get("revenue_ttm"),
            "net_income_ttm": company.get("net_income_ttm"),
            "fcf_ttm": company.get("fcf"),
            "enterprise_value": company.get("enterprise_value"),
            "ev_sales": _safe_div(company.get("enterprise_value"), company.get("revenue")),
            "note": (
                "Clinical-stage value is the risk-adjusted sum of pipeline assets (rNPV), "
                "not a peer revenue multiple. rNPV remains an open Phase 4 item; until "
                "then only cash, burn and runway are shown."
            ),
        }

    if archetype in {"late_clinical_biotech", "early_clinical_biotech", "platform_biotech"}:
        status = "clinical_stage"
        note = (
            "Peer multiples and DCF are skipped for clinical-stage biotech. Value depends "
            "on pipeline assets, phase/approval probability and cash runway."
        )
    elif not allowed_methods:
        status = "no_method"
        note = "No valuation method is configured for this archetype."
    elif methods:
        status = "multiple_range"
        note = "Range is the min/median/max of accepted methods, intrinsic and relative."
    elif peer_set_weak:
        status = "insufficient_peers"
        note = (
            "The documented peer group has fewer than two comparable companies, so "
            "relative methods were skipped. Intrinsic methods were also unavailable."
        )
    else:
        status = "insufficient_inputs"
        note = (
            "No method passed the input and plausibility filters for this company. "
            "Rejected methods and reasons are listed below."
        )

    _rec_years = int(
        (valuation_config.get("normalized_years_by_archetype") or {}).get(archetype, 3)
    )
    recipe_diag = sector_recipe_diagnostics(
        company, history, peer_growth=peer_growth, norm_years=_rec_years
    )

    return methods, {
        "sector_recipe": recipe_diag,
        "valuation_status": status,
        "valuation_note": note,
        "allowed_methods": allowed_methods,
        "method_details": details,
        "peer_medians": peer_medians,
        "peer_counts": peer_counts,
        "peer_members": peer_members,
        "peer_set_method": (peer_set or {}).get("method"),
        "peer_set_count": (peer_set or {}).get("member_count", len(peer_rows)),
        "peer_group": group,
        "peer_set_weak": peer_set_weak,
        "peer_set_note": (
            f"{len(peer_rows)} comparable peer(s) in group {group}; below the configured "
            f"minimum of {min_comparable} for full strength. Relative methods run on the "
            f"available comparable(s) and confidence is penalised."
            if peer_set_weak
            else (
                f"{len(peer_rows)} same-archetype peers; below the configured "
                f"minimum of {peer_min}. The set stays inside the archetype rather "
                "than mixing business models."
                if len(peer_rows) < peer_min
                else "Same archetype; market-cap bucket when the bucket has enough names."
            )
        ),
        "inputs": {
            "price": price,
            "price_date": _serialise(company.get("price_date")),
            "shares": shares,
            "market_cap": company.get("market_cap"),
            "enterprise_value": company.get("enterprise_value"),
            "total_debt": company.get("total_debt"),
            "cash": cash,
            "revenue_ttm": company.get("revenue_ttm"),
            "revenue": company.get("revenue"),
            "net_income_ttm": company.get("net_income_ttm"),
            "net_income": company.get("net_income"),
            "fcf_ttm": company.get("fcf"),
            "gross_margin": company.get("gross_margin"),
            "operating_margin": company.get("operating_margin"),
            "revenue_growth_yoy": company.get("revenue_growth_yoy"),
            "shares_source": company.get("shares_source"),
            "shares_as_of": _serialise(company.get("shares_as_of")),
            "share_based_compensation": company.get("share_based_compensation"),
            "dividends_paid": company.get("dividends_paid"),
            "capex": company.get("capex"),
            "inventory": company.get("inventory"),
            "equity": company.get("equity"),
        },
        "clinical": clinical,
        "cash": cash,
        "operating_cash_flow": ocf,
        "annual_burn": burn,
        "cash_runway_years": runway,
        "max_multiple_of_price": max_price_multiple,
        "trend": trend,
        "reverse_dcf": reverse,
        "discount": cost_of_capital(company, config),
        "quality_score": _dcf_quality(company, config),
    }


def _risk_flags(
    diagnostics: dict[str, Any], company: dict[str, Any], config: dict[str, Any]
) -> list[dict[str, Any]]:
    """Explicit, thresholded observations. These are not a probability."""
    quality = (config.get("valuation", {}) or {}).get("quality", {}) or {}
    trend = diagnostics.get("trend") or {}
    reverse = diagnostics.get("reverse_dcf") or {}
    fair_mid = diagnostics.get("fair_mid")
    price = company.get("price")
    upside = (fair_mid / price - 1) if fair_mid and price else None
    flags: list[dict[str, Any]] = []

    def add(key: str, label: str, active: bool, detail: str, threshold: str) -> None:
        flags.append(
            {"key": key, "label": label, "active": active, "detail": detail, "threshold": threshold}
        )

    growth_gap = trend.get("growth_vs_peers")
    add(
        "share_loss_proxy",
        "Revenue growth is losing ground to peers",
        growth_gap is not None and growth_gap < float(quality.get("share_loss_gap", -0.05)),
        f"{growth_gap:+.1%} versus the peer median" if growth_gap is not None else "peer growth unavailable",
        f"revenue growth - peer median < {float(quality.get('share_loss_gap', -0.05)):.0%}",
    )
    margin_trend = trend.get("margin_trend")
    add(
        "margin_erosion",
        "Operating margin is falling",
        margin_trend is not None and margin_trend < -0.02,
        f"{margin_trend:+.1%} versus three years ago" if margin_trend is not None else "history unavailable",
        "margin change < -2pp over three years",
    )
    fcf_trend = trend.get("fcf_trend")
    add(
        "fcf_deterioration",
        "Free cash flow is falling",
        fcf_trend is not None and fcf_trend < 0,
        f"{fcf_trend:+,.0f} versus three years ago" if fcf_trend is not None else "history unavailable",
        "FCF below its level three years ago",
    )
    peg = trend.get("peg")
    add(
        "high_peg",
        "PEG above the quality threshold",
        peg is not None and peg > float(quality.get("high_peg", 3.0)),
        f"PEG {peg:.2f}" if peg is not None else "PEG unavailable",
        f"PEG > {float(quality.get('high_peg', 3.0)):.1f}",
    )
    implied = reverse.get("implied_growth") if reverse else None
    historical = trend.get("revenue_cagr_3y")
    add(
        "implied_growth_high",
        "Price implies more growth than history supports",
        implied is not None
        and historical is not None
        and implied > historical + float(quality.get("implied_growth_gap", 0.05)),
        f"implied {implied:.1%} vs 3y revenue CAGR {historical:.1%}"
        if implied is not None and historical is not None
        else "reverse DCF unavailable",
        "implied growth > 3y growth + 5pp",
    )
    equity = company.get("equity")
    debt = company.get("total_debt")
    leverage = debt / equity if equity and debt is not None and equity > 0 else None
    add(
        "high_leverage",
        "Debt is high relative to book equity",
        leverage is not None and leverage > float(quality.get("max_debt_to_equity", 1.5)),
        f"debt / equity {leverage:.2f}x" if leverage is not None else "leverage unavailable",
        f"debt / equity > {float(quality.get('max_debt_to_equity', 1.5)):.1f}x",
    )
    value_trap = (
        upside is not None
        and upside > float(quality.get("value_trap_upside", 0.30))
        and (
            (growth_gap is not None and growth_gap < 0)
            or (margin_trend is not None and margin_trend < 0)
            or (fcf_trend is not None and fcf_trend < 0)
        )
    )
    add(
        "value_trap",
        "Cheap for a reason: trend is deteriorating",
        bool(value_trap),
        f"upside {upside:+.0%} with negative trend" if value_trap and upside is not None else "no conflict",
        "upside > 30% and at least one deterioration flag",
    )
    return flags


def _composite(
    diagnostics: dict[str, Any],
    *,
    graph: dict[str, Any] | None,
    config: dict[str, Any],
) -> dict[str, Any]:
    weights = ((config.get("valuation", {}) or {}).get("composite_weights") or {})
    fair_mid = diagnostics.get("fair_mid")
    price = (diagnostics.get("inputs") or {}).get("price")
    upside = (fair_mid / price - 1) if fair_mid and price else None
    valuation_score = 50.0 + 50.0 * _clamp(upside or 0.0, -1.0, 1.0)
    graph_score = float((graph or {}).get("best_chokepoint") or 0.0)
    quality = float(diagnostics.get("quality_score") or 50.0)
    flags = diagnostics.get("risk_flags") or []
    trend = diagnostics.get("trend") or {}
    trend_score = 50.0
    growth_gap = trend.get("growth_vs_peers")
    if growth_gap is not None:
        trend_score += 25.0 * _clamp(growth_gap / 0.20, -1.0, 1.0)
    if trend.get("fcf_trend") is not None:
        trend_score += 15.0 if trend["fcf_trend"] > 0 else -15.0
    if trend.get("margin_trend") is not None:
        trend_score += 10.0 if trend["margin_trend"] > 0 else -10.0
    trend_score = _clamp(trend_score, 0.0, 100.0)
    penalty = 10.0 * sum(1 for flag in flags if flag["active"])
    total = (
        float(weights.get("valuation", 0.40)) * valuation_score
        + float(weights.get("graph", 0.30)) * graph_score
        + float(weights.get("quality", 0.15)) * quality
        + float(weights.get("trend", 0.15)) * trend_score
        - penalty
    )
    return {
        "score": round(_clamp(total, 0.0, 100.0), 1),
        "components": {
            "valuation": round(valuation_score, 1),
            "graph": round(graph_score, 1),
            "quality": round(quality, 1),
            "trend": round(trend_score, 1),
            "risk_penalty": round(penalty, 1),
        },
        "weights": weights,
        "qualified": bool((graph or {}).get("qualified")),
        "note": "Composite is a ranking device, not a probability or a target price.",
    }


def compute_valuation(
    company: dict[str, Any],
    peer_rows: list[dict[str, Any]],
    peer_set: dict[str, Any] | None,
    config: dict[str, Any],
    *,
    history: dict[str, list[dict[str, Any]]] | None = None,
    peer_growth: float | None = None,
    peer_norm_ni: dict[str, float | None] | None = None,
    exposure: dict[str, Any] | None = None,
    pipeline_programs: list[dict[str, Any]] | None = None,
    filing_signal: dict[str, Any] | None = None,
    price_deck_cfg: dict[str, Any] | None = None,
    peak_registry: list[dict[str, Any]] | None = None,
    rnpv_cfg: dict[str, Any] | None = None,
    promise_cfg: dict[str, Any] | None = None,
    mc_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pure per-company valuation (no DB writes).

    This is the exact computation ``build`` persists, factored out so the
    Phase 6 backtest can recompute point-in-time valuations for a past date
    without clobbering the current ``company_valuation`` rows.
    """
    methods, diagnostics = _company_methods(
        company,
        peer_rows,
        peer_set,
        config,
        history=history or {},
        peer_growth=peer_growth,
        peer_norm_ni=peer_norm_ni,
    )
    # Filing-text signals (D3/D4): fresh registry entry (<=540d at price
    # date) surfaces backlog/allowed-ROE/PV-10 harvested from the latest
    # 10-K. PV-10 standardized measure becomes a cross-check method for
    # upstream/integrated names (never primary: the SEC deck is a trailing
    # 12-month average price, and the D2 probability-weighted deck needs
    # reserve volumes that are not yet ingested). Stale/absent entries keep
    # the honest *_not_in_value flags in sector_recipe.
    # D2 deck: probability-weighted scenario context for reserve-based
    # names (weights annotate the NAV gap; they do not revalue PV-10).
    if price_deck_cfg and str(company.get("archetype") or "") in _NAV_GAP_ARCHETYPES:
        diagnostics["price_deck"] = {
            "as_of": price_deck_cfg.get("as_of"),
            "series": price_deck_cfg.get("series"),
            "current": price_deck_cfg.get("current"),
            "stationary_weights": (price_deck_cfg.get("weights") or {}).get("stationary"),
            "tiers": [
                {k: t.get(k) for k in ("regime", "lower", "upper")}
                for t in (price_deck_cfg.get("tiers") or [])
            ],
            "note": (
                "Scenario weights for a future reserve NAV deck (D2): "
                "historical regime-transition stationary distribution, "
                "oil only. Current PV-10 cross-check uses the filing's "
                "own SEC deck."
            ),
        }

    _fs_fresh = False
    if filing_signal:
        from .extract.filing_signals import is_fresh as _fs_is_fresh

        _pd = company.get("price_date")
        _fs_fresh = _fs_is_fresh(
            filing_signal, _pd if isinstance(_pd, date) else date.today()
        )
    if _fs_fresh and filing_signal:
        diagnostics["filing_signals"] = {
            k: filing_signal.get(k)
            for k in (
                "as_of", "source_form", "source_url", "backlog_usd",
                "backlog_evidence", "book_to_bill", "allowed_roe_pct",
                "allowed_roe_evidence", "pv10_standardized_measure_usd",
                "pv10_evidence", "noi_usd", "noi_evidence",
                "cover_shares_outstanding", "cover_shares_evidence",
            )
            if filing_signal.get(k) is not None
        }
        _recipe = diagnostics.get("sector_recipe") or {}
        _niv = list(_recipe.get("not_in_value") or [])
        _notes = dict(_recipe.get("not_in_value_notes") or {})
        if filing_signal.get("backlog_usd") and "backlog_not_in_value" in _niv:
            _niv.remove("backlog_not_in_value")
            _notes.pop("backlog_not_in_value", None)
        if (
            filing_signal.get("allowed_roe_pct") is not None
            and "allowed_roe_not_in_value" in _niv
        ):
            _niv.remove("allowed_roe_not_in_value")
            _notes.pop("allowed_roe_not_in_value", None)
        _recipe["not_in_value"] = _niv
        _recipe["not_in_value_notes"] = _notes
        diagnostics["sector_recipe"] = _recipe
        _pv10 = filing_signal.get("pv10_standardized_measure_usd")
        _arch = str(company.get("archetype") or "")
        if _pv10 and _arch in {"upstream", "integrated"}:
            _shares = company.get("shares")
            _eq = (
                float(_pv10)
                - float(company.get("total_debt") or 0.0)
                + float(company.get("cash") or 0.0)
            )
            _val = _eq / float(_shares) if _shares and _eq > 0 else None
            _price = company.get("price")
            _detail: dict[str, Any] = {
                "label": METHOD_LABELS["pv10_nav"],
                "formula": (
                    "(SEC standardized measure of discounted future net cash "
                    "flows from proved reserves - total debt + cash) / shares; "
                    "cross-check only, SEC trailing-12m-average price deck"
                ),
                "company_input": _pv10,
                "input_label": "PV-10 standardized measure (latest 10-K)",
                "registry_as_of": filing_signal.get("as_of"),
                "evidence": filing_signal.get("pv10_evidence"),
            }
            if _val is not None and _price and not (
                float(_price) / 10.0 <= _val <= float(_price) * 10.0
            ):
                _detail["reason"] = "outside 10x plausibility band vs price"
                _val = None
            if _val is not None and _val > 0:
                methods["pv10_nav"] = _val
                diagnostics["method_details"]["pv10_nav"] = {
                    **_detail, "accepted": True, "value": _val,
                }
            else:
                diagnostics["method_details"]["pv10_nav"] = {
                    **_detail, "accepted": False,
                    "reason": _detail.get("reason") or "missing or non-positive input",
                }

    values = [value for value in methods.values() if value is not None and value > 0]
    fair_low = min(values) if values else None
    fair_high = max(values) if values else None
    fair_mid = _median(values)
    # Primary-recipe anchor (docs/23 P0): for configured archetypes the
    # midpoint is the first available primary method, not the median of
    # incompatible methods (EPV/residual-income are no-growth anchors and
    # drag growth compounders' medians far below any earnings-based value).
    _primary_value, _primary_name = _primary_mid(
        methods, str(company.get("archetype") or ""), config
    )
    if _primary_value is not None:
        fair_mid = _primary_value
    diagnostics["primary_method"] = _primary_name

    # Phase 4D healthcare recipe: development-stage archetypes are valued by
    # rNPV sum-of-the-parts (docs/11), not by earnings methods (which return
    # nothing pre-revenue). Range becomes failure / SOTP / success per share.
    rnpv_result: dict[str, Any] | None = None
    _archetype = str(company.get("archetype") or "")
    _in_promise_registry = bool(
        promise_cfg and str(company.get("ticker") or "").upper() in (promise_cfg.get("companies") or {})
    )
    _low_revenue = not company.get("revenue") or float(company.get("revenue") or 0) < 1_000_000_000
    if (
        (_archetype in {"late_clinical_biotech", "platform_biotech", "early_clinical_biotech"}
         or (_in_promise_registry and _low_revenue))
        and pipeline_programs
        and peak_registry
        and rnpv_cfg
        and company.get("ticker")
    ):
        matched = rnpv.match_programs(pipeline_programs, peak_registry, str(company["ticker"]))
        if matched:
            price_date = company.get("price_date")
            as_of = price_date if isinstance(price_date, date) else date.today()
            sotp_company = {
                "cash": company.get("cash"),
                "total_debt": company.get("total_debt"),
                "shares": company.get("shares"),
                "rnd": company.get("rnd"),
                "sga": company.get("sga"),
                "archetype": company.get("archetype"),
                "price": company.get("price"),
            }
            rnpv_result = rnpv.sotp_value(
                company=sotp_company, programs=matched, cfg=rnpv_cfg, as_of=as_of
            )
    if rnpv_result:
        methods["rnpv_sotp"] = rnpv_result["per_share"]
        values = [value for value in methods.values() if value is not None and value > 0]
        fair_low = rnpv_result["failure_per_share"]
        fair_mid = rnpv_result["per_share"]
        fair_high = rnpv_result["success_per_share"]
        diagnostics["valuation_status"] = "rnpv_sotp"
        diagnostics["valuation_note"] = (
            "Development-stage SOTP rNPV (docs/11): fair_low=failure value, "
            "fair_mid=sum-of-the-parts value, fair_high=lead-program success value. "
            "See metrics.rnpv for per-program probabilities and implied PoS."
        )
        diagnostics["rnpv"] = {
            **rnpv_result,
            "unmatched_program_count": max(0, len(pipeline_programs or []) - len(rnpv_result["programs"])),
        }
        # Phase 4E promise regime (VC/acquirer lens, docs/11): conditional PoS
        # after documented data signals + global multi-indication peaks +
        # follower options + acquisition ceiling. When registered, fair_mid
        # becomes the promise base and fair_high the promise ceiling; the
        # conservative SOTP above remains metrics.rnpv (the floor).
    promise_result: dict[str, Any] | None = None
    # Registry membership is a manual opt-in for the clinical/launch recipe
    # (docs/23 P1): do not gate it on revenue — a launch-stage name like
    # INSM with >$1B revenue still needs the peak/launch lens, not trailing
    # EV/Sales.
    if (
        promise_cfg
        and company.get("ticker")
        and str(company["ticker"]).upper() in (promise_cfg.get("companies") or {})
        and rnpv_cfg
    ):
        _price_date = company.get("price_date")
        _as_of = _price_date if isinstance(_price_date, date) else date.today()
        promise_result = promise_mod.compute_promise(
            company={
                "cash": company.get("cash"),
                "total_debt": company.get("total_debt"),
                "shares": company.get("shares"),
                "archetype": company.get("archetype"),
                "price": company.get("price"),
                "cash_runway_years": diagnostics.get("cash_runway_years"),
            },
            ticker=str(company["ticker"]),
            pipeline_rows=pipeline_programs or [],
            matched_v1=matched if rnpv_result else [],
            conservative=rnpv_result,
            rnpv_cfg=rnpv_cfg,
            promise_cfg=promise_cfg,
            as_of=_as_of,
        )
    if promise_result:
        diagnostics["promise"] = promise_result
        methods["promise_value"] = promise_result["promise_base_per_share"]
        values = [value for value in methods.values() if value is not None and value > 0]
        _pre_revenue = not company.get("revenue") or float(company.get("revenue") or 0) < 100_000_000
        _approved_lead = any(
            bool((p or {}).get("approved")) for p in (promise_result.get("programs") or [])
        )
        if (
            _archetype in {"late_clinical_biotech", "platform_biotech", "early_clinical_biotech"}
            or _pre_revenue
            or _approved_lead
        ):
            # Clinical/pre-revenue names: promise base becomes the fair midpoint.
            fair_mid = promise_result["promise_base_per_share"]
            fair_high = max(float(promise_result["promise_high_per_share"]), float(fair_mid))
            diagnostics["valuation_note"] = (
                "Promise-regime value (docs/11 Phase 4E): fair_mid = conditional-PoS "
                "global-peak SOTP base; fair_low = conservative failure value; "
                "fair_high = acquisition-lens ceiling. Regime and implied assumptions "
                "in metrics.promise."
            )

    # Phase 4F biotech Monte Carlo (docs/11): distribution around an anchored
    # base — the conditional promise base for promise-registered names
    # (2026-12-28 re-anchor: conditional PoS + global peaks, so percentiles
    # are comparable to the promise panel above), else the conservative
    # SOTP floor. metrics.biotech_mc never feeds fair_low/mid/high.
    if mc_cfg and rnpv_result:
        if promise_result:
            mc_programs = [
                {
                    "intervention": det.get("intervention"),
                    "area": det.get("area"),
                    "ptrs": det.get("ptrs_conditional"),
                    "ptrs_sim": det.get("ptrs_conditional"),
                    "rnpv_usd": det.get("rnpv_usd"),
                    "unrisked_npv_usd": det.get("unrisked_npv_usd"),
                    "launch_offset_years": det.get("launch_offset_years"),
                    "peak_global_usd": det.get("peak_global_usd"),
                    "peak_low_usd": det.get("peak_low_usd"),
                    "peak_high_usd": det.get("peak_high_usd"),
                    "approved": bool(det.get("approved")),
                    "cure": False,
                    "ex_us_multiplier": None,
                }
                for det in (promise_result.get("programs") or [])
            ]
            mc_anchor = "promise_base_conditional"
        else:
            _entry_by_nct = {
                str(m_.get("nct_id") or ""): (m_.get("peak_entry") or {}) for m_ in (matched or [])
            }
            mc_programs = []
            for prog in rnpv_result["programs"]:
                entry = _entry_by_nct.get(str(prog.get("nct_id") or ""), {})
                mc_programs.append(
                    {
                        **prog,
                        "area": entry.get("area") or prog.get("area"),
                        "cure": bool(entry.get("cure")),
                        "ex_us_multiplier": entry.get("ex_us_multiplier"),
                    }
                )
            mc_anchor = "rnpv_sotp_conservative"
        _burn = None
        if company.get("rnd") is not None and company.get("sga") is not None:
            _burn = float(company["rnd"]) + float(company["sga"])
        mc_result = biotech_mc.simulate_company_mc(
            {
                "cash": company.get("cash"),
                "total_debt": company.get("total_debt"),
                "shares": company.get("shares"),
                "archetype": company.get("archetype"),
                "price": company.get("price"),
                "cash_runway_years": diagnostics.get("cash_runway_years"),
                "annual_burn_usd": _burn,
            },
            mc_programs,
            mc_cfg,
            corp_pv_usd=float(rnpv_result.get("corporate_cost_pv_usd") or 0.0),
            anchor=mc_anchor,
        )
        if mc_result:
            diagnostics["biotech_mc"] = mc_result

    # Coverage audit (docs/11 §9): a commercial-pharma name with Phase-3
    # pipeline but no clinical recipe (rNPV/promise/MC) and no LOE cliff is
    # being valued as a pure earnings company while binary pipeline risk is
    # invisible in the outputs — surface that instead of hiding it.
    if (
        _archetype == "commercial_pharma"
        and pipeline_programs
        and not rnpv_result
        and not promise_result
        and not _loe_entries(company)
    ):
        _n_p3 = sum(
            1 for p in pipeline_programs if "PHASE3" in str(p.get("phases") or "")
        )
        if _n_p3:
            diagnostics["pipeline_not_in_value"] = {
                "phase3_program_count": _n_p3,
                "note": (
                    "No product/pipeline-level recipe (rNPV/promise/LOE) is "
                    "registered for this name: Phase-3 pipeline and patent-"
                    "cliff risk sit outside the generic fair value. Add "
                    "peak_sales/promise/loe registry entries with evidence "
                    "to model them."
                ),
            }

    diagnostics["methods"] = methods
    diagnostics["fair_mid"] = fair_mid
    diagnostics["risk_flags"] = _risk_flags(diagnostics, company, config)
    # Recipe-specific risk flags (peak/trough cycle, SBC drag, capex
    # intensity, NI volatility, inventory build) join the penalised set;
    # *_not_in_value gaps stay informational in sector_recipe, not risk flags.
    _recipe_flags = (diagnostics.get("sector_recipe") or {}).get("flags") or []
    diagnostics["risk_flags"] = diagnostics["risk_flags"] + [
        f for f in _recipe_flags if f.get("active")
    ]
    diagnostics["graph"] = exposure
    diagnostics["composite"] = _composite(diagnostics, graph=exposure, config=config)

    price = company.get("price")
    confidence = 0.0
    if price and values:
        confidence = _confidence(
            len(values), fair_low, fair_mid, fair_high,
            weak_peers=bool(diagnostics.get("peer_set_weak")),
        )
    diagnostics["confidence_detail"] = {
        "value": round(confidence, 3),
        "formula": (
            "0.20 + 0.08 x accepted methods (max 6) + 0.35 x agreement "
            "(agreement counts only with >=2 methods); x0.7 weak peer set; "
            "caps: <2 methods => <=0.35, high/low > 2.5 => <=0.55 (docs/23 P0)"
        ),
        "accepted_methods": len(values),
        "method_agreement": round(
            1.0 - (fair_high - fair_low) / fair_mid, 3
        )
        if fair_mid and fair_low is not None and fair_high is not None
        else None,
        "peer_count": len(peer_rows),
    }
    ev = company.get("enterprise_value")
    revenue = company.get("revenue")
    net_income = company.get("net_income")
    metrics = _serialise({
        **diagnostics,
        "fair_value_by_method": methods,
        "company_ev_sales": _safe_div(ev, revenue),
        "company_pe": (
            _safe_div(company.get("market_cap"), net_income)
            if net_income and net_income > 0
            else None
        ),
        "revenue_growth_yoy": company.get("revenue_growth_yoy"),
        "gross_margin": company.get("gross_margin"),
        "operating_margin": company.get("operating_margin"),
        "latest_quarter": _serialise(company.get("latest_quarter")),
        "latest_annual": _serialise(company.get("latest_annual")),
        "forms": company.get("forms", []),
    })
    return {
        "fair_low": fair_low,
        "fair_mid": fair_mid,
        "fair_high": fair_high,
        "confidence": confidence,
        "methods": methods,
        "diagnostics": diagnostics,
        "metrics": metrics,
        "peer_count": len(peer_rows),
    }


def build(conn, *, as_of: date | None = None) -> dict[str, Any]:
    config = load_config()
    version = str(config.get("valuation", {}).get("version", "preview"))
    as_of = as_of or date.today()
    company_snapshots = snapshots(conn, as_of=as_of)
    by_id = {row["company_id"]: row for row in company_snapshots}
    exposures = {
        row["company_id"]: row
        for row in db.fetch_all(conn, "select * from graph_company_exposure")
    }
    pipeline_by_company: dict[str, list[dict[str, Any]]] = {}
    for row in db.fetch_all(
        conn,
        "select company_id, nct_id, intervention_name, other_names, phases, primary_completion_date, overall_status from pipeline_program",
    ):
        pipeline_by_company.setdefault(row["company_id"], []).append(dict(row))
    try:
        peak_registry = rnpv.load_peak_registry()
        rnpv_cfg = rnpv.load_config()
    except Exception:
        peak_registry, rnpv_cfg = [], None
    try:
        promise_cfg = promise_mod.load_registry()
    except Exception:
        promise_cfg = None
    try:
        mc_cfg = biotech_mc.load_mc_config()
    except Exception:
        mc_cfg = None
    try:
        from .extract.filing_signals import entry_for_ticker, load_registry

        filing_signals_cfg = load_registry()
    except Exception:
        filing_signals_cfg = None
        entry_for_ticker = lambda _cfg, _t: None  # noqa: E731
    try:
        from . import deck as _deck_mod

        price_deck_cfg = _deck_mod.load_registry()
    except Exception:
        price_deck_cfg = None
    _nyears_cfg = (config.get("valuation", {}) or {}).get(
        "normalized_years_by_archetype"
    ) or {}
    norm_ni_by_cik: dict[tuple[str, int], float | None] = {}

    def _norm_ni_for(cik: str, archetype: Any) -> float | None:
        years = int(_nyears_cfg.get(str(archetype or ""), 3))
        key = (cik, years)
        if key not in norm_ni_by_cik:
            hist = annual_history(conn, cik, as_of=as_of)
            norm_ni_by_cik[key] = _normalized_net_income(hist, years=years)["median_3y"]
        return norm_ni_by_cik[key]

    rows = []
    evaluated = 0
    with_values = 0
    qualified_values = 0
    for company in company_snapshots:
        peer_set = peers.for_company(conn, company["company_id"])
        peer_rows = [
            by_id[member["company_id"]]
            for member in (peer_set or {}).get("members", [])
            if member["company_id"] in by_id
        ]
        growths = [
            row["revenue_growth_yoy"]
            for row in peer_rows
            if row.get("revenue_growth_yoy") is not None
        ]
        peer_growth = _median([float(value) for value in growths])
        peer_norm_ni = {
            str(r.get("ticker") or "").upper(): _norm_ni_for(r["cik"], r.get("archetype"))
            for r in peer_rows
            if r.get("ticker")
        }
        history = annual_history(conn, company["cik"], as_of=as_of)
        # Cover-page share substitution (filing_signals registry): filers
        # with no usable XBRL share facts (Visa, Constellation) state the
        # count on the 10-K cover. Fresh registry entry + >2x disagreement
        # with the snapshot count -> use the harvested count, recorded in
        # diagnostics inputs; otherwise XBRL stands untouched.
        _fs_entry = entry_for_ticker(
            filing_signals_cfg, str(company.get("ticker") or "")
        )
        if _fs_entry:
            from .extract.filing_signals import is_fresh as _fs_is_fresh2

            _cover = _fs_entry.get("cover_shares_outstanding")
            _snap_shares = company.get("shares")
            if (
                _cover
                and _fs_is_fresh2(_fs_entry, as_of)
                and (
                    not _snap_shares
                    or float(_cover) > 2 * float(_snap_shares)
                    or float(_cover) < 0.5 * float(_snap_shares)
                )
            ):
                company = {
                    **company,
                    "shares": float(_cover),
                    "shares_source": "filing_cover_harvest",
                    "shares_as_of": _fs_entry.get("as_of"),
                }
        exposure = exposures.get(company["company_id"])
        price = company.get("price")
        result = compute_valuation(
            company,
            peer_rows,
            peer_set,
            config,
            history=history,
            peer_growth=peer_growth,
            peer_norm_ni=peer_norm_ni,
            exposure=exposure,
            pipeline_programs=pipeline_by_company.get(company["company_id"], []),
            filing_signal=entry_for_ticker(
                filing_signals_cfg, str(company.get("ticker") or "")
            ),
            price_deck_cfg=price_deck_cfg,
            peak_registry=peak_registry,
            rnpv_cfg=rnpv_cfg,
            promise_cfg=promise_cfg,
            mc_cfg=mc_cfg,
        )
        fair_low = result["fair_low"]
        fair_mid = result["fair_mid"]
        fair_high = result["fair_high"]
        confidence = result["confidence"]
        if company.get("market_cap"):
            evaluated += 1
        if fair_mid is not None:
            with_values += 1
            if (exposure or {}).get("qualified"):
                qualified_values += 1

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
                Jsonb(result["metrics"]),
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
        "graph_qualified_with_fair_value": qualified_values,
    }


def _serialise(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _serialise(item) for key, item in value.items()}
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, list):
        return [_serialise(item) for item in value]
    if isinstance(value, (np.floating, np.integer)):
        return float(value)
    return value


def latest(conn) -> list[dict[str, Any]]:
    return db.fetch_all(
        conn,
        """
        select v.*, c.ticker, c.name, coalesce(c.archetype, 'pending') as archetype,
               c.sector_key
          from company_valuation v
          join company c on c.company_id = v.company_id
         order by v.confidence desc, v.fair_mid desc nulls last
        """,
    )


def upside(price: float | None, fair_mid: float | None) -> float | None:
    if price is None or fair_mid is None or float(price) <= 0:
        return None
    return float(fair_mid) / float(price) - 1.0


def explain(conn, ticker: str) -> dict[str, Any]:
    """Return the stored valuation row plus every diagnostic needed to audit it."""
    row = db.fetch_one(
        conn,
        """
        select v.*, c.ticker, c.name, c.cik, c.archetype, c.sector, c.sector_key
          from company_valuation v
          join company c on c.company_id = v.company_id
         where c.ticker = %s
        """,
        (ticker.upper(),),
    )
    if not row:
        raise ValueError(f"no valuation for {ticker.upper()}")
    return row
