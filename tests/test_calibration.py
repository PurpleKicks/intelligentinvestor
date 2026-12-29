"""Calibration harness tests (docs/23 P1 #5)."""

from __future__ import annotations

from ii.calibration import approval_calibration, outcome_for_status, quintile_buckets
from ii.rnpv import load_config


def test_outcome_mapping() -> None:
    assert outcome_for_status("APPROVED_FOR_MARKETING") == 1
    assert outcome_for_status("TERMINATED") == 0
    assert outcome_for_status("WITHDRAWN") == 0
    assert outcome_for_status("RECRUITING") is None
    assert outcome_for_status(None) is None


def test_approval_calibration_scores_against_naive() -> None:
    cfg = load_config()
    rows = [
        {"overall_status": "APPROVED_FOR_MARKETING", "phases": ["PHASE3"]},
        {"overall_status": "TERMINATED", "phases": ["PHASE3"]},
        {"overall_status": "WITHDRAWN", "phases": ["PHASE2"]},
        {"overall_status": "RECRUITING", "phases": ["PHASE3"]},  # unresolved, excluded
    ]
    out = approval_calibration(rows, cfg)
    assert out["n"] == 3
    assert 0.0 <= out["brier"] <= 1.0
    assert "naive_brier" in out
    assert out["realised_rate"] == round(1 / 3, 4)


def test_approval_calibration_empty() -> None:
    cfg = load_config()
    assert approval_calibration([], cfg)["n"] == 0


def test_quintile_buckets_order_by_gap() -> None:
    pairs = [(i / 10, (i - 5) / 10) for i in range(1, 11)]
    buckets = quintile_buckets(pairs)
    assert len(buckets) == 5
    assert all(b["n"] == 2 for b in buckets)
    # Cheapest-gap bucket (lowest fair/price) has the lowest forward return here.
    assert buckets[0]["fwd_mean"] < buckets[-1]["fwd_mean"]
    assert quintile_buckets([]) == []
