from __future__ import annotations

import csv
import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from .config import get_settings
from .identifiers import cik10, company_id_for_cik, normalize_ticker

log = logging.getLogger(__name__)

_NBSP = "\u00a0"
_MINUS = "\u2212"
_NUMBER = re.compile(r"^(-?\d+(?:\.\d+)?)\s*([KMBT])?$", re.IGNORECASE)
_MULTIPLIER = {
    None: Decimal(1),
    "K": Decimal(1_000),
    "M": Decimal(1_000_000),
    "B": Decimal(1_000_000_000),
    "T": Decimal(1_000_000_000_000),
}

REQUIRED_COLUMNS = {"symbol", "sector", "symbol2", "mkt_cap"}


class SeedFormatError(RuntimeError):
    pass


@dataclass(frozen=True)
class SeedRow:
    row_no: int
    ticker: str
    company_name: str
    sector: str
    market_cap_usd: Decimal | None
    price_usd: Decimal | None
    pe: Decimal | None
    raw: dict[str, str]
    snapshot_at: datetime


@dataclass(frozen=True)
class Classification:
    in_vertical: bool
    vertical_role: str
    archetype: str | None
    reason: str


# ---------------------------------------------------------------- parsing


def _clean(value: object) -> str:
    return (
        str(value)
        .replace(_NBSP, " ")
        .replace(_MINUS, "-")
        .replace("\u2009", " ")
        .strip()
    )


def parse_scaled_number(value: object) -> Decimal | None:
    """Parse '4.98 T USD', '7.83 B USD', '206.69 USD', '1,234'. None on junk."""
    text = _clean(value)
    if not text:
        return None
    text = text.replace(",", "").replace("USD", "").replace("%", "").strip()
    match = _NUMBER.match(text)
    if not match:
        return None
    try:
        number = Decimal(match.group(1))
    except InvalidOperation:
        return None
    multiplier = _MULTIPLIER.get(match.group(2).upper() if match.group(2) else None, Decimal(1))
    return number * multiplier


def parse_price(value: object) -> Decimal | None:
    text = _clean(value)
    if not text:
        return None
    text = text.replace(",", "").replace("USD", "").strip()
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse_ratio(value: object) -> Decimal | None:
    text = _clean(value)
    if not text or text in {"-", "—", "N/A", "n/a", "NM"}:
        return None
    text = text.replace(",", "").replace("%", "").strip()
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse_snapshot_at(order_value: str) -> datetime:
    """The scraper's order field is '<epoch-seconds>-<row>'. Use the epoch as snapshot time."""
    prefix = str(order_value).split("-", 1)[0]
    if not prefix.isdigit():
        raise SeedFormatError(f"cannot read snapshot time from order value {order_value!r}")
    return datetime.fromtimestamp(int(prefix), UTC)


