from datetime import date

from ii import refresh


def test_prices_due_rules() -> None:
    # No prices yet -> always due.
    assert refresh.prices_due(None, date(2026, 12, 27))
    # Weekend: Friday's close is still current, never due.
    assert not refresh.prices_due(date(2026, 12, 24), date(2026, 12, 27))  # Sun
    assert not refresh.prices_due(date(2026, 12, 23), date(2026, 12, 26))  # Sat
    # Weekday: stale by 2+ calendar days -> due; yesterday's close -> not due.
    assert refresh.prices_due(date(2026, 12, 25), date(2026, 12, 28))  # Mon vs Fri
    assert refresh.prices_due(date(2026, 12, 23), date(2026, 12, 28))
    assert not refresh.prices_due(date(2026, 12, 24), date(2026, 12, 25))  # Fri vs Thu
    # A successful refresh earlier today suppresses holiday-driven retries.
    assert not refresh.prices_due(date(2026, 12, 24), date(2026, 12, 28), attempted_today=True)


def test_pipeline_due_rules() -> None:
    assert refresh.pipeline_due(None, None)
    assert refresh.pipeline_due(date(2026, 12, 24), None)
    # Decisions older than newest prices -> due.
    assert refresh.pipeline_due(date(2026, 12, 24), date(2026, 12, 11))
    # Decisions at or after newest prices -> current.
    assert not refresh.pipeline_due(date(2026, 12, 24), date(2026, 12, 24))
    assert not refresh.pipeline_due(date(2026, 12, 24), date(2026, 12, 27))


def test_signals_and_sec_due_rules() -> None:
    # Signals: weekly cadence, missing overlay always due.
    assert refresh.signals_due(None, date(2026, 12, 28))
    assert not refresh.signals_due(date(2026, 12, 25), date(2026, 12, 28))
    assert refresh.signals_due(date(2026, 12, 20), date(2026, 12, 28))
    assert not refresh.signals_due(
        date(2026, 12, 1), date(2026, 12, 28), attempted_today=True
    )
    # SEC filings: quarterly filers, >45d stale is due.
    assert refresh.sec_filings_due(None, date(2026, 12, 28))
    assert not refresh.sec_filings_due(date(2026, 12, 1), date(2026, 12, 28))
    assert refresh.sec_filings_due(date(2026, 10, 1), date(2026, 12, 28))
    assert not refresh.sec_filings_due(
        date(2026, 10, 1), date(2026, 12, 28), attempted_today=True
    )
    # Graph scores: weekly cadence, missing computation always due.
    assert refresh.graph_due(None, date(2026, 12, 28))
    assert not refresh.graph_due(date(2026, 12, 25), date(2026, 12, 28))
    assert refresh.graph_due(date(2026, 12, 11), date(2026, 12, 28))
    assert not refresh.graph_due(
        date(2026, 12, 11), date(2026, 12, 28), attempted_today=True
    )
    # Filing signals: monthly cadence, missing registry always due.
    assert refresh.filing_signals_due(None, date(2026, 12, 28))
    assert not refresh.filing_signals_due(date(2026, 12, 25), date(2026, 12, 28))
    assert refresh.filing_signals_due(date(2026, 11, 1), date(2026, 12, 28))
    assert not refresh.filing_signals_due(
        date(2026, 11, 1), date(2026, 12, 28), attempted_today=True
    )
    # Macro observations: >4 days stale is due.
    assert refresh.macro_due(None, date(2026, 12, 28))
    assert not refresh.macro_due(date(2026, 12, 26), date(2026, 12, 28))
    assert refresh.macro_due(date(2026, 12, 20), date(2026, 12, 28))


def test_pipeline_slot_is_exclusive_and_resets() -> None:
    saved = refresh._state_snapshot()
    refresh._STATE.update(running=False, step=None, error=None)
    try:
        assert refresh._begin() is True
        assert refresh._STATE["running"] is True
        assert refresh._begin() is False  # second caller loses the slot
        refresh._finish({"forced": True}, error="boom")
        snap = refresh._state_snapshot()
        assert snap["running"] is False
        assert snap["error"] == "boom"
        assert snap["last_result"] == {"forced": True}
        assert refresh._begin() is True  # slot released
        refresh._finish({})
    finally:
        refresh._STATE.update(saved)
