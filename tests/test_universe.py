from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ii.identifiers import normalize_ticker
from ii.universe import (
    SeedFormatError,
    classify,
    load_universe_config,
    market_cap_bucket,
    parse_price,
    parse_ratio,
    parse_scaled_number,
    parse_snapshot_at,
    read_seed_csv,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.33 T USD", Decimal("1330000000000")),
        ("7.83\u00a0B USD", Decimal("7830000000")),
        ("206.69 USD", Decimal("206.69")),
        ("1,234.5 M USD", Decimal("1234500000")),
        ("—", None),
        ("", None),
    ],
)
def test_parse_scaled_number(raw: str, expected: Decimal | None) -> None:
    assert parse_scaled_number(raw) == expected


def test_parse_price_and_ratio() -> None:
    assert parse_price("331.90 USD") == Decimal("331.90")
    assert parse_price("n/a") is None
    assert parse_ratio("26.13") == Decimal("26.13")
    assert parse_ratio("\u22121.90%") == Decimal("-1.90")
    assert parse_ratio("—") is None


def test_snapshot_epoch() -> None:
    assert parse_snapshot_at("1793790196-1") == datetime(2026, 11, 4, 11, 3, 16, tzinfo=UTC)
    with pytest.raises(SeedFormatError):
        parse_snapshot_at("not-an-epoch-1")


def test_ticker_normalisation() -> None:
    assert normalize_ticker("BRK.A") == "BRK-A"
    assert normalize_ticker(" brk/b ") == "BRK-B"


def test_classification_rules() -> None:
    config = load_universe_config()
    assert classify("LLY", "Health technology", config).archetype == "commercial_pharma"
    assert classify("LH", "Health services", config).in_vertical is True
    assert classify("UNH", "Health services", config).vertical_role == "excluded"
    assert classify("MCK", "Distribution services", config).vertical_role == "distributor"
    assert classify("CRL", "Commercial services", config).vertical_role == "cro"
    assert classify("MDLN", "Health technology", config).vertical_role == "distributor"
    assert classify("MSFT", "Technology services", config).vertical_role == "non_healthcare"
    unknown = classify("ZZZZ", "Health technology", config)
    assert unknown.in_vertical is True
    assert unknown.archetype == "pending"


def test_buckets() -> None:
    config = load_universe_config()
    assert market_cap_bucket(Decimal("500000000000"), config) == "mega"
    assert market_cap_bucket(Decimal("20000000000"), config) == "large"
    assert market_cap_bucket(Decimal("5000000000"), config) == "mid"
    assert market_cap_bucket(Decimal("500000000"), config) == "small"
    assert market_cap_bucket(Decimal("100000000"), config) == "micro"
    assert market_cap_bucket(None, config) is None


def test_read_seed_csv(tmp_path) -> None:
    path = tmp_path / "seed.csv"
    path.write_text(
        "\ufeffweb_scraper_order,web_scraper_start_url,symbol,sector,symbol2,price,chg,vol,"
        "rel_vol,mkt_cap,p_e,eps_dilttm,div_yieldttm,eps_dil_growthttm_yoy\n"
        '1793790196-1,x,Eli Lilly,Health technology,LLY,900.00 USD,+1.00%,1 M,1.0,'
        '1.33\u00a0T USD,50.0,10.0,0.5%,+10.0%\n',
        encoding="utf-8",
    )
    snapshot_at, rows = read_seed_csv(path)
    assert snapshot_at.date().isoformat() == "2026-11-04"
    assert len(rows) == 1
    assert rows[0].ticker == "LLY"
    assert rows[0].market_cap_usd == Decimal("1330000000000")
    assert rows[0].sector == "Health technology"
