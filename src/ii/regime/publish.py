"""Persistence for regime snapshots and walk-forward artefacts."""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from psycopg.types.json import Jsonb

from .. import db
from ..config import get_settings

log = logging.getLogger(__name__)


def model_version(config: dict[str, Any]) -> str:
    return f"regime-v{config.get('version', '1.0.0')}"


def scheduler_version(config: dict[str, Any]) -> str:
    return model_version(config)


def save_snapshot(
    conn,
    *,
    entity: str,
    as_of: date,
    row: pd.Series,
    version: str,
    metrics: dict[str, Any] | None = None,
) -> None:
    payload = (
        as_of,
        entity,
        version,
        str(row["state"]),
        float(row["growing"]),
        float(row["flat"]),
        float(row["crashing"]),
        float(row["crash_prob"]),
        Jsonb(list(row["drivers"])),
        Jsonb(metrics or {}),
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into regime_snapshot
              (as_of, entity, model_version, state,
               prob_growing, prob_flat, prob_crashing, crash_prob, drivers, metrics)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (as_of, entity, model_version) do update set
              state = excluded.state,
              prob_growing = excluded.prob_growing,
              prob_flat = excluded.prob_flat,
              prob_crashing = excluded.prob_crashing,
              crash_prob = excluded.crash_prob,
              drivers = excluded.drivers,
              metrics = excluded.metrics,
              created_at = now()
            """,
            payload,
        )
    conn.commit()


def latest_snapshot(conn, entity: str) -> dict[str, Any] | None:
    return db.fetch_one(
        conn,
        """
        select as_of, entity, model_version, state,
               prob_growing, prob_flat, prob_crashing, crash_prob, drivers, metrics
          from regime_snapshot
         where entity = %s
         order by as_of desc, created_at desc
         limit 1
        """,
        (entity,),
    )


def snapshot_history(conn, entity: str, limit: int = 24) -> list[dict[str, Any]]:
    return db.fetch_all(
        conn,
        """
        select as_of, state, prob_growing, prob_flat, prob_crashing, crash_prob
          from regime_snapshot
         where entity = %s
         order by as_of desc
         limit %s
        """,
        (entity, limit),
    )


def write_artefacts(result: pd.DataFrame, metrics: dict[str, Any], entity: str) -> Path:
    target = get_settings().data_dir / "normalized" / "regime"
    target.mkdir(parents=True, exist_ok=True)
    stamped = target / f"{entity}_walk_forward.csv"
    result.to_csv(stamped)
    summary = target / f"{entity}_metrics.json"
    summary.write_text(json.dumps(metrics, indent=2, default=str))
    log.info("regime artefacts: %s, %s", stamped, summary)
    return stamped
