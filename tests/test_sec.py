from datetime import date

from ii.ingest.sec import facts_needed, iter_facts, parse_submissions, parse_ticker_map


def test_parse_ticker_map() -> None:
    mapping = parse_ticker_map(
        {
            "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
            "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Berkshire Hathaway"},
        }
    )
    assert mapping["AAPL"]["cik"] == "0000320193"
    assert mapping["BRK-B"]["cik"] == "0001067983"


def test_parse_submissions() -> None:
    payload = {
        "cik": "320193",
        "name": "Apple Inc.",
        "tickers": ["AAPL"],
        "exchanges": ["Nasdaq"],
        "sic": "3571",
        "sicDescription": "Electronic Computers",
        "filings": {
            "recent": {
                "accessionNumber": ["0000320193-24-000123", "0000320193-24-000124"],
                "filingDate": ["2024-11-01", "2024-10-31"],
                "reportDate": ["2024-09-28", ""],
                "form": ["10-K", "10-K/A"],
                "primaryDocument": ["aapl-20240928.htm", "aapl-20240928x.htm"],
                "items": ["", ""],
            }
        },
    }
    company, filings = parse_submissions(payload)
    assert company.cik == "0000320193"
    assert company.tickers == ["AAPL"]
    assert company.exchanges == ["Nasdaq"]
    assert len(filings) == 2
    assert filings[0].filed_at == date(2024, 11, 1)
    assert filings[0].period_end == date(2024, 9, 28)
    assert filings[0].primary_doc_url == (
        "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm"
    )
    assert filings[1].is_amendment is True
    assert filings[1].period_end is None


def test_iter_facts_skips_missing_filed_date() -> None:
    payload = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2024-01-01",
                                "end": "2024-03-31",
                                "val": 1000,
                                "accn": "0000320193-24-000001",
                                "fy": 2024,
                                "fp": "Q1",
                                "form": "10-Q",
                                "filed": "2024-04-15",
                                "frame": "CY2024Q1",
                            },
                            {"end": "2024-06-30", "val": 2000, "form": "10-Q"},
                            {
                                "end": "2030-12-31",
                                "val": 500,
                                "accn": "0000320193-24-000001",
                                "form": "10-Q",
                                "filed": "2024-04-15",
                            },
                        ]
                    }
                }
            }
        }
    }
    rows = list(iter_facts(payload, "0000320193"))
    assert len(rows) == 2
    assert rows[0][2] == "Revenues"
    assert rows[0][4] == 1000
    assert rows[0][7] == date(2024, 4, 15)
    assert rows[0][12] == "0000320193-24-000001"
    assert rows[0][14] is False
    assert rows[1][14] is True


def test_facts_needed_gating() -> None:
    # Nothing stored -> fetch. Newer filing in submissions -> fetch.
    # Same/older max filing -> skip the large companyfacts download.
    assert facts_needed(None, date(2026, 1, 1)) is True
    assert facts_needed(date(2026, 1, 1), date(2026, 4, 1)) is True
    assert facts_needed(date(2026, 4, 1), date(2026, 4, 1)) is False
    assert facts_needed(date(2026, 4, 1), date(2026, 1, 1)) is False
    assert facts_needed(date(2026, 4, 1), date(2026, 4, 1), force=True) is True


def test_study_unchanged_skips_rewrite() -> None:
    from ii.ingest.trials import _study_unchanged

    existing = {
        "overall_status": "RECRUITING",
        "source_update_date": date(2026, 11, 1),
        "primary_completion_date": date(2028, 1, 1),
        "completion_date": None,
        "phases": ["PHASE2"],
        "enrollment": 100,
        "intervention_name": "DrugX",
    }
    same = dict(existing)
    assert _study_unchanged(existing, same) is True
    changed = dict(existing, overall_status="ACTIVE_NOT_RECRUITING")
    assert _study_unchanged(existing, changed) is False
    assert _study_unchanged(None, existing) is False
