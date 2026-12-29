"""Valuation gating tests: archetype-specific methods and rejection rules."""

from __future__ import annotations

import pytest

from ii.valuation import _company_methods, _composite, _confidence, _primary_mid, _risk_flags

CONFIG = {
    "valuation": {
        "peer_min": 5,
        "methods": ["ev_sales", "pe", "fcf_yield"],
        "archetype_methods": {
            "distributor": ["pe", "fcf_yield"],
            "late_clinical_biotech": [],
        },
        "max_pe": 100,
        "min_fcf_yield": 0.01,
        "max_multiple_of_price": 10.0,
    }
}


def _company(**overrides):
    company = {
        "ticker": "COR",
        "company": "Cencora",
        "archetype": "distributor",
        "price": 100.0,
        "price_date": None,
        "shares": 100.0,
        "market_cap": 10_000.0,
        "enterprise_value": 10_500.0,
        "total_debt": 1_000.0,
        "cash": 500.0,
        "revenue": 100_000.0,
        "net_income": 1_000.0,
        "fcf": -100.0,
        "operating_cash_flow": -100.0,
        "gross_margin": 0.04,
        "operating_margin": 0.01,
        "revenue_growth_yoy": 0.1,
    }
    company.update(overrides)
    return company


def _peer(**overrides):
    peer = {
        "ticker": "MCK",
        "company": "McKesson",
        "archetype": "distributor",
        "price": 50.0,
        "shares": 100.0,
        "market_cap": 5_000.0,
        "enterprise_value": 2_000.0,
        "revenue": 10_000.0,
        "net_income": 200.0,
        "fcf": 100.0,
    }
    peer.update(overrides)
    return peer


def test_confidence_caps_single_method_and_wide_ranges() -> None:
    # Single method: no agreement bonus, hard cap 0.35 (was 0.65).
    assert _confidence(1, 29.0, 29.0, 29.0) <= 0.35
    # Wide range (VRTX-like 127-372 around 211): capped at 0.55 despite 6 methods.
    assert _confidence(6, 127.0, 211.0, 372.0) <= 0.55
    # Tight multi-method agreement can still score high.
    assert _confidence(5, 95.0, 100.0, 105.0) > 0.75
    # No methods / no mid -> zero.
    assert _confidence(0, None, None, None) == 0.0
    assert _confidence(3, 10.0, None, 20.0) == 0.0


def test_primary_mid_anchors_to_recipe_not_median() -> None:
    config = {"valuation": {"primary_methods": {"commercial_pharma": ["pe", "dcf"]}}}
    methods = {"pe": 1130.0, "ev_sales": 614.0, "residual_income": 247.0}
    assert _primary_mid(methods, "commercial_pharma", config) == (1130.0, "pe")
    # Falls through the preference order when the primary is unavailable.
    assert _primary_mid({"dcf": 300.0}, "commercial_pharma", config) == (300.0, "dcf")
    # Unconfigured archetypes keep the median path.
    assert _primary_mid(methods, "bank", config) == (None, "median")


def test_distributor_never_uses_ev_sales_even_when_a_pharma_peer_is_present() -> None:
    # A pharma peer with a 6.6x EV/Sales multiple would imply an absurd value
    # for a 3%-gross-margin distributor. The archetype allowlist must win.
    peers = [_peer(), _peer(ticker="LLY", revenue=1_000.0, enterprise_value=6_600.0)]
    methods, diagnostics = _company_methods(_company(), peers, None, CONFIG)

    assert "ev_sales" not in methods
    assert "ev_sales" not in diagnostics["method_details"]
    assert methods["pe"] == 250.0
    assert diagnostics["valuation_status"] == "multiple_range"
    assert diagnostics["peer_members"][0]["ev_sales"] == 0.2
    assert diagnostics["peer_members"][1]["ev_sales"] == 6.6


def test_clinical_stage_stops_peer_multiples_and_reports_runway() -> None:
    company = _company(
        ticker="RVMD",
        archetype="late_clinical_biotech",
        cash=100.0,
        operating_cash_flow=-100.0,
        fcf=-100.0,
        net_income=-500.0,
        revenue=10.0,
        enterprise_value=1_000.0,
    )
    methods, diagnostics = _company_methods(company, [_peer()], None, CONFIG)

    assert methods == {}
    assert diagnostics["valuation_status"] == "clinical_stage"
    assert diagnostics["clinical"]["cash_runway_years"] == 1.0
    assert diagnostics["clinical"]["ev_sales"] == 100.0


