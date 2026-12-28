"""Autonomous decision refresh (run whenever the app is opened).

The API is read-only at request time; this module is the one sanctioned
writer pipeline. On backend startup (see api.py lifespan/startup hook) it
checks staleness and, if due, runs the full decision chain in a background
thread so the first page the user sees is never blocked:

    prices -> fundamentals/valuation -> regime -> per-sector ranking+sleeve -> master

Due logic (pure functions, unit-tested):
- prices are due when the latest stored price is >=2 calendar days old on a
  weekday (Friday prices are fine over the weekend);
- the decision pipeline is due when the latest ranking snapshot predates the
  latest available price.

Disable with env II_AUTOREFRESH=0. Force anytime via POST /api/refresh or
`ii refresh --force`. Every run is recorded in the `run` manifest table.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import os
import threading
from datetime import date, datetime, timedelta
from typing import Any

from . import db, fundamentals, peers, sectors, valuation
from .graph import landscape as graph_landscape
from .run import record_run

log = logging.getLogger(__name__)

_STATE: dict[str, Any] = {
    "running": False,
    "step": None,
    "started_at": None,
    "finished_at": None,
    "error": None,
    "last_result": None,
}
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _state_snapshot() -> dict[str, Any]:
    with _LOCK:
        return dict(_STATE)


def _begin() -> bool:
    """Claim the pipeline slot. True if this caller may run it."""
    with _LOCK:
        if _STATE["running"]:
            return False
        _STATE.update(running=True, step="queued", error=None,
                      started_at=_now(), finished_at=None)
    return True


def _finish(result: dict[str, Any], error: str | None = None) -> None:
    with _LOCK:
        _STATE.update(running=False, step=None, finished_at=_now(), last_result=result)
        if error:
            _STATE["error"] = error


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def prices_due(
    max_price_date: date | None, today: date, *, attempted_today: bool = False
) -> bool:
    """True when stored prices are stale enough to re-ingest.

    `attempted_today` suppresses retries after a successful refresh already
    ran today (a market holiday can keep the latest close older than the
    calendar threshold — without this, every app open would re-run).
    """
    if attempted_today:
        return False
    if max_price_date is None:
        return True
    if today.weekday() >= 5:  # weekend: Friday's close is still current
        return False
    return (today - max_price_date).days >= 2


def pipeline_due(max_price_date: date | None, latest_ranking_as_of: date | None) -> bool:
    """True when decisions predate the newest prices (or don't exist)."""
    if max_price_date is None:
        return True
    if latest_ranking_as_of is None:
        return True
    return latest_ranking_as_of < max_price_date


def snapshot_dates(conn) -> dict[str, Any]:
    """Latest available dates across the decision chain."""

    def _max(table: str, extra: str = "") -> Any:
        row = db.fetch_one(conn, f"select max(as_of) as a from {table} {extra}")
        return _as_date(row["a"]) if row else None

    price_row = db.fetch_one(conn, "select max(date) as d from prices_daily")
    attempt_row = db.fetch_one(
        conn,
        """
        select max(finished_at) as t from run
         where source = 'autonomous_refresh' and dataset = 'pipeline' and status = 'ok'
        """,
    )
    return {
        "last_refresh_at": _as_date(attempt_row["t"]) if attempt_row else None,
        "max_price_date": _as_date(price_row["d"]) if price_row else None,
        "latest_ranking_as_of": _max("ranking_snapshot"),
        "latest_regime_as_of": _max("regime_snapshot"),
        "latest_sleeve_as_of": _max("sector_portfolio_snapshot"),
        "latest_master_as_of": _max(
            "portfolio_snapshot", "where registry_version like 'master-%'"
        ),
    }


def status(conn, *, today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    dates = snapshot_dates(conn)
    attempted_today = dates.get("last_refresh_at") == today
    due_prices = prices_due(dates["max_price_date"], today, attempted_today=attempted_today)
    due_pipeline = pipeline_due(dates["max_price_date"], dates["latest_ranking_as_of"])
    state = _state_snapshot()
    return {
        **{k: (v.isoformat() if isinstance(v, date) else v) for k, v in dates.items()},
        "needs_refresh": due_prices or due_pipeline,
        "prices_due": due_prices,
        "pipeline_due": due_pipeline,
        "running": state["running"],
        "step": state["step"],
        "started_at": state["started_at"],
        "finished_at": state["finished_at"],
        "error": state["error"],
        "last_result": state["last_result"],
    }


def _sector_keys(conn) -> list[str]:
    rows = db.fetch_all(conn, "select sector_key from sector order by sector_key")
    keys = [r["sector_key"] for r in rows if r.get("sector_key")]
    if keys:
        return keys
    return ["health_care"]


def _step_prices(conn) -> dict[str, Any]:
    from .ingest import prices as prices_ingest

    cfg = prices_ingest.load_price_config()
    tickers = [
        r["ticker"].upper()
        for r in db.fetch_all(conn, "select distinct ticker from company where ticker is not null")
    ]
    symbols = sorted(set(tickers) | {s.upper() for s in cfg.get("symbols", [])})
    row = db.fetch_one(conn, "select max(date) as d from prices_daily")
    latest = _as_date(row["d"]) if row else None
    start = (latest - timedelta(days=7)) if latest else None
    ok = 0
    failed: list[str] = []
    with record_run(
        conn, source="yfinance", dataset="prices_auto_refresh", params={"symbols": len(symbols)}
    ) as handle:
        for symbol in symbols:
            try:
                prices_ingest.ingest_symbol(conn, symbol, start=start, handle=handle)
                ok += 1
            except Exception as exc:  # a thin ticker must not abort the chain
                conn.rollback()
                failed.append(f"{symbol}: {exc}")
        handle.note(symbols=ok, failed=len(failed), start=str(start))
    return {"symbols": ok, "failed": len(failed), "failures": failed[:5]}


def _step_trials_signals(conn) -> dict[str, Any]:
    """Weekly trials ingest + automated promise signals (docs/11 §9).

    Runs trials ingest for covered tickers, then refreshes the generated
    signal overlay from CT.gov/openFDA/SEC evidence. Fail-soft: a network
    or per-ticker failure is reported in the step result, never aborting
    the chain. Skipped entirely when the overlay is <7 days old.
    """
    from datetime import date as _date

    from . import signals
    from .ingest import trials as trials_ingest

    if not signals.overlay_due(signals.overlay_checked_date(), _date.today()):
        return {"skipped": "overlay fresh (<7d)"}
    result: dict[str, Any] = {}
    try:
        result["trials"] = trials_ingest.ingest_tickers(
            conn, sorted(trials_ingest.SPONSOR_TERMS)
        )
        conn.commit()
    except Exception as exc:  # network/API failure must not abort valuation
        conn.rollback()
        result["trials_error"] = f"{type(exc).__name__}: {exc}"
    try:
        result["signals"] = signals.refresh_overlay(conn)
        conn.commit()
    except Exception as exc:
        conn.rollback()
        result["signals_error"] = f"{type(exc).__name__}: {exc}"
    return result


def _step_fundamentals(conn) -> dict[str, Any]:
    normalized = fundamentals.normalize(conn)
    peers.build(conn)
    sectors.build(conn)
    graph_landscape.build_positions(conn)
    graph_landscape.build_exposure(conn)
    value_stats = valuation.build(conn)
    pruned = fundamentals.prune_unreferenced_facts(conn)
    return {"normalized": normalized.get("rows"), "pruned_facts": pruned,
            "with_fair_value": value_stats.get("with_fair_value")}


def _step_regime(conn) -> dict[str, Any]:
    from .cli import cmd_regime_run

    cmd_regime_run(argparse.Namespace(entities=None, no_walk_forward=False))
    row = db.fetch_one(conn, "select max(as_of) as a from regime_snapshot")
    return {"regime_as_of": str(row["a"]) if row else None}


def _step_rankings_sleeves_master(conn) -> dict[str, Any]:
    from .master_portfolio import build_master, persist_master
    from .master_portfolio import load_registry as master_cfg
    from .ranking import build_ranking, persist_ranking
    from .ranking import load_registry as ranking_cfg
    from .sector_portfolio import (
        build_subportfolio,
        persist_subportfolio,
    )
    from .sector_portfolio import (
        load_registry as sleeve_cfg,
    )

    counts: dict[str, int] = {}
    for sector_key in _sector_keys(conn):
        payload = build_ranking(conn, ranking_cfg(), sector_key=sector_key)
        persist_ranking(conn, payload)
        counts[f"ranking:{sector_key}"] = payload.get("counts", {}).get("ranked", 0)
        sleeve = build_subportfolio(conn, sleeve_cfg(), sector_key=sector_key)
        persist_subportfolio(conn, sleeve)
        counts[f"sleeve:{sector_key}"] = len(sleeve.get("holdings") or [])
    master = build_master(conn, master_cfg())
    persist_master(conn, master)
    counts["master_holdings"] = len(master.get("holdings") or [])
    counts["master_cash_weight"] = master.get("cash_weight")
    return counts


STEPS = (
    ("prices", _step_prices),
    ("trials_signals", _step_trials_signals),
    ("fundamentals_valuation", _step_fundamentals),
    ("regime", _step_regime),
    ("rankings_sleeves_master", _step_rankings_sleeves_master),
)


def _execute(force: bool) -> dict[str, Any]:
    """The pipeline body; caller must hold the running slot via _begin()."""
    result: dict[str, Any] = {"forced": force}
    conn = db.connect()
    try:
        with record_run(conn, source="autonomous_refresh", dataset="pipeline",
                        params={"force": force}) as handle:
            for name, fn in STEPS:
                with _LOCK:
                    _STATE["step"] = name
                log.info("auto-refresh step: %s", name)
                result[name] = fn(conn)
                conn.commit()
            handle.note(**{k: v for k, v in result.items() if k != "forced"})
    except Exception as exc:  # surface in status, never crash the server
        log.exception("auto-refresh failed")
        _finish(result, error=f"{type(exc).__name__}: {exc}")
        raise
    else:
        _finish(result)
        return result
    finally:
        conn.close()


def run_pipeline(*, force: bool = False) -> dict[str, Any]:
    """Run the full chain synchronously (CLI / tests)."""
    if not _begin():
        return {**_state_snapshot(), "status": "already running"}
    return _execute(force)


def maybe_start_auto_refresh(*, force: bool = False) -> bool:
    """Start the pipeline in a thread if due (or forced). Returns True if started."""
    if os.environ.get("II_AUTOREFRESH", "1") == "0" and not force:
        return False
    if not force:
        conn = db.connect()
        try:
            if not status(conn)["needs_refresh"]:
                return False
        finally:
            conn.close()
    if not _begin():
        return False

    def _target() -> None:
        # Errors are already recorded in _STATE["error"]; never crash the server.
        with contextlib.suppress(Exception):
            _execute(force)

    threading.Thread(target=_target, name="ii-auto-refresh", daemon=True).start()
    return True