def read_seed_csv(path: Path, *, snapshot_date: date | None = None) -> tuple[datetime, list[SeedRow]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise SeedFormatError("empty CSV")
        missing = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing:
            raise SeedFormatError(f"missing required columns: {sorted(missing)}")
        rows: list[SeedRow] = []
        snapshot_at: datetime | None = None
        for row_no, row in enumerate(reader, start=1):
            moment = parse_snapshot_at(row.get("web_scraper_order", "0-1"))
            snapshot_at = snapshot_at or moment
            rows.append(
                SeedRow(
                    row_no=row_no,
                    ticker=normalize_ticker(row["symbol2"]),
                    company_name=(row.get("symbol") or "").strip(),
                    sector=(row.get("sector") or "").strip(),
                    market_cap_usd=parse_scaled_number(row.get("mkt_cap")),
                    price_usd=parse_price(row.get("price")),
                    pe=parse_ratio(row.get("p_e")),
                    raw={k: v for k, v in row.items() if k is not None},
                    snapshot_at=moment,
                )
            )
    if snapshot_at is None:
        raise SeedFormatError("no rows in CSV")
    if snapshot_date is not None:
        snapshot_at = datetime(
            snapshot_date.year, snapshot_date.month, snapshot_date.day, tzinfo=UTC
        )
    return snapshot_at, rows


# ---------------------------------------------------------------- classification


def load_universe_config(path: Path | None = None) -> dict[str, Any]:
    settings = get_settings()
    config_path = path or settings.config_dir / "universe.yaml"
    data = yaml.safe_load(config_path.read_text())
    for key in ("core_sectors", "health_services", "adjacent", "archetype_hints"):
        if key not in data:
            raise SeedFormatError(f"{config_path} is missing {key!r}")
    return data


def _flatten_hints(hints: dict[str, list[str]]) -> dict[str, str]:
    return {
        normalize_ticker(ticker): archetype
        for archetype, tickers in hints.items()
        for ticker in tickers
    }


def classify(ticker: str, sector: str, config: dict[str, Any]) -> Classification:
    ticker = normalize_ticker(ticker)
    adjacent = config["adjacent"]
    if ticker in adjacent:
        entry = adjacent[ticker] or {}
        role = entry.get("role", "supplier")
        note = entry.get("note")
        reason = f"adjacent by business model ({role})" + (f": {note}" if note else "")
        return Classification(True, role, entry.get("archetype"), reason)

    if sector in set(config["core_sectors"]):
        hint = _flatten_hints(config["archetype_hints"]).get(ticker)
        return Classification(
            True,
            "core",
            hint or "pending",
            "core healthcare sector" if hint else "core healthcare sector; archetype pending fundamentals",
        )

    if sector == "Health services":
        services = config["health_services"]
        if ticker in {normalize_ticker(t) for t in services.get("exclude", [])}:
            return Classification(
                False, "excluded", None, "payer/provider excluded from the healthcare vertical"
            )
        include = {normalize_ticker(t): v for t, v in services.get("include", {}).items()}
        if ticker in include:
            entry = include[ticker] or {}
            return Classification(
                True,
                entry.get("role", "core"),
                entry.get("archetype"),
                "health services included by business model",
            )
        return Classification(
            False,
            "excluded",
            None,
            "health services not on the include list; pending review",
        )

    return Classification(False, "non_healthcare", None, "outside the healthcare vertical")


def market_cap_bucket(market_cap: Decimal | None, config: dict[str, Any]) -> str | None:
    if market_cap is None:
        return None
    buckets = config["market_cap_buckets"]
    if market_cap >= Decimal(buckets["mega"]):
        return "mega"
    if market_cap >= Decimal(buckets["large"]):
        return "large"
    if market_cap >= Decimal(buckets["mid"]):
        return "mid"
    if market_cap >= Decimal(buckets["small"]):
        return "small"
    return "micro"


# ---------------------------------------------------------------- persistence


def upsert_seed(conn, snapshot_at: datetime, rows: list[SeedRow]) -> int:
    payload = [
        (
            row.snapshot_at,
            row.snapshot_at.date(),
            row.row_no,
            row.company_name,
            row.sector,
            row.ticker,
            row.market_cap_usd,
            row.price_usd,
            row.pe,
            json.dumps(row.raw),
        )
        for row in rows
    ]
    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into universe_seed
              (snapshot_at, snapshot_date, row_no, company_name, tradingview_sector, ticker,
               market_cap_usd, price_usd, pe, raw)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            on conflict (snapshot_at, row_no) do update set
              company_name = excluded.company_name,
              tradingview_sector = excluded.tradingview_sector,
              ticker = excluded.ticker,
              market_cap_usd = excluded.market_cap_usd,
              price_usd = excluded.price_usd,
              pe = excluded.pe,
              raw = excluded.raw
            """,
            payload,
        )
    conn.commit()
    return len(payload)


def seed_rows(conn, snapshot_at: datetime) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            select seed_id, row_no, ticker, company_name, tradingview_sector, market_cap_usd
              from universe_seed
             where snapshot_at = %s
             order by seed_id
            """,
            (snapshot_at,),
        )
        return cur.fetchall()


