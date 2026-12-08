from __future__ import annotations

import logging
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from ..config import get_settings
from ..rawstore import record_raw, write_raw
from ..run import RunHandle

log = logging.getLogger(__name__)


def load_price_config() -> dict:
    import yaml

    path = get_settings().config_dir / "price_symbols.yaml"
    return yaml.safe_load(path.read_text())


def _flatten_columns(frame: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if isinstance(frame.columns, pd.MultiIndex):
        for level in range(frame.columns.nlevels):
            if symbol in frame.columns.get_level_values(level):
                frame = frame.xs(symbol, axis=1, level=level)
                break
        else:
            frame.columns = frame.columns.get_level_values(0)
    frame.columns = [str(col).strip().lower().replace(" ", "_") for col in frame.columns]
    return frame


def _normalise(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    index = pd.to_datetime(frame.index)
    if getattr(index, "tz", None) is not None:
        index = index.tz_localize(None)
    frame.index = index.normalize()
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    for column in (
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
        "dividends",
        "stock_splits",
    ):
        if column not in frame.columns:
            frame[column] = pd.NA
    frame["adj_close"] = frame["adj_close"].fillna(frame["close"])
    return frame


def _rows(frame: pd.DataFrame, symbol: str) -> list[tuple]:
    rows: list[tuple] = []
    for moment, row in frame.iterrows():
        close = row.get("close")
        adj_close = row.get("adj_close")
        if pd.isna(close) or pd.isna(adj_close):
            continue
        volume = row.get("volume")
        rows.append(
            (
                symbol,
                moment.date(),
                None if pd.isna(row.get("open")) else float(row["open"]),
                None if pd.isna(row.get("high")) else float(row["high"]),
                None if pd.isna(row.get("low")) else float(row["low"]),
                float(close),
                float(adj_close),
                None if pd.isna(volume) else int(volume),
            )
        )
    return rows


def _actions(frame: pd.DataFrame, symbol: str) -> list[tuple]:
    """Return dividend and split rows from a yfinance frame."""
    rows: list[tuple] = []
    for moment, row in frame.iterrows():
        for column, action_type in (("dividends", "dividend"), ("stock_splits", "split")):
            value = row.get(column)
            if value is None or pd.isna(value) or float(value) == 0:
                continue
            rows.append((symbol, moment.date(), action_type, float(value)))
    return rows


def ingest_symbol(
    conn,
    symbol: str,
    *,
    start: date,
    end: date | None = None,
    handle: RunHandle | None = None,
) -> dict[str, int | str]:
    end = end or (date.today() + timedelta(days=1))
    frame = yf.download(
        symbol,
        start=start.isoformat(),
        end=end.isoformat(),
        auto_adjust=False,
        actions=True,
        progress=False,
        threads=False,
    )
    if frame is None or frame.empty:
        raise RuntimeError(f"yfinance returned no data for {symbol}")

    frame = _normalise(_flatten_columns(frame, symbol))
    raw = frame.to_csv().encode()
    ref = write_raw(
        source="yfinance",
        dataset=symbol.lower(),
        as_of=date.today(),
        content=raw,
        url=f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        ext="csv",
    )
    record_raw(conn, ref, handle.run_id if handle else None)
    if handle:
        handle.add_bytes(ref.bytes)

    rows = _rows(frame, symbol)
    with conn.cursor() as cur:
        cur.executemany(
            """
            insert into prices_daily
              (symbol, date, open, high, low, close, adj_close, volume, source)
            values (%s, %s, %s, %s, %s, %s, %s, %s, 'yfinance')
            on conflict (symbol, date) do update set
              open = excluded.open,
              high = excluded.high,
              low = excluded.low,
              close = excluded.close,
              adj_close = excluded.adj_close,
              volume = excluded.volume,
              retrieved_at = now()
            """,
            rows,
        )
    actions = _actions(frame, symbol)
    if actions:
        with conn.cursor() as cur:
            cur.executemany(
                """
                insert into price_action (symbol, date, action_type, value)
                values (%s, %s, %s, %s)
                on conflict (symbol, date, action_type) do update set
                  value = excluded.value,
                  retrieved_at = now()
                """,
                actions,
            )
    conn.commit()
    if handle:
        handle.add_rows(len(rows) + len(actions))
    log.info(
        "prices %s: %d rows, %d actions, %s..%s",
        symbol,
        len(rows),
        len(actions),
        rows[0][1],
        rows[-1][1],
    )
    return {
        "symbol": symbol,
        "rows": len(rows),
        "actions": len(actions),
        "start": str(rows[0][1]),
        "end": str(rows[-1][1]),
    }


def ingest_symbols(
    conn,
    symbols: list[str],
    *,
    start: date | None = None,
    handle: RunHandle | None = None,
) -> list[dict[str, int | str]]:
    config = load_price_config()
    start_date = start or date.fromisoformat(str(config.get("start", "2005-01-01")))
    results = []
    for symbol in symbols:
        results.append(ingest_symbol(conn, symbol.upper(), start=start_date, handle=handle))
    return results