def test_zero_revenue_never_produces_an_ev_sales_value() -> None:
    # Summit-like pre-revenue company: EV/Sales on zero revenue would leave only
    # cash on the balance sheet and publish a meaningless near-zero fair value.
    company = _company(
        ticker="SMMT",
        archetype="commercial_pharma",
        revenue=0.0,
        net_income=-500.0,
        fcf=-100.0,
    )
    methods, diagnostics = _company_methods(company, [_peer()], None, CONFIG)

    assert "ev_sales" not in methods
    assert diagnostics["method_details"]["ev_sales"]["accepted"] is False
    assert "non-positive" in diagnostics["method_details"]["ev_sales"]["reason"]


def test_implied_value_far_below_price_is_rejected() -> None:
    # A 4.5x peer median on a company trading at roughly 60x sales implies a
    # value below 1/10 of the price. Treat the comparison as not meaningful
    # instead of publishing a 90%+ "downside" with high confidence.
    company = _company(
        ticker="INSM",
        archetype="commercial_pharma",
        price=170.0,
        market_cap=37_000.0,
        shares=100.0,
        revenue=600.0,
        net_income=-600.0,
        fcf=-600.0,
    )
    peers = [_peer(ticker="PFE", enterprise_value=1_800.0, revenue=600.0)]
    methods, diagnostics = _company_methods(company, peers, None, CONFIG)

    assert methods == {}
    assert diagnostics["valuation_status"] == "insufficient_inputs"
    assert diagnostics["method_details"]["ev_sales"]["accepted"] is False
    assert "not comparable" in diagnostics["method_details"]["ev_sales"]["reason"]


def test_absurd_peer_median_is_rejected_instead_of_published() -> None:
    # A 50x P/E on $1,000 of net income implies $500/share against a $10 price.
    # The guard must reject it and record why.
    company = _company(price=10.0, market_cap=1_000.0, net_income=1_000.0, fcf=-100.0)
    peers = [_peer(market_cap=50_000.0, net_income=1_000.0)]
    methods, diagnostics = _company_methods(company, peers, None, CONFIG)

    assert methods == {}
    assert diagnostics["valuation_status"] == "insufficient_inputs"
    assert diagnostics["method_details"]["pe"]["accepted"] is False
    assert "rejected" in diagnostics["method_details"]["pe"]["reason"]


def test_risk_flags_fire_on_deteriorating_trend_not_just_a_cheap_price() -> None:
    diagnostics = {
        "fair_mid": 150.0,
        "inputs": {"price": 100.0},
        "trend": {
            "growth_vs_peers": -0.15,
            "margin_trend": -0.05,
            "fcf_trend": -50.0,
            "peg": 4.0,
            "revenue_cagr_3y": 0.05,
        },
        "reverse_dcf": {"implied_growth": 0.20},
    }
    company = {"price": 100.0, "equity": 100.0, "total_debt": 300.0}
    flags = {flag["key"]: flag["active"] for flag in _risk_flags(diagnostics, company, CONFIG)}

    # A 50% gap with deteriorating trend is a value trap, not an opportunity.
    for key in (
        "share_loss_proxy",
        "margin_erosion",
        "fcf_deterioration",
        "high_peg",
        "implied_growth_high",
        "high_leverage",
        "value_trap",
    ):
        assert flags[key] is True, key


def test_risk_flags_stay_quiet_for_a_healthy_compounder() -> None:
    diagnostics = {
        "fair_mid": 105.0,
        "inputs": {"price": 100.0},
        "trend": {
            "growth_vs_peers": 0.08,
            "margin_trend": 0.02,
            "fcf_trend": 40.0,
            "peg": 1.2,
            "revenue_cagr_3y": 0.12,
        },
        "reverse_dcf": {"implied_growth": 0.10},
    }
    company = {"price": 100.0, "equity": 500.0, "total_debt": 100.0}
    flags = _risk_flags(diagnostics, company, CONFIG)
    assert not any(flag["active"] for flag in flags)


