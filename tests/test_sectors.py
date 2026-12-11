"""Sector taxonomy and graph-gate tests.

The taxonomy tests are pure config checks. The gate and supplier tests are
DB-backed: they prove the ranking contract (a company without a published
dependency edge never qualifies) and the percent units (a 93.27% share displays
as 93.27, not 9,327).
"""

from __future__ import annotations

import pytest

from ii import db
from ii.graph import landscape
from ii.sectors import load_config

# ---------------------------------------------------------------- taxonomy


def test_sector_config_is_the_canonical_eleven() -> None:
    config = load_config()
    sectors = config["sectors"]
    keys = [sector["key"] for sector in sectors]
    assert len(sectors) == 11
    assert len(set(keys)) == 11
    assert "health_care" in keys
    # Health care is one sector, never the implicit default.
    assert keys.index("health_care") > 0


def test_every_label_maps_to_a_real_sector() -> None:
    config = load_config()
    keys = {sector["key"] for sector in config["sectors"]}
    for vendor_label, key in config["label_map"].items():
        assert key in keys, f"{vendor_label} maps to unknown sector {key}"


def test_overrides_target_real_sectors_and_companies() -> None:
    config = load_config()
    keys = {sector["key"] for sector in config["sectors"]}
    for ticker, key in config["ticker_overrides"].items():
        assert ticker == ticker.upper()
        assert key in keys


def test_display_order_is_unique_and_sorted_by_declaration() -> None:
    config = load_config()
    orders = [int(sector.get("order", 100)) for sector in config["sectors"]]
    assert orders == sorted(orders)
    assert len(set(orders)) == len(orders)


def test_all_sectors_active_after_full_build() -> None:
    config = load_config()
    active = {sector["key"] for sector in config["sectors"] if sector.get("active")}
    assert active == {sector["key"] for sector in config["sectors"]}
    by_key = {sector["key"]: sector for sector in config["sectors"]}
    assert by_key["health_care"].get("vertical") == "healthcare"


# ---------------------------------------------------------------- gate


@pytest.mark.db
def test_build_exposure_marks_unmapped_companies() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")

    result = landscape.build_exposure(conn)
    assert result["companies"] >= 1

    rows = db.fetch_all(
        conn,
        "select ticker, qualified, qualification, nodes from graph_company_exposure",
    )
    assert rows
    for row in rows:
        # A company with no linked dependency node can never be qualified.
        if not row["nodes"]:
            assert row["qualified"] is False
            assert row["qualification"] == "unmapped"
        # A qualified company must carry at least one linked node with a reason.
        if row["qualified"]:
            assert row["qualification"] in {"chokepoint", "dependency"}
            assert row["nodes"]


@pytest.mark.db
def test_supplier_shares_stay_in_percent_units() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")

    row = db.fetch_one(
        conn,
        """
        select e.dst_node_id
          from graph_edges e
          join graph_nodes n on n.node_id = e.src_node_id
         where e.valid_to is null
           and e.status = 'published'
           and n.node_type = 'geography'
           and e.share_pct is not null
         order by e.share_pct desc
         limit 1
        """,
    )
    if not row:
        pytest.skip("no cited geography share in this database")

    result = landscape.suppliers(conn, row["dst_node_id"])
    assert result["geographies"]
    for geography in result["geographies"]:
        assert 0 <= float(geography["share_pct"]) <= 100
    # A dominant country share must be reported as a percentage, not x100.
    assert result["concentration"]["top_supplier_share_pct"] <= 100
