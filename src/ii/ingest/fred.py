from __future__ import annotations

import json
import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import yaml

from ..config import get_settings
from ..http import HttpClient, HttpError
from ..rawstore import record_raw, write_raw
from ..run import RunHandle

log = logging.getLogger(__name__)

CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
API_URL = "https://api.stlouisfed.org/fred/series/observations"


def load_series_config() -> dict[str, Any]:
    path = get_settings().config_dir / "fred_series.yaml"
    data = yaml.safe_load(path.read_text())
    if "series" not in data:
        raise RuntimeError(f"{path} has no 'series' key")
    return data


def parse_csv(text: str) -> list[tuple[date, Decimal | None]]:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return []
    header = [part.strip().strip('"') for part in lines[0].split(",")]
    if len(header) < 2:
        raise ValueError(f"unexpected FRED CSV header: {lines[0]!r}")
    observations: list[tuple[date, Decimal | None]] = []
    for line in lines[1:]:
        parts = [part.strip().strip('"') for part in line.split(",")]
        if len(parts) < 2:
            continue
        try:
            moment = date.fromisoformat(parts[0])
        except ValueError:
            continue
        raw_value = parts[1]
        if raw_value in {"", ".", "NA", "N/A"}:
            observations.append((moment, None))
            continue
        try:
            observations.append((moment, Decimal(raw_value)))
        except InvalidOperation:
            observations.append((moment, None))
    return observations


def parse_api_json(payload: dict[str, Any]) -> list[tuple[date, Decimal | None]]:
    observations: list[tuple[date, Decimal | None]] = []
    for item in payload.get("observations") or []:
        try:
            moment = date.fromisoformat(str(item["date"]))
        except (KeyError, ValueError):
            continue
        raw_value = str(item.get("value", ".")).strip()
        if raw_value in {"", ".", "NA", "N/A"}:
            observations.append((moment, None))
            continue
        try:
            observations.append((moment, Decimal(raw_value)))
        except InvalidOperation:
            observations.append((moment, None))
    return observations


def ingest_series(
    conn,
    client: HttpClient,
    series_id: str,
    *,
    handle: RunHandle | None = None,
    as_of: date | None = None,
) -> int:
    settings = get_settings()
    moment = as_of or date.today()
    observations: list[tuple[date, Decimal | None]]
    payload_text: bytes
    url: str

    if settings.fred_api_key:
        url = API_URL
        response = client.get(
            url,
            params={
                "series_id": series_id,
                "api_key": settings.fred_api_key,
                "file_type": "json",
            },
            accept="application/json",
        )
        payload_text = response.content
        observations = parse_api_json(json.loads(payload_text))
        ext = "json"
    else:
        url = CSV_URL
        response = client.get(url, params={"id": series_id})
        payload_text = response.content
        observations = parse_csv(payload_text.decode("utf-8-sig"))
        ext = "csv"

    ref = write_raw(
        source="fred",
        dataset=series_id,
        as_of=moment,
        content=payload_text,
        url=str(response.url),
        http_status=response.status_code,
        ext=ext,
    )
    record_raw(conn, ref, handle.run_id if handle else None)
    if handle:
        handle.add_bytes(ref.bytes)

    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into macro_series (series_id, observation_date, value, source)
            values (%s, %s, %s, 'fred')
            on conflict (series_id, observation_date) do update set
              value = excluded.value,
              retrieved_at = now()
            """,
            [(series_id, moment_, value) for moment_, value in observations],
        )
    conn.commit()
    if handle:
        handle.add_rows(len(observations))
    log.info("fred %s: %d observations", series_id, len(observations))
    return len(observations)


def ingest_many(
    conn,
    client: HttpClient,
    series_ids: list[str],
    *,
    handle: RunHandle | None = None,
) -> dict[str, int]:
    results: dict[str, int] = {}
    for series_id in series_ids:
        try:
            results[series_id] = ingest_series(conn, client, series_id, handle=handle)
        except HttpError as exc:
            log.error("fred %s failed: %s", series_id, exc)
            results[series_id] = -1
    return results