def test_composite_is_bounded_and_penalised_by_active_flags() -> None:
    base = {
        "fair_mid": 150.0,
        "inputs": {"price": 100.0},
        "quality_score": 70.0,
        "trend": {"growth_vs_peers": 0.10, "fcf_trend": 10.0, "margin_trend": 0.01},
        "risk_flags": [],
    }
    graph = {"best_chokepoint": 40.0, "qualified": True}
    clean = _composite(base, graph=graph, config=CONFIG)
    assert 0.0 <= clean["score"] <= 100.0
    assert clean["qualified"] is True
    assert set(clean["components"]) == {
        "valuation",
        "graph",
        "quality",
        "trend",
        "risk_penalty",
    }

    flagged = dict(base)
    flagged["risk_flags"] = [{"key": "fcf_deterioration", "active": True}]
    penalised = _composite(flagged, graph=graph, config=CONFIG)
    assert penalised["score"] == round(max(clean["score"] - 10.0, 0.0), 1)


def _annual(metric, pairs):
    from datetime import date

    return [
        {"metric": metric, "period_end": date(y, 12, 31), "value": v, "filed_at": date(y, 12, 31)}
        for y, v in pairs
    ]


def test_pe_normalized_uses_median_3y_not_spot() -> None:
    from ii.valuation import _normalized_net_income

    history = {"net_income": _annual("net_income", [(2022, 100.0), (2023, 300.0), (2024, 200.0)])}
    norm = _normalized_net_income(history)
    assert norm["median_3y"] == 200.0
    # One annual only: spot, cannot normalize -> absent, not guessed.
    assert _normalized_net_income(
        {"net_income": _annual("net_income", [(2024, 200.0)])}
    )["median_3y"] is None


def test_pe_normalized_method_and_cycle_flags() -> None:
    cfg = {
        "valuation": {
            "peer_min": 5,
            "methods": ["pe"],
            "archetype_methods": {"upstream": ["pe_normalized", "pe"]},
            "primary_methods": {"upstream": ["pe_normalized", "pe"]},
            "max_pe": 100,
            "min_fcf_yield": 0.01,
            "max_multiple_of_price": 10.0,
        }
    }
    # Spot NI 1000 vs median 3y NI 200 = 5x spot -> peak-cycle flag fires,
    # and pe_normalized values on 200, not the spot 1000.
    company = _company(
        archetype="upstream", net_income=1000.0, price=100.0, market_cap=10_000.0
    )
    history = {
        "net_income": _annual(
            "net_income", [(2022, 100.0), (2023, 300.0), (2024, 200.0)]
        ),
        "revenue": _annual("revenue", [(2022, 1000.0), (2024, 1100.0)]),
    }
    methods, diagnostics = _company_methods(company, [_peer()], None, cfg, history=history)
    assert methods["pe_normalized"] == pytest.approx(50.0)  # peer P/E 25 x 200 / 100 shares
    assert methods["pe"] == pytest.approx(250.0)
    recipe = diagnostics["sector_recipe"]
    assert recipe["spot_vs_midcycle_ratio"] == pytest.approx(5.0)
    assert any(f["key"] == "peak_cycle_earnings" and f["active"] for f in recipe["flags"])
    assert "reserve_nav_not_in_value" in recipe["not_in_value"]


def test_sector_recipe_sbc_capex_and_missing_gaps() -> None:
    from ii.valuation import sector_recipe_diagnostics

    company = {
        "archetype": "telecom_carrier",
        "net_income": 100.0,
        "share_based_compensation": 40.0,
        "capex": 300.0,
        "revenue": 1000.0,
        "market_cap": 10_000.0,
        "equity": 500.0,
        "dividends_paid": 50.0,
        "price_date": None,
    }
    history = {
        "net_income": _annual("net_income", [(2022, 100.0), (2023, 100.0), (2024, 100.0)]),
    }
    out = sector_recipe_diagnostics(company, history)
    keys = {f["key"]: f["active"] for f in out["flags"]}
    assert keys["sbc_drag"] is True
    assert keys["heavy_capex_intensity"] is True
    assert "backlog_not_in_value" in out["not_in_value"]
    assert out["dividend_yield_company"] == pytest.approx(0.005)


