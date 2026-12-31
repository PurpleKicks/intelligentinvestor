"""Deterministic filing-text signal parsers (D3/D4) + deck regimes (D2)."""

from datetime import date

from ii.deck import annual_averages, transition_weights
from ii.extract.filing_signals import (
    parse_allowed_roe,
    parse_backlog,
    parse_pv10_html,
)


def test_parse_backlog_prefers_firm_total_over_partial_fill() -> None:
    text = (
        "Order Backlog The dollar amount of backlog believed to be firm was "
        "approximately $51.2 billion at December 31, 2025 and $30.0 billion at "
        "December 31, 2024. Of the total backlog at December 31, 2025, "
        "approximately $19.3 billion was not expected to be filled in 2026."
    )
    out = parse_backlog(text)
    assert out["backlog_usd"] == 51.2e9
    assert out["book_to_bill"] is None


def test_parse_backlog_book_to_bill() -> None:
    out = parse_backlog("Orders grew. Our book-to-bill was 1.20 for the quarter. Backlog totaled $19.8 billion.")
    assert out["book_to_bill"] == 1.20
    assert out["backlog_usd"] == 19.8e9


def test_parse_allowed_roe_filters_range() -> None:
    text = (
        "The commission approved an allowed return on equity of 9.8% for the "
        "utility. A separate docket mentioned 250% growth in rate base."
    )
    out = parse_allowed_roe(text)
    assert out["allowed_roe_pct"] == 9.8


def test_parse_pv10_html_picks_latest_year_total_row() -> None:
    html = """
    <p>December 31, 2024 (in millions)</p>
    <table><tr><td>Total consolidated standardized measure</td><td>100,000</td><td>120,000</td></tr></table>
    <p>December 31, 2025 (in millions)</p>
    <table>
      <tr><td>Future net cash flows</td><td>50,000</td><td>50,000</td></tr>
      <tr><td>Total consolidated standardized measure of discounted future net cash flows</td><td>60,000</td><td>149,129</td></tr>
      <tr><td>Total change in the standardized measure</td><td>1,000</td><td>2,000</td></tr>
    </table>
    """
    out = parse_pv10_html(html)
    assert out["pv10_standardized_measure_usd"] == 149_129_000_000.0
    assert "2025" in out["pv10_evidence"]


def test_deck_transitions_stationary_sums_to_one() -> None:
    obs = [(date(2000 + i, 6, 1), float(v)) for i, v in enumerate(
        [20, 25, 30, 45, 60, 90, 110, 95, 70, 55, 40, 80]
    )]
    annual = annual_averages(obs)
    out = transition_weights(annual)
    assert out["n_transitions"] == 11
    assert abs(sum(out["stationary"].values()) - 1.0) < 1e-3
    for row in out["transition"].values():
        assert abs(sum(row.values()) - 1.0) < 1e-3 or sum(row.values()) == 0.0
