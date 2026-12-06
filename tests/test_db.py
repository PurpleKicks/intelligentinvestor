from datetime import date

import pytest

from ii import db

CIK = "9999999999"


@pytest.mark.db
def test_migrations_and_point_in_time() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")

    try:
        db.migrate(conn)
        assert db.migrate(conn) == [], "second migrate must be a no-op"
        # Regression: migrations must commit. A rolled-back DDL block left prices_daily
        # missing even though the filename was reported as applied.
        assert db.table_exists(conn, "prices_daily")
        assert db.table_exists(conn, "regime_snapshot")

        conn.execute("delete from fact where cik = %s", (CIK,))
        insert = """
            insert into fact
              (cik, taxonomy, tag, unit, value, period_start, period_end, filed_at,
               form, accession_no, source_fact_hash)
            values (%s, 'us-gaap', 'TestRevenue', 'USD', %s, %s, %s, %s, '10-Q', %s, %s)
        """
        conn.execute(
            insert,
            (CIK, 100, date(2024, 1, 1), date(2024, 3, 31), date(2024, 4, 15), "A1", "h1"),
        )
        conn.execute(
            insert,
            (CIK, 200, date(2024, 4, 1), date(2024, 6, 30), date(2024, 7, 15), "A2", "h2"),
        )
        conn.commit()

        early = db.fetch_all(
            conn,
            "select value from fact where cik = %s and filed_at <= %s order by value",
            (CIK, date(2024, 5, 1)),
        )
        late = db.fetch_all(
            conn,
            "select value from fact where cik = %s and filed_at <= %s order by value",
            (CIK, date(2024, 8, 1)),
        )
        assert [row["value"] for row in early] == [100]
        assert [row["value"] for row in late] == [100, 200]
    finally:
        conn.execute("delete from fact where cik = %s", (CIK,))
        conn.commit()
        conn.close()