def test_dividend_yield_and_book_value_methods() -> None:
    cfg = {
        "valuation": {
            "peer_min": 5,
            "methods": ["pe"],
            "archetype_methods": {"diversified_utility": ["dividend_yield"], "homebuilder": ["book_value"]},
            "max_pe": 100,
            "min_fcf_yield": 0.01,
            "max_multiple_of_price": 10.0,
        }
    }
    peer = _peer(dividends_paid=250.0, market_cap=5_000.0)  # 5% yield
    company = _company(
        archetype="diversified_utility", dividends_paid=500.0, shares=100.0, price=100.0
    )
    methods, _diag = _company_methods(company, [peer], None, cfg)
    assert methods["dividend_yield"] == pytest.approx(100.0)

    home = _company(archetype="homebuilder", equity=20_000.0, shares=100.0)
    methods, _diag = _company_methods(home, [peer], None, cfg)
    assert methods["book_value"] == pytest.approx(200.0)


# ---------------------------------------------------------------- audit fixes (Phase 6 review)


def test_dcf_compounding_is_cumulative_not_level_raised() -> None:
    from ii.valuation import _projected_value

    # Constant 10% growth (no fade): cumulative compounding gives base*1.1^t.
    result = _projected_value(
        base=100.0, growth0=0.10, years=3, terminal_growth=0.10, wacc=0.15,
        shares=1.0, debt=0.0, cash=0.0,
    )
    expected_pv = sum(100.0 * 1.1**t / 1.15**t for t in range(1, 4))
    assert result["pv_explicit"] == pytest.approx(expected_pv, rel=1e-9)


def test_dcf_fade_growth_compounds_year_over_year() -> None:
    from ii.valuation import _projected_value

    # growth0 20% fading to 0 over 3 years: flows 120, 120*1.1=132, 132*1.0=132.
    result = _projected_value(
        base=100.0, growth0=0.20, years=3, terminal_growth=0.0, wacc=0.10,
        shares=1.0, debt=0.0, cash=0.0,
    )
    expected_pv = 120 / 1.1 + 132 / 1.1**2 + 132 / 1.1**3
    assert result["pv_explicit"] == pytest.approx(expected_pv, rel=1e-9)


def test_residual_income_book_grows_by_retained_earnings() -> None:
    from ii.valuation import residual_income_value

    company = {
        "equity": 1000.0, "net_income": 200.0, "shares": 100.0,
        "market_cap": 1000.0, "total_debt": 0.0, "archetype": "commercial_pharma",
    }
    config = {"valuation": {"discount": {"years": 10, "risk_free": 0.04, "equity_risk_premium": 0.05, "tax_rate": 0.21, "beta": {"default": 1.0}}}}
    value, _detail = residual_income_value(company, config)
    assert value is not None and value > 0
    # ROE 20% > cost of equity 9%: value must exceed book per share (10.0),
    # and retained earnings compounding must make it materially larger than
    # the old residual-only book growth would.
    assert value > 15.0


def test_trend_metrics_align_by_period_not_index() -> None:
    from datetime import date

    from ii.valuation import trend_metrics

    def rows(metric, pairs):
        return [{"metric": metric, "period_end": d, "value": v, "filed_at": d} for d, v in pairs]

    d = [date(2022, 12, 31), date(2023, 12, 31), date(2024, 12, 31), date(2025, 12, 31)]
    history = {
        # capex missing 2024: index-zip would pair 2025 ocf with 2024...2023 capex.
        "revenue": rows("revenue", list(zip(d, [100, 110, 120, 130], strict=True))),
        "operating_income": rows("operating_income", list(zip(d, [10, 11, 12, 26], strict=True))),
        "operating_cash_flow": rows("operating_cash_flow", list(zip(d, [20, 20, 20, 30], strict=True))),
        "capex": rows("capex", [(d[0], 5), (d[1], 5), (d[3], 5)]),
        "equity": rows("equity", list(zip(d, [100, 100, 100, 100], strict=True))),
        "net_income": rows("net_income", list(zip(d, [10, 10, 10, 10], strict=True))),
    }
    trend = trend_metrics({"revenue_growth_yoy": 0.1, "market_cap": 1000.0}, history)
    # Latest FCF uses 2025 ocf - 2025 capex = 25; 3y-ago uses 2022: 20-5=15.
    assert trend["fcf_latest"] == 25.0
    assert trend["fcf_3y_ago"] == 15.0
    # Margin latest 26/130=20%, 3y ago 10/100=10%.
    assert trend["margin_trend"] == pytest.approx(0.10)
