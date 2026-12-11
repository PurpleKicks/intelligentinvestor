"""Canonical sector taxonomy and the sector-first navigation contract.

The database stores one row per canonical sector and a ``company.sector_key``
foreign key. Building is idempotent: the YAML file is the source of truth and the
table is derived from it.
"""

from __future__ import annotations

import logging
from typing import Any

import yaml

from . import db
from .config import get_settings

log = logging.getLogger(__name__)


def load_config() -> dict[str, Any]:
    path = get_settings().config_dir / "sectors.yaml"
    return yaml.safe_load(path.read_text())


def build(conn) -> dict[str, Any]:
    """Upsert sectors and remap company rows from the TradingView label."""
    config = load_config()
    sectors = config.get("sectors") or []
    label_map = dict(config.get("label_map") or {})
    overrides = dict(config.get("ticker_overrides") or {})

    with conn.cursor() as cur:
        for sector in sectors:
            cur.execute(
                """
                insert into sector (sector_key, label, short_label, etf_symbol,
                                    display_order, is_active, vertical)
                values (%s, %s, %s, %s, %s, %s, %s)
                on conflict (sector_key) do update set
                  label = excluded.label,
                  short_label = excluded.short_label,
                  etf_symbol = excluded.etf_symbol,
                  display_order = excluded.display_order,
                  is_active = excluded.is_active,
                  vertical = excluded.vertical,
                  updated_at = now()
                """,
                (
                    sector["key"],
                    sector["label"],
                    sector.get("short") or sector["label"],
                    sector.get("etf"),
                    int(sector.get("order", 100)),
                    bool(sector.get("active", False)),
                    sector.get("vertical"),
                ),
            )

        companies = db.fetch_all(conn, "select company_id, ticker, sector from company")
        mapped = 0
        unmapped: list[str] = []
        for company in companies:
            key = overrides.get(company["ticker"]) or label_map.get(company["sector"])
            if not key:
                unmapped.append(company["ticker"] or company["company_id"])
                continue
            cur.execute(
                "update company set sector_key = %s where company_id = %s",
                (key, company["company_id"]),
            )
            mapped += 1
    conn.commit()
    return {
        "sectors": len(sectors),
        "companies": len(companies),
        "mapped": mapped,
        "unmapped": unmapped,
    }


def list_sectors(conn) -> list[dict[str, Any]]:
    """Sector index with coverage counts.

    ``companies`` is every company mapped to the sector. ``vertical_companies``
    is how many of those belong to a built vertical, which is the number the
    sector card should show.
    """
    return db.fetch_all(
        conn,
        """
        select s.sector_key, s.label, s.short_label, s.etf_symbol, s.display_order,
               s.is_active, s.vertical,
               count(c.company_id) as companies,
               count(c.company_id) filter (
                 where s.is_active
                    or exists (
                      select 1 from universe_mapping u
                       where u.cik = c.cik and u.in_vertical
                    )
               ) as vertical_companies,
               count(c.company_id) filter (
                 where c.archetype is not null
               ) as classified
          from sector s
          left join company c on c.sector_key = s.sector_key
         group by s.sector_key
         order by s.display_order
        """,
    )


def get(conn, key: str) -> dict[str, Any] | None:
    return db.fetch_one(conn, "select * from sector where sector_key = %s", (key,))


def key_for_ticker(conn, ticker: str) -> str | None:
    row = db.fetch_one(conn, "select sector_key from company where ticker = %s", (ticker.upper(),))
    return row["sector_key"] if row else None
