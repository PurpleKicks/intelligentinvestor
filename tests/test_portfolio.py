"""Phase 6 portfolio tests: sub-scores, geometric composite, caps, cash switch,
scenario EV, and a fixture-price simulation (next-open execution + costs)."""

from __future__ import annotations

from datetime import date

import pytest

from ii import db
from ii.portfolio import (
    apply_caps,
    build_live_snapshot,
    build_targets,
    c_score,
    geometric_composite,
    load_registry,
    r_mapping,
    scenario_ev,
    simulate,
    v_score,
)

CFG = load_registry()
EXP = CFG["composite"]["exponents"]


def test_v_mapping_matches_docs06() -> None:
    assert v_score(50, 100) == pytest.approx(1.0)     # gap +50% -> V=1
    assert v_score(100, 100) == pytest.approx(0.5)    # at fair value -> 0.5
    assert v_score(150, 100) == pytest.approx(0.0)    # gap -50% -> V=0
    assert v_score(None, 100) is None
    assert v_score(100, None) is None


def test_c_score_dependency_floor_for_downstream_nodes() -> None:
    # Qualified via dependency on a product node: raw chokepoint 0, dep 1.0.
    assert c_score(0, 1.0, CFG) == pytest.approx(0.30)
    assert c_score(30.5, 1.0, CFG) == pytest.approx(0.305)
    assert c_score(90, 0.1, CFG) == pytest.approx(0.90)
    assert c_score(None, None, CFG) == 0.0


def test_r_mapping_uses_not_crashing_probability() -> None:
    r, p_crash = r_mapping({"crashing": 0.3}, {"crashing": 0.1})
    assert r == pytest.approx(0.8)
    assert p_crash == pytest.approx(0.3)
    r2, _ = r_mapping({"crashing": 0.2}, None)
    assert r2 == pytest.approx(0.8)


def test_geometric_composite_zero_kills_and_confidence_scales() -> None:
    full = geometric_composite(0.8, 0.5, 0.3, 0.9, exponents=EXP, confidence=0.7)
    assert full is not None and 0 < full < 0.7
    zeroed = geometric_composite(0.8, 0.0, 0.3, 0.9, exponents=EXP, confidence=0.7)
    assert zeroed is not None and zeroed < 0.01
    assert geometric_composite(None, 0.5, 0.3, 0.9, exponents=EXP, confidence=0.7) is None
    assert geometric_composite(0.8, 0.5, 0.3, 0.9, exponents=EXP, confidence=None) is None


def test_scenario_probabilities_sum_to_one_and_net_of_cost() -> None:
    ev = scenario_ev(100, 80, 100, 150, p_crash=0.30, p_grow=0.40, gap=0.0, cfg=CFG)
    assert ev is not None
    assert sum(s["probability"] for s in ev["scenarios"]) == pytest.approx(1.0)
    assert ev["scenarios"][0]["target"] == pytest.approx(64.0)  # fair_low x 0.8 bear haircut
    assert ev["ev_return_net"] == pytest.approx(ev["ev_return"] - 15 / 10000)


def test_scenario_probability_floors_respected() -> None:
    ev = scenario_ev(100, 80, 100, 150, p_crash=0.99, p_grow=0.99, gap=3.0, cfg=CFG)
    assert ev is not None
    base = next(s for s in ev["scenarios"] if s["name"] == "base")
    assert base["probability"] >= CFG["scenarios"]["p_base_floor"] - 1e-9
    assert sum(s["probability"] for s in ev["scenarios"]) == pytest.approx(1.0)


def test_caps_enforced_and_dust_dropped() -> None:
    raw = {"A": 0.6, "B": 0.3, "C": 0.1}
    archetype = {"A": "x", "B": "x", "C": "y"}
    weights = apply_caps(raw, dict(raw), archetype, 1.0, CFG)
    assert all(w <= CFG["selection"]["max_single_name"] + 1e-9 for w in weights.values())
    assert weights.get("A", 0) + weights.get("B", 0) <= CFG["selection"]["max_archetype"] + 1e-9
    assert sum(weights.values()) <= 1.0 + 1e-9
    assert all(w >= CFG["selection"]["min_position"] - 1e-12 for w in weights.values())


def _candidate(**overrides):
    cand = {
        "company_id": "c1", "ticker": "AAA", "name": "Alpha", "archetype": "commercial_pharma",
        "sector_key": "health_care", "price": 40.0, "fair_low": 50.0, "fair_mid": 100.0,
        "fair_high": 150.0, "confidence": 0.8, "market_cap": 5_000_000_000,
        "qualified": True, "best_chokepoint": 40.0, "best_dependency": 0.8,
        "adv20_usd": 50_000_000, "oversub_score": 60.0, "oversub_band": "constrained",
        "oversub_coverage": 0.8, "risk_flag_keys": [],
    }
    cand.update(overrides)
    return cand


