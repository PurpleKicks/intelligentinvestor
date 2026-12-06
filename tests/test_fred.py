from datetime import date
from decimal import Decimal

from ii.ingest.fred import parse_api_json, parse_csv


def test_parse_csv() -> None:
    text = (
        "observation_date,DGS10\n"
        "2026-12-01,4.12\n"
        "2026-12-02,.\n"
        "2026-12-03,4.09\n"
    )
    assert parse_csv(text) == [
        (date(2026, 12, 1), Decimal("4.12")),
        (date(2026, 12, 2), None),
        (date(2026, 12, 3), Decimal("4.09")),
    ]


def test_parse_api_json() -> None:
    payload = {
        "observations": [
            {"date": "2026-12-01", "value": "4.12"},
            {"date": "2026-12-02", "value": "."},
        ]
    }
    assert parse_api_json(payload) == [
        (date(2026, 12, 1), Decimal("4.12")),
        (date(2026, 12, 2), None),
    ]
