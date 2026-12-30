"""Fundamentals unit tests: period typing and point-in-time aggregation."""

from __future__ import annotations

from datetime import date

import pytest

from ii.fundamentals import SENTINEL, _choose_shares, _growth, _ttm, classify_period


def test_choose_shares_drops_thousands_units_and_prefers_recent() -> None:
    # SPG-like: stale 2012 cover count in thousands vs current diluted count.
    shares, source, _when = _choose_shares([
        ("shares_outstanding_instant", date(2012, 12, 31), 8_000.0),
        ("shares_diluted_quarter", date(2026, 9, 30), 324_000_000.0),
        ("shares_diluted_annual", date(2025, 12, 31), 310_000_000.0),
    ])
    assert shares == 324_000_000.0
    assert source == "shares_diluted_quarter"
    shares, _source, _when = _choose_shares([
        ("shares_outstanding_instant", date(2026, 6, 30), 100.0),
        ("shares_diluted_quarter", date(2026, 9, 30), 105.0),
    ])
    assert shares == 105.0
    assert _choose_shares([]) == (None, None, None)


def test_classify_period_distinguishes_instant_quarter_ytd_annual() -> None:
    assert classify_period(None, date(2026, 9, 30)) == "instant"
    assert classify_period(SENTINEL, date(2026, 9, 30)) == "instant"
    assert classify_period(date(2026, 7, 1), date(2026, 9, 30)) == "quarter"
    assert classify_period(date(2026, 1, 1), date(2026, 9, 30)) == "ytd"
    assert classify_period(date(2026, 1, 1), date(2026, 12, 31)) == "annual"


def _row(end: date, value: float, period_type: str, filed: date | None = None) -> dict:
    return {
        "period_end": end,
        "value": value,
        "period_type": period_type,
        "filed_at": filed or end,
    }


def test_ttm_sums_four_quarters_and_prefers_latest_filings() -> None:
    rows = [
        _row(date(2025, 12, 31), 10, "quarter"),
        _row(date(2026, 3, 31), 11, "quarter"),
        _row(date(2026, 6, 30), 12, "quarter"),
        _row(date(2026, 9, 30), 13, "quarter"),
        # A restatement of the June quarter must replace, not double count.
        _row(date(2026, 6, 30), 12.5, "quarter", filed=date(2026, 11, 1)),
    ]
    value, latest = _ttm(rows)
    assert value == 10 + 11 + 12.5 + 13
    assert latest is not None and latest["period_end"] == date(2026, 9, 30)


def test_ttm_falls_back_to_annual_when_quarters_are_incomplete() -> None:
    rows = [_row(date(2025, 12, 31), 100, "annual"), _row(date(2026, 3, 31), 26, "quarter")]
    value, latest = _ttm(rows)
    assert value == 100
    assert latest is not None and latest["period_type"] == "annual"


def test_growth_uses_year_ago_quarter() -> None:
    rows = [
        _row(date(2025, 9, 30), 80, "quarter"),
        _row(date(2025, 12, 31), 85, "quarter"),
        _row(date(2026, 3, 31), 90, "quarter"),
        _row(date(2026, 6, 30), 95, "quarter"),
        _row(date(2026, 9, 30), 100, "quarter"),
    ]
    growth = _growth(rows)
    assert growth == 0.25


def test_ttm_keeps_annual_and_fourth_quarter_at_the_same_period_end() -> None:
    # A 10-K tags both the full year and Q4 with period_end 2025-12-31. Deduping
    # only by date drops the annual row; the annual value must survive.
    rows = [
        _row(date(2025, 12, 31), 100, "annual", filed=date(2026, 2, 20)),
        _row(date(2025, 12, 31), 27, "quarter", filed=date(2026, 2, 20)),
        _row(date(2026, 3, 31), 26, "quarter"),
    ]
    value, latest = _ttm(rows)
    assert value == 100
    assert latest is not None and latest["period_type"] == "annual"


def test_ttm_rolls_annual_forward_with_ytd_figures() -> None:
    # No four contiguous quarters, but annual + current YTD - prior-year YTD
    # gives a current trailing-twelve-month figure.
    rows = [
        _row(date(2024, 12, 31), 100, "annual"),
        _row(date(2025, 9, 30), 70, "ytd"),
        _row(date(2026, 9, 30), 80, "ytd"),
        _row(date(2026, 9, 30), 22, "quarter"),
    ]
    value, latest = _ttm(rows)
    assert value == 100 + 80 - 70
    assert latest is not None and latest["period_type"] == "ytd"


@pytest.mark.db
def test_prune_unreferenced_facts_keeps_referenced_rows() -> None:
    from ii import db
    from ii.fundamentals import prune_unreferenced_facts

    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        conn.execute("delete from fact where cik = '9999999999'")
        conn.execute(
            """
            insert into fact
              (cik, taxonomy, tag, unit, value, period_start, period_end, filed_at,
               form, accession_no, source_fact_hash)
            values ('9999999999', 'us-gaap', 'NonCuratedRetentionProbeTag', 'USD', 1.0,
                    date '2026-01-01', date '2026-03-31', date '2026-05-01',
                    '10-Q', 'probe-acc', 'probe-hash-retention')
            """
        )
        conn.commit()
        before = db.fetch_one(conn, "select count(*) as n from company_fundamental")["n"]
        deleted = prune_unreferenced_facts(conn)
        assert deleted >= 1
        orphan = db.fetch_one(conn, "select count(*) as n from fact where cik = '9999999999'")
        assert orphan["n"] == 0
        after = db.fetch_one(conn, "select count(*) as n from company_fundamental")["n"]
        assert after == before
        # Idempotent: a second prune on a clean table deletes nothing.
        assert prune_unreferenced_facts(conn) == 0
    finally:
        conn.close()