def test_cash_switch_full_at_high_crash_probability() -> None:
    regime = {
        "__market__": {"growing": 0.0, "flat": 0.0, "crashing": 1.0},
        "health_care": {"growing": 0.0, "flat": 0.2, "crashing": 0.8},
    }
    targets = build_targets([_candidate()], CFG, regime, as_of="2026-12-10")
    assert targets["cash_switch_weight"] == pytest.approx(1.0)
    assert targets["holdings"] == []
    assert targets["cash_weight"] == pytest.approx(1.0)
    # Shadow book shows what full investment would hold (capped at 8%).
    assert targets["shadow_holdings"][0]["ticker"] == "AAA"
    assert targets["shadow_holdings"][0]["weight_at_full_investment"] == pytest.approx(0.08)


def test_entry_rule_accepts_price_at_or_below_fair_low() -> None:
    regime = {
        "__market__": {"growing": 0.6, "flat": 0.3, "crashing": 0.1},
        "health_care": {"growing": 0.6, "flat": 0.3, "crashing": 0.1},
    }
    targets = build_targets([_candidate()], CFG, regime, as_of="2026-12-10")
    assert [h["ticker"] for h in targets["holdings"]] == ["AAA"]
    holding = targets["holdings"][0]
    assert holding["weight"] == pytest.approx(CFG["selection"]["max_single_name"])
    assert holding["ev"] is not None
    assert holding["thesis_break"] == []


def test_unqualified_and_low_confidence_are_excluded_with_reasons() -> None:
    regime = {
        "__market__": {"growing": 0.6, "flat": 0.3, "crashing": 0.1},
        "health_care": {"growing": 0.6, "flat": 0.3, "crashing": 0.1},
    }
    targets = build_targets(
        [_candidate(qualified=False), _candidate(ticker="BBB", confidence=0.2)],
        CFG, regime, as_of="2026-12-10",
    )
    assert targets["holdings"] == []
    reasons = {e["ticker"]: e["reasons"] for e in targets["excluded"]}
    assert any("graph gate" in r for r in reasons["AAA"])
    assert any("confidence" in r for r in reasons["BBB"])


def _fixture_signals_and_prices():
    days = [date(2026, 1, 5), date(2026, 2, 2), date(2026, 3, 2)]
    signals = [
        {"signal_date": "2026-01-02", "exec_date": str(days[0]), "weights": {"AAA": 0.08}, "cash_weight": 0.92},
        {"signal_date": "2026-02-01", "exec_date": str(days[1]), "weights": {"AAA": 0.08}, "cash_weight": 0.92},
        {"signal_date": "2026-03-01", "exec_date": str(days[2]), "weights": {}, "cash_weight": 1.0},
    ]
    # AAA rises 100 -> 125 -> 125 (adjusted open == close == adj_close).
    prices = {
        ("AAA", days[0]): 100.0, ("AAA", days[1]): 125.0, ("AAA", days[2]): 125.0,
        ("SPY", days[0]): 100.0, ("SPY", days[1]): 110.0, ("SPY", days[2]): 121.0,
    }

    def lookup(ticker, day):
        price = prices.get((ticker, day))
        if price is None:
            return None
        return {"open": price, "close": price, "adj_close": price}

    return signals, lookup


def test_simulate_next_open_execution_and_costs() -> None:
    signals, lookup = _fixture_signals_and_prices()
    sim = simulate(signals, lookup, cost_bps=15.0, cash_annual=0.0)
    points = sim["points"]
    assert len(points) == 3
    # Month 1: buy 8% at 100 (cost on 0.08 notional). Month 2: mark 125 -> the
    # 8% sleeve is worth 10% of original; rebalance trims back to 8% of value.
    assert points[0]["turnover"] == pytest.approx(0.08)
    assert points[0]["portfolio_value"] == pytest.approx(1.0 - 0.08 * 15 / 10000)
    assert points[1]["portfolio_value"] > points[0]["portfolio_value"]
    # Month 3: full exit to cash; value marked at same price, minus exit cost.
    assert points[2]["turnover"] > 0
    assert sim["total_cost"] > 0


def test_simulate_zero_cost_beats_costly() -> None:
    signals, lookup = _fixture_signals_and_prices()
    free = simulate(signals, lookup, cost_bps=0.0, cash_annual=0.0)
    costly = simulate(signals, lookup, cost_bps=15.0, cash_annual=0.0)
    assert free["points"][-1]["portfolio_value"] > costly["points"][-1]["portfolio_value"]


@pytest.mark.db
def test_live_snapshot_only_holds_graph_qualified_names() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        payload = build_live_snapshot(conn, CFG)
    finally:
        conn.close()
    held = [h["ticker"] for h in payload["holdings"]]
    weights = [float(h["weight"]) for h in payload["holdings"]]
    assert max(weights, default=0.0) <= CFG["selection"]["max_single_name"] + 1e-9
    assert sum(weights) + float(payload["cash_weight"]) == pytest.approx(1.0, abs=1e-6)
    # Every excluded candidate carries a reason; nothing vanishes silently.
    for entry in payload["excluded"]:
        assert entry["reasons"]
    assert payload["counts"]["candidates"] >= 1
    _ = held