def resolve(
    conn,
    snapshot_at: datetime,
    ticker_map: dict[str, dict[str, str]],
    config: dict[str, Any],
) -> dict[str, int]:
    counts = {
        "rows": 0,
        "in_vertical": 0,
        "mapped": 0,
        "unmapped": 0,
        "companies": 0,
    }
    for row in seed_rows(conn, snapshot_at):
        counts["rows"] += 1
        ticker = normalize_ticker(row["ticker"])
        classification = classify(ticker, row["tradingview_sector"] or "", config)
        match = ticker_map.get(ticker)
        cik = match["cik"] if match else None
        company_id = company_id_for_cik(cik) if cik else None
        if classification.in_vertical:
            counts["in_vertical"] += 1
        if cik:
            counts["mapped"] += 1
        else:
            counts["unmapped"] += 1

        reason = classification.reason
        if classification.in_vertical and not cik:
            reason += "; no SEC CIK found for ticker"
        if not classification.in_vertical:
            reason += "; outside vertical, not loaded as a company"

        if classification.in_vertical and cik:
            bucketed = market_cap_bucket(row["market_cap_usd"], config)
            conn.execute(
                """
                insert into company
                  (company_id, cik, name, ticker, sector, archetype, market_cap_bucket)
                values (%s, %s, %s, %s, %s, %s, %s)
                on conflict (cik) do update set
                  name = excluded.name,
                  ticker = excluded.ticker,
                  sector = excluded.sector,
                  archetype = coalesce(excluded.archetype, company.archetype),
                  market_cap_bucket = coalesce(excluded.market_cap_bucket, company.market_cap_bucket),
                  last_seen = current_date,
                  updated_at = now()
                """,
                (
                    company_id,
                    cik,
                    (match or {}).get("name") or row["company_name"],
                    ticker,
                    row["tradingview_sector"],
                    classification.archetype,
                    bucketed,
                ),
            )
            conn.execute(
                """
                insert into security (security_id, company_id, ticker)
                values (%s, %s, %s)
                on conflict (ticker) do update set
                  company_id = excluded.company_id
                """,
                (ticker, company_id, ticker),
            )
            counts["companies"] += 1

        conn.execute(
            """
            insert into universe_mapping
              (seed_id, cik, company_id, match_method, match_confidence, in_vertical,
               vertical_role, archetype_hint, reason)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (seed_id) do update set
              cik = excluded.cik,
              company_id = excluded.company_id,
              match_method = excluded.match_method,
              match_confidence = excluded.match_confidence,
              in_vertical = excluded.in_vertical,
              vertical_role = excluded.vertical_role,
              archetype_hint = excluded.archetype_hint,
              reason = excluded.reason,
              updated_at = now()
            """,
            (
                row["seed_id"],
                cik,
                company_id,
                "sec_ticker" if cik else "none",
                1.0 if cik else 0.0,
                classification.in_vertical,
                classification.vertical_role,
                classification.archetype,
                reason,
            ),
        )
    conn.commit()
    return counts


def report(conn) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute(
            """
            select count(*) as rows,
                   count(*) filter (where in_vertical) as in_vertical,
                   count(*) filter (where in_vertical and cik is not null) as mapped,
                   count(*) filter (where in_vertical and cik is null) as unmapped
              from universe_mapping
            """
        )
        summary = cur.fetchone() or {}
        cur.execute(
            """
            select vertical_role, count(*) as n
              from universe_mapping group by 1 order by 1
            """
        )
        roles = cur.fetchall()
        cur.execute(
            """
            select archetype_hint, count(*) as n
              from universe_mapping where in_vertical group by 1 order by n desc
            """
        )
        archetypes = cur.fetchall()
        cur.execute(
            """
            select s.ticker, s.company_name, s.tradingview_sector
              from universe_mapping m join universe_seed s using (seed_id)
             where m.in_vertical and m.cik is null
             order by s.market_cap_usd desc nulls last
            """
        )
        unmapped = cur.fetchall()
    return {
        "summary": summary,
        "roles": roles,
        "archetypes": archetypes,
        "unmapped": unmapped,
    }


def cik_from_ticker_map(ticker_map: dict[str, dict[str, str]], ticker: str) -> str | None:
    match = ticker_map.get(normalize_ticker(ticker))
    return cik10(match["cik"]) if match else None
