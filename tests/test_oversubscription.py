"""Oversubscription scorecard tests: registry validity, rule scoring, gate honesty.

The pure tests pin the scoring contract (missing evidence -> null, categorical
directions, calibrated bands). The DB tests prove the real registry produces a
discriminating ranking on live data: no more everyone-scores-100, and a
graph-qualified supplier (APD) outscores an unmapped commodity name (ALB).
"""

from __future__ import annotations

import pytest

from ii import db
from ii.oversubscription import (
    _band,
    _direction_score,
    _is_active,
    build_scores,
    company_detail,
    load_config,
)

# ---------------------------------------------------------------- registry


def test_registry_weights_sum_to_one() -> None:
    config = load_config()
    assert sum(float(d["weight"]) for d in config["drivers"]) == pytest.approx(1.0)
    per_driver: dict[str, float] = {}
    for rule in config["rules"]:
        per_driver[rule["driver"]] = per_driver.get(rule["driver"], 0.0) + float(rule["weight"])
    driver_ids = {d["id"] for d in config["drivers"]}
    assert set(per_driver) == driver_ids
    for total in per_driver.values():
        assert total == pytest.approx(1.0)


def test_every_rule_references_a_known_driver_and_calibration() -> None:
    config = load_config()
    driver_ids = {d["id"] for d in config["drivers"]}
    for rule in config["rules"]:
        assert rule["driver"] in driver_ids
        if rule["direction"] in {"higher", "lower"}:
            assert float(rule["hi"]) > float(rule["lo"])


def test_fcf_yield_rule_uses_the_yield_not_dollars() -> None:
    config = load_config()
    rule = next(r for r in config["rules"] if r["id"] == "fcf_yield")
    assert rule["source"] == "company_valuation.fcf_yield"


# ---------------------------------------------------------------- rule scoring


def test_higher_uses_lo_hi_band_and_clamps() -> None:
    assert _direction_score(0.0, "higher", 70.0, lo=0.0, hi=70.0) == 0.0
    assert _direction_score(35.0, "higher", 70.0, lo=0.0, hi=70.0) == 0.5
    assert _direction_score(70.0, "higher", 70.0, lo=0.0, hi=70.0) == 1.0
    assert _direction_score(700.0, "higher", 70.0, lo=0.0, hi=70.0) == 1.0
    assert _direction_score(-5.0, "higher", 70.0, lo=0.0, hi=70.0) == 0.0


def test_lower_inverts_the_band() -> None:
    assert _direction_score(0.3, "lower", 0.6, lo=0.3, hi=0.9) == 1.0
    assert _direction_score(0.6, "lower", 0.6, lo=0.3, hi=0.9) == 0.5
    assert _direction_score(0.9, "lower", 0.6, lo=0.3, hi=0.9) == 0.0


def test_missing_evidence_is_null_never_zero_or_one() -> None:
    assert _direction_score(None, "higher", 70.0, lo=0.0, hi=70.0) is None
    assert _direction_score(None, "categorical", "growing") is None
    assert _direction_score(None, "categorical_not", "crashing") is None


def test_categorical_directions() -> None:
    assert _direction_score("growing", "categorical", "growing") == 1.0
    assert _direction_score("flat", "categorical", "growing") == 0.0
    # The market_not_crashing rule: firing means NOT crashing.
    assert _direction_score("crashing", "categorical_not", "crashing") == 0.0
    assert _direction_score("flat", "categorical_not", "crashing") == 1.0


def test_threshold_zero_does_not_divide_by_zero() -> None:
    assert _direction_score(0.05, "higher", 0.0) is not None
    assert _direction_score(-0.05, "higher", 0.0) is not None


def test_is_active_tracks_the_stated_threshold() -> None:
    assert _is_active(80.0, "higher", 70.0, 1.0) is True
    assert _is_active(35.0, "higher", 70.0, 0.5) is False
    assert _is_active("crashing", "categorical_not", "crashing", 0.0) is False
    assert _is_active("flat", "categorical_not", "crashing", 1.0) is True
    assert _is_active(None, "higher", 70.0, None) is False


def test_bands() -> None:
    bands = {"oversubscribed": 70, "constrained": 50, "balanced": 30}
    assert _band(85, bands) == "oversubscribed"
    assert _band(55, bands) == "constrained"
    assert _band(35, bands) == "balanced"
    assert _band(10, bands) == "commodity"
    assert _band(None, bands) is None


# ---------------------------------------------------------------- live data


@pytest.mark.db
def test_scores_discriminate_and_qualified_supplier_beats_unmapped() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")

    try:
        scores = build_scores(conn, "materials")
        by_ticker = {s.ticker: s for s in scores}
        assert {"APD", "LIN", "ALB"} <= set(by_ticker)

        values = [s.score for s in scores if s.score is not None]
        assert values and max(values) < 100.0, "coverage-adjusted composite must not saturate"
        assert by_ticker["APD"].score > by_ticker["ALB"].score
        assert by_ticker["APD"].coverage > by_ticker["NEM"].coverage

        # A graph-connected supplier has evidenced demand/capacity drivers;
        # an unmapped name (NEM) keeps them null (never a silent zero).
        demand = by_ticker["APD"].drivers[0]
        assert demand.score is not None
        nem_demand = by_ticker["NEM"].drivers[0]
        assert nem_demand.score is None
        assert nem_demand.coverage == 0.0
    finally:
        conn.close()


@pytest.mark.db
def test_company_detail_fires_on_measured_chokepoint_evidence() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")

    try:
        detail = company_detail(conn, "APD")
        assert detail is not None
        rules = {r.rule_id: r for d in detail.drivers for r in d.rules}
        # Helium dependency is 1.0: deep-dependency rule fires at threshold.
        assert rules["dependency_depth"].active is True
        # Unmeasured node properties stay null, not zero-as-evidence.
        assert rules["capacity_tightness"].score is None
        assert rules["node_pricing_power"].score is None
    finally:
        conn.close()


@pytest.mark.db
def test_no_graph_evidence_means_no_band() -> None:
    """Convergence rule (Phase 4G): unmapped names cannot be labelled
    oversubscribed/balanced — their composite is a quality proxy only."""
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        scores = {s.ticker: s for s in build_scores(conn, "materials")}
    finally:
        conn.close()
    assert scores["APD"].graph_evidence is True
    assert scores["APD"].band is not None
    assert scores["NEM"].graph_evidence is False
    assert scores["NEM"].band is None
