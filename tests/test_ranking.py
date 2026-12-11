"""Pre-regime catch ranking tests (Phase 4F): score math and regime independence."""

from __future__ import annotations

import math

import pytest

from ii import db
from ii.ranking import build_ranking, catch_score, load_registry

CFG = load_registry()


def test_value_ratio_doubling_adds_25_points() -> None:
    base = catch_score(value_ref=100.0, price=100.0, oversub_score=50.0, best_chokepoint=20.0, signal_score=60.0, cfg=CFG)
    doubled = catch_score(value_ref=200.0, price=100.0, oversub_score=50.0, best_chokepoint=20.0, signal_score=60.0, cfg=CFG)
    assert base is not None and doubled is not None
    # value weight 0.45 * 25 points per doubling.
    assert doubled - base == pytest.approx(0.45 * 25.0, abs=0.05)


def test_catch_score_clamps_and_requires_value() -> None:
    assert catch_score(value_ref=None, price=100.0, oversub_score=1.0, best_chokepoint=1.0, signal_score=1.0, cfg=CFG) is None
    top = catch_score(value_ref=10_000.0, price=100.0, oversub_score=100.0, best_chokepoint=100.0, signal_score=100.0, cfg=CFG)
    assert top is not None and top <= 100.0
    bottom = catch_score(value_ref=1.0, price=10_000.0, oversub_score=0.0, best_chokepoint=0.0, signal_score=0.0, cfg=CFG)
    assert bottom is not None and bottom >= 0.0


def test_ranking_has_no_regime_inputs() -> None:
    # Structural guarantee: catch_score/build_ranking accept no regime
    # parameters at all (user decision: regime only at final portfolio step).
    import inspect

    from ii import ranking

    assert "regime" not in inspect.signature(ranking.catch_score).parameters
    assert "regime" not in inspect.signature(ranking.build_ranking).parameters


@pytest.mark.db
def test_live_healthcare_ranking_is_populated() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        payload = build_ranking(conn, CFG, sector_key="health_care")
    finally:
        conn.close()
    assert payload["counts"]["ranked"] > 0
    scores = [r["catch_score"] for r in payload["ranked"]]
    assert scores == sorted(scores, reverse=True)
    assert all(r["rank"] == i for i, r in enumerate(payload["ranked"], start=1))
    # Every entry states whether the graph gate passed (honest tiering).
    assert all("graph_qualified" in r for r in payload["ranked"])


def test_log_ratio_sanity() -> None:
    # ratio 0.5 -> 25 points below center on the value component.
    score = catch_score(value_ref=50.0, price=100.0, oversub_score=0.0, best_chokepoint=0.0, signal_score=0.0, cfg=CFG)
    assert score == pytest.approx(0.45 * (50.0 + 25.0 * math.log2(0.5)), abs=0.05)
