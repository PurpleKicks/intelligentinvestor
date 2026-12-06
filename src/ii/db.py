from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable, Sequence
from typing import Any

import psycopg
from psycopg.rows import dict_row

from .config import get_settings

log = logging.getLogger(__name__)


class MigrationError(RuntimeError):
    """Raised when an applied migration was edited or checksums disagree."""


def connect(url: str | None = None, *, autocommit: bool = False) -> psycopg.Connection:
    settings = get_settings()
    return psycopg.connect(
        url or settings.database_url,
        row_factory=dict_row,
        autocommit=autocommit,
        connect_timeout=10,
    )


def migrate(conn: psycopg.Connection | None = None) -> list[str]:
    """Apply pending sql/*.sql migrations in order. Returns the filenames applied."""
    owns = conn is None
    conn = conn or connect()
    applied_now: list[str] = []
    try:
        conn.execute(
            """
            create table if not exists schema_migration (
              filename   text primary key,
              checksum   text not null,
              applied_at timestamptz not null default now()
            )
            """
        )
        conn.commit()

        applied = {
            row["filename"]: row["checksum"]
            for row in fetch_all(conn, "select filename, checksum from schema_migration")
        }
        # End the read transaction so each migration below runs in its own committed
        # transaction; otherwise the implicit read transaction would roll the DDL back
        # when the connection closes.
        conn.commit()

        for path in sorted(get_settings().sql_dir.glob("*.sql")):
            checksum = hashlib.sha256(path.read_bytes()).hexdigest()
            previous = applied.get(path.name)
            if previous is not None:
                if previous != checksum:
                    raise MigrationError(
                        f"{path.name} was edited after being applied. "
                        "Add a new migration instead of changing history."
                    )
                continue
            log.info("applying migration %s", path.name)
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute(
                    "insert into schema_migration (filename, checksum) values (%s, %s)",
                    (path.name, checksum),
                )
            applied_now.append(path.name)
        return applied_now
    finally:
        if owns:
            conn.close()


def reset_database(conn: psycopg.Connection) -> None:
    """Drop and recreate the public schema. Destructive: callers must confirm."""
    conn.execute("drop schema public cascade")
    conn.execute("create schema public")
    conn.commit()
    migrate(conn)


def execute(conn: psycopg.Connection, sql: str, params: Sequence[Any] | None = None) -> int:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.rowcount


def executemany(
    conn: psycopg.Connection, sql: str, rows: Iterable[Sequence[Any]]
) -> int:
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
        return cur.rowcount


def fetch_all(
    conn: psycopg.Connection, sql: str, params: Sequence[Any] | None = None
) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def fetch_one(
    conn: psycopg.Connection, sql: str, params: Sequence[Any] | None = None
) -> dict[str, Any] | None:
    rows = fetch_all(conn, sql, params)
    return rows[0] if rows else None


def table_exists(conn: psycopg.Connection, name: str) -> bool:
    row = fetch_one(conn, "select to_regclass(%s) as oid", (f"public.{name}",))
    return bool(row and row["oid"])


def incident(
    conn: psycopg.Connection,
    *,
    code: str,
    detail: str,
    severity: str = "warn",
    source: str | None = None,
    run_id: str | None = None,
) -> None:
    execute(
        conn,
        """
        insert into data_incident (run_id, source, severity, code, detail)
        values (%s, %s, %s, %s, %s)
        """,
        (run_id, source, severity, code, detail),
    )
