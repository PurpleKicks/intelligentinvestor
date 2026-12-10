from __future__ import annotations

import logging
import subprocess
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import lru_cache
from typing import Any

from psycopg.types.json import Jsonb

from .config import get_settings

log = logging.getLogger(__name__)


def _jsonable(value: Any) -> Any:
    """Coerce run params/extras into JSON-safe values.

    Run metadata is free-form and easy to fill with dates, Decimals or
    dataclasses from the caller's result dicts. Serialise those here instead
    of letting psycopg fail after the underlying work has already committed.
    """
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


@lru_cache(maxsize=1)
def git_sha() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=get_settings().data_dir.parent,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        return result.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


@dataclass
class RunHandle:
    run_id: str
    conn: Any
    rows_written: int = 0
    bytes_fetched: int = 0
    extras: dict[str, Any] = field(default_factory=dict)

    def add_rows(self, count: int) -> None:
        self.rows_written += count

    def add_bytes(self, count: int) -> None:
        self.bytes_fetched += count

    def note(self, **kwargs: Any) -> None:
        self.extras.update(kwargs)


@contextmanager
def record_run(
    conn: Any,
    *,
    source: str,
    dataset: str,
    params: dict[str, Any] | None = None,
) -> Iterator[RunHandle]:
    """Open a run row, yield a handle, and close the row with ok/failed status."""
    now = datetime.now(UTC)
    run_id = f"run_{now:%Y%m%dT%H%M%S}_{source}_{dataset}_{uuid.uuid4().hex[:6]}"
    conn.execute(
        """
        insert into run (run_id, source, dataset, status, started_at, params, git_sha)
        values (%s, %s, %s, 'running', %s, %s, %s)
        """,
        (run_id, source, dataset, now, Jsonb(_jsonable(params or {})), git_sha()),
    )
    conn.commit()

    handle = RunHandle(run_id=run_id, conn=conn)
    log.info("run %s started (%s/%s)", run_id, source, dataset)
    try:
        yield handle
    except Exception as exc:
        conn.rollback()
        conn.execute(
            """
            update run
               set status = 'failed', finished_at = now(), rows_written = %s,
                   bytes_fetched = %s, error = %s,
                   params = params || %s::jsonb
             where run_id = %s
            """,
            (handle.rows_written, handle.bytes_fetched, str(exc), Jsonb(_jsonable(handle.extras)), run_id),
        )
        conn.commit()
        log.error("run %s failed: %s", run_id, exc)
        raise
    else:
        conn.execute(
            """
            update run
               set status = 'ok', finished_at = now(), rows_written = %s,
                   bytes_fetched = %s, params = params || %s::jsonb
             where run_id = %s
            """,
            (handle.rows_written, handle.bytes_fetched, Jsonb(_jsonable(handle.extras)), run_id),
        )
        conn.commit()
        log.info(
            "run %s ok: %d rows, %d bytes",
            run_id,
            handle.rows_written,
            handle.bytes_fetched,
        )
