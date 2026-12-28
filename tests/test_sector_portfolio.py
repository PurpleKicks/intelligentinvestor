"""Sector sub-portfolio tests (Phase 4J): fully invested, pre-regime by construction."""

from __future__ import annotations

import pytest

from ii import db
from ii.sector_portfolio import build_subportfolio, load_registry, select_holdings, weights_for

CFG = load_registry()


def _ranked(ticker: str, catch: float, qualified: bool = True, archetype: str = "commercial_pharma"):
    return {
        "ticker": ticker, "name": ticker, "archetype": archetype,
        "catch_score": catch, "graph_qualified": qualified, "value_ref": 100.0,
    }


def test_selection_takes_top_qualified_only() -> None:
    rows = [_ranked(f"T{i}", 100.0 - i, qualified=(i % 2 == 0)) for i in range(30)]
    selected = select_holdings(rows, CFG)
    assert len(selected) == int(CFG["max_names"])
    assert all(r["graph_qualified"] for r in selected)
    assert [r["ticker"] for r in selected] == [f"T{i}" for i in range(0, 24, 2)][:12]


def test_weights_fully_invested_and_capped() -> None:
    # Four archetypes x three names: caps permit full investment.
    holdings = [
        _ranked(f"T{i}", 100.0 - 5 * i, archetype=("x", "y", "z", "w")[i % 4])
        for i in range(12)
    ]
    weights = weights_for(holdings, CFG)
    assert sum(weights.values()) == pytest.approx(1.0, abs=0.02)
    assert all(w <= CFG["max_single_name"] + 1e-9 for w in weights.values())
    for arch in ("x", "y", "z", "w"):
        group = sum(w for t, w in weights.items() if t in {f"T{i}" for i in range(12) if ("x", "y", "z", "w")[i % 4] == arch})
        assert group <= CFG["max_archetype"] + 1e-9


def test_subportfolio_module_has_no_regime_inputs() -> None:
    import inspect

    from ii import sector_portfolio

    assert "regime" not in inspect.signature(sector_portfolio.build_subportfolio).parameters
    assert "cash" not in inspect.signature(sector_portfolio.build_subportfolio).parameters


@pytest.mark.db
def test_live_healthcare_sleeve_fully_invested() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        payload = build_subportfolio(conn, CFG, sector_key="health_care")
    finally:
        conn.close()
    assert payload["holdings"], "expected a non-empty healthcare sleeve"
    assert payload["fully_invested"] > 0.9  # cap leftover only, no regime cash
    assert all(h["ticker"] for h in payload["holdings"])
    assert sum(float(h["weight"]) for h in payload["holdings"]) == pytest.approx(payload["fully_invested"], abs=1e-6)


@pytest.mark.db
def test_live_sleeve_performance_series() -> None:
    from ii.sector_portfolio import latest_subportfolio, performance

    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        snap = latest_subportfolio(conn, "health_care")
        if not snap:
            pytest.skip("no sector sub-portfolio snapshot in this database")
        perf = performance(conn, snap)
    finally:
        conn.close()
    assert perf["series"], "expected at least the inception point"
    assert perf["series"][0]["sleeve_indexed"] == pytest.approx(100.0, abs=0.5)
    assert perf["indexed_value_100"] == pytest.approx(perf["series"][-1]["sleeve_indexed"], abs=0.01)
    assert perf["days_held"] >= 0


@pytest.mark.db
def test_performance_inception_anchors_to_earliest_snapshot() -> None:
    """A decision-refresh snapshot (newer as_of) must not reset the track record to 100."""
    from psycopg.types.json import Jsonb

    from ii.sector_portfolio import performance

    sector = "__test_inception_anchor__"
    payload = {
        "holdings": [{"ticker": "SPY", "weight": 1.0, "price_at_inception": 1.0}],
        "fully_invested": 1.0,
        "cash_weight": 0.0,
    }
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        conn.execute("delete from sector_portfolio_snapshot where sector_key = %s", (sector,))
        for as_of in ("2026-12-11", "2026-12-27"):
            conn.execute(
                """
                insert into sector_portfolio_snapshot (as_of, registry_version, sector_key, payload)
                values (%s, 'test', %s, %s)
                """,
                (as_of, sector, Jsonb(payload)),
            )
        conn.commit()
        snap = db.fetch_one(
            conn,
            """
            select snapshot_id, as_of, registry_version, sector_key, payload, created_at
              from sector_portfolio_snapshot
             where sector_key = %s
             order by as_of desc, created_at desc limit 1
            """,
            (sector,),
        )
        perf = performance(conn, dict(snap))
        assert str(snap["as_of"])[:10] == "2026-12-27"
        assert perf["inception_date"] == "2026-12-11"
        assert perf["series"][0]["date"] == "2026-12-11"
    finally:
        conn.execute("delete from sector_portfolio_snapshot where sector_key = %s", (sector,))
        conn.commit()
        conn.close()


# ---------------------------------------------------------------- master assembly (Phase 4K)


def test_master_sector_weights_normalise_and_cap() -> None:
    from ii.master_portfolio import load_registry, sector_weights

    cfg = load_registry()
    weights = sector_weights({"a": 1.0, "b": 1.0, "c": 1.0, "d": 1.0}, 1.0, cfg)
    assert sum(weights.values()) == pytest.approx(1.0, abs=0.01)
    assert all(w <= cfg["sector_cap"] + 1e-9 for w in weights.values())

    # Zero invested target -> no weights (cash switch fully engaged).
    assert sector_weights({"a": 1.0}, 0.0, cfg) == {}
    # Zero-fit sectors get nothing; single sector is capped (rest stays cash).
    assert sector_weights({"a": 0.0, "b": 1.0}, 0.5, cfg) == {"b": 0.3}
