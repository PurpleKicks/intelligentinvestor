"""Valuation gating tests: archetype-specific methods and rejection rules."""

from __future__ import annotations

from ii.valuation import _company_methods, _composite, _risk_flags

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
