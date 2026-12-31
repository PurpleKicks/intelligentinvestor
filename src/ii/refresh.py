"""Autonomous decision refresh (run whenever the app is opened).

The API is read-only at request time; this module is the one sanctioned
writer pipeline. On backend startup (see api.py lifespan/startup hook) it
checks staleness and, if due, runs the full decision chain in a background
thread so the first page the user sees is never blocked:

    prices -> trials+signals (weekly) -> macro (4d) -> SEC filings (45d) ->
    graph (weekly) -> fundamentals/valuation -> regime ->
    per-sector ranking+sleeve -> master

Freshness contract: opening the app after any gap re-runs every due link
in the chain — no CLI babysitting required. Each external source is
due-gated inside its step (prices 2d, signals/trials 7d, SEC filings 45d
per-filer via submissions check) and a successful run today suppresses
same-day retries.

Storage hygiene: ingests are idempotent/upsert-based, and the raw zone
is content-addressed — identical payloads are stored exactly once
regardless of ingest date (rawstore.write_raw), unchanged CT.gov studies
are skipped before any write, and SEC companyfacts are re-downloaded
only when submissions show a newer filing. Snapshot tables grow by
design (one dated row-set per run), bounded by run cadence.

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


def signals_due(
    overlay_checked: date | None, today: date, *, attempted_today: bool = False
) -> bool:
    """True when the generated signal overlay is >=7 days old (weekly cadence)."""
    if attempted_today:
        return False
    if overlay_checked is None:
        return True
    return (today - overlay_checked).days >= 7


def macro_due(
    latest_obs: date | None,
    today: date,
    *,
    attempted_today: bool = False,
    max_age_days: int = 4,
) -> bool:
    """True when the newest FRED observation is >4 days old (covers
    weekends/holidays for daily series without re-pulling every open)."""
    if attempted_today:
        return False
    if latest_obs is None:
        return True
    return (today - latest_obs).days > max_age_days


def graph_due(
    latest_chain_computed: date | None,
    today: date,
    *,
    attempted_today: bool = False,
    max_age_days: int = 7,
) -> bool:
    """True when chokepoint scores / chain summaries are >=7 days old.

    Graph scores change when new filings surface supply-chain facts or when
    chain templates are edited. Weekly cadence keeps them current without
    recomputing all 30+ anchors on every open.
    """
    if attempted_today:
        return False
    if latest_chain_computed is None:
        return True
    return (today - latest_chain_computed).days >= max_age_days


def filing_signals_due(
    registry_mtime: date | None, today: date, *, attempted_today: bool = False
) -> bool:
    """True when the filing-signals registry (backlog/ROE/PV-10/NOI/cover
    shares harvested from 10-K text) is >=30 days old. 10-Ks change annually,
    so monthly cadence suffices; inside the step only tickers whose latest
    10-K is newer than their registry entry are actually re-downloaded."""
    if attempted_today:
        return False
    if registry_mtime is None:
        return True
    return (today - registry_mtime).days >= 30


def sec_filings_due(
    latest_filed_at: date | None,
    today: date,
    *,
    attempted_today: bool = False,
    max_age_days: int = 45,
) -> bool:
    """True when the newest stored filing is >45 days old (quarterly
    filers) — the SEC step then re-checks submissions for every ticker
    and only re-downloads facts for filers with newer filings."""
    if attempted_today:
        return False
    if latest_filed_at is None:
        return True
    return (today - latest_filed_at).days > max_age_days


def snapshot_dates(conn) -> dict[str, Any]:
    """Latest available dates across the decision chain."""

    def _max(table: str, extra: str = "") -> Any:
        row = db.fetch_one(conn, f"select max(as_of) as a from {table} {extra}")
        return _as_date(row["a"]) if row else None

    price_row = db.fetch_one(conn, "select max(date) as d from prices_daily")
    filing_row = db.fetch_one(conn, "select max(filed_at) as d from filing")
    macro_row = db.fetch_one(conn, "select max(observation_date) as d from macro_series")
    graph_row = db.fetch_one(conn, "select max(computed_at) as d from graph_chain_summary")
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
        "latest_filing_filed_at": _as_date(filing_row["d"]) if filing_row else None,
        "latest_macro_date": _as_date(macro_row["d"]) if macro_row else None,
        "latest_graph_computed": _as_date(graph_row["d"]) if graph_row else None,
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
    from .signals import overlay_checked_date

    sig_checked = overlay_checked_date()
    due_signals = signals_due(sig_checked, today, attempted_today=attempted_today)
    due_sec = sec_filings_due(
        dates.get("latest_filing_filed_at"), today, attempted_today=attempted_today
    )
    due_macro = macro_due(
        dates.get("latest_macro_date"), today, attempted_today=attempted_today
    )
    due_graph = graph_due(
        dates.get("latest_graph_computed"), today, attempted_today=attempted_today
    )
    from .extract.filing_signals import registry_path as _fs_registry_path

    _fs_path = _fs_registry_path()
    _fs_mtime = (
        date.fromtimestamp(_fs_path.stat().st_mtime) if _fs_path.exists() else None
    )
    due_filing_signals = filing_signals_due(
        _fs_mtime, today, attempted_today=attempted_today
    )
    state = _state_snapshot()
    return {
        **{k: (v.isoformat() if isinstance(v, date) else v) for k, v in dates.items()},
        "signal_overlay_checked": sig_checked.isoformat() if sig_checked else None,
        "needs_refresh": due_prices or due_pipeline or due_signals or due_sec or due_macro or due_graph or due_filing_signals,
        "prices_due": due_prices,
        "pipeline_due": due_pipeline,
        "signals_due": due_signals,
        "sec_filings_due": due_sec,
        "macro_due": due_macro,
        "graph_due": due_graph,
        "filing_signals_due": due_filing_signals,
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


def _step_macro(conn) -> dict[str, Any]:
    """FRED macro series refresh (regime features + DEXUSEU for IFRS
    conversion). Small CSV payloads, content-deduped in the raw zone,
    upserted by (series, date) — runs only when observations are stale."""
    from datetime import date as _date

    from .http import HttpClient
    from .ingest import fred as fred_ingest

    row = db.fetch_one(conn, "select max(observation_date) as d from macro_series")
    latest = _as_date(row["d"]) if row else None
    if not macro_due(latest, _date.today()):
        return {"skipped": "macro fresh (<4d)"}
    cfg = fred_ingest.load_series_config()
    series_ids = sorted((cfg.get("series") or {}).keys())
    with (
        HttpClient() as client,
        record_run(
            conn, source="fred", dataset="macro_auto_refresh",
            params={"series": series_ids},
        ) as handle,
    ):
        results = fred_ingest.ingest_many(conn, client, series_ids, handle=handle)
    return {"series": results}


def _step_sec_filings(conn) -> dict[str, Any]:
    """SEC submissions/facts refresh for the covered universe (45d gate).

    Per-ticker submissions are always re-checked (small); the large
    companyfacts payload is re-downloaded only for filers with a newer
    filing than the DB holds (see ingest.sec.facts_needed), and raw
    payloads dedupe by content hash — so the weekly/quarterly cadence
    cannot duplicate storage for unchanged filers.
    """
    from datetime import date as _date

    from .http import HttpClient
    from .ingest import sec as sec_ingest

    row = db.fetch_one(conn, "select max(filed_at) as d from filing")
    latest = _as_date(row["d"]) if row else None
    if not sec_filings_due(latest, _date.today()):
        return {"skipped": "filings fresh (<45d)"}
    tickers = sorted(
        {
            str(r["ticker"]).upper()
            for r in db.fetch_all(
                conn,
                "select distinct ticker from company "
                "where ticker is not null and cik is not null",
            )
            if r.get("ticker")
        }
    )
    ok = 0
    failed: list[str] = []
    facts_fetched = 0
    with (
        HttpClient() as client,
        record_run(
            conn, source="sec", dataset="company_batch_auto_refresh",
            params={"tickers": len(tickers)},
        ) as handle,
    ):
        ticker_map = sec_ingest.fetch_ticker_map(conn, client, handle=handle)
        for ticker in tickers:
            try:
                summary = sec_ingest.ingest_company(
                    conn, client, ticker, ticker_map=ticker_map, handle=handle
                )
                if not summary.get("facts_skipped"):
                    facts_fetched += 1
                ok += 1
            except Exception as exc:  # one filer must not abort the chain
                conn.rollback()
                failed.append(f"{ticker}: {exc}")
        handle.add_rows(ok)
        handle.note(companies=ok, failed=len(failed), facts_fetched=facts_fetched)
    return {"companies": ok, "failed": len(failed), "facts_fetched": facts_fetched,
            "failures": failed[:5]}


def _step_graph(conn) -> dict[str, Any]:
    """Supply-chain graph refresh (weekly due-gated): re-seed hand-authored
    chain templates (idempotent upserts — picks up template edits), recompute
    chokepoint scores for every anchor, then positions/exposure are rebuilt
    downstream in the fundamentals step on fresh scores.

    Before this step existed, graph_chokepoint/graph_chain_summary were only
    recomputed by interactive `ii graph compute` runs and went stale for
    weeks while exposure rows kept being rebuilt on old scores. Fail-soft
    per chain/anchor: one bad template must not abort the chain.
    """
    from datetime import date as _date

    from .graph import compute as graph_compute
    from .graph import seed as graph_seed

    row = db.fetch_one(conn, "select max(computed_at) as d from graph_chain_summary")
    latest = _as_date(row["d"]) if row else None
    if not graph_due(latest, _date.today()):
        return {"skipped": "graph fresh (<7d)"}

    result: dict[str, Any] = {"seeded_chains": 0, "seed_failed": [], "anchors": 0,
                              "anchors_failed": []}
    for name in graph_seed.list_chains():
        try:
            doc = graph_seed.load_seed(f"{name}.yaml")
            graph_seed.ingest_chain(conn, doc)
            result["seeded_chains"] += 1
        except Exception as exc:
            conn.rollback()
            result["seed_failed"].append(f"{name}: {exc}")
    try:
        suppliers_path = graph_seed.get_settings().config_dir / "graph" / "suppliers.yaml"
        if suppliers_path.exists():
            import yaml as _yaml

            graph_seed.load_suppliers(conn, _yaml.safe_load(suppliers_path.read_text()))
    except Exception as exc:
        conn.rollback()
        result["suppliers_error"] = f"{type(exc).__name__}: {exc}"

    # Automated extraction for unmapped healthcare companies (weekly,
    # rotating batches of 12 by week-seeded order): the same deterministic
    # extractors that built the graph initially (SEC filing text, openFDA
    # labels, USGS commodities) — deliberately NO LLM in the unattended
    # path (local-model extraction was tested and rejected: empty/invalid
    # output on real filing text; see docs/23). Hypothesis edges produced
    # here flow into promotion below. Expansion state persists, so
    # processed nodes are not redone.
    try:
        from datetime import date as _d2

        from .extract import engine as extract_engine

        week_key = _d2.today().strftime("%Y-W%V")
        roots = [
            f"company:{r['ticker']}"
            for r in db.fetch_all(
                conn,
                """
                select c.ticker
                  from company c
                  join graph_company_exposure e using(company_id)
                 where c.sector_key = 'health_care' and not e.qualified
                 order by md5(c.ticker || %s)
                 limit 12
                """,
                (week_key,),
            )
        ]
        if roots:
            result["extract"] = extract_engine.run(
                conn,
                roots,
                extractors=["sec", "openfda", "usgs"],
                max_depth=2,
                max_nodes=80,
            )
    except Exception as exc:
        conn.rollback()
        result["extract_error"] = f"{type(exc).__name__}: {exc}"

    # Promote shared, attachable SEC hypothesis edges to published edges
    # (evidence-fed graph growth; weekly idempotent). New-chain candidates
    # stay human-selected by design (discover.py).
    try:
        from .graph import discover as graph_discover

        result["promotion"] = graph_discover.promote_attachable(conn)
    except Exception as exc:
        conn.rollback()
        result["promotion_error"] = f"{type(exc).__name__}: {exc}"

    anchors = [
        r["node_id"]
        for r in db.fetch_all(
            conn,
            """
            select node_id from graph_nodes
             where active
               and (node_type = 'anchor_demand'
                    or (node_type = 'platform' and properties->>'root' = 'true'))
             order by node_id
            """,
        )
    ]
    for anchor in anchors:
        try:
            vrow = db.fetch_one(
                conn,
                "select chain_version from graph_chain where anchor_node = %s "
                "order by chain_version desc limit 1",
                (anchor,),
            )
            version = str(vrow["chain_version"]) if vrow else "1.0.0"
            graph_compute.compute_chain(conn, anchor, version, max_depth=6)
            result["anchors"] += 1
        except Exception as exc:
            conn.rollback()
            result["anchors_failed"].append(f"{anchor}: {exc}")
    return result


def _step_filing_signals(conn) -> dict[str, Any]:
    """Filing-text signals + price deck (30d due-gated).

    Re-harvests only watchlist tickers whose latest 10-K in the filing index
    is newer than their registry entry (unchanged filings cost zero downloads
    beyond the index check; harvested raw text is content-deduped), then
    recomputes the D2 deck registry from stored FRED observations (no network).
    Runs before fundamentals_valuation so fresh signals land in the same pass.
    """
    from datetime import date as _date

    from .extract.filing_signals import (
        DEFAULT_WATCHLIST,
        harvest_tickers,
        load_registry,
        registry_path,
    )
    from .http import HttpClient

    path = registry_path()
    mtime = date.fromtimestamp(path.stat().st_mtime) if path.exists() else None
    if not filing_signals_due(mtime, _date.today()):
        return {"skipped": "filing signals fresh (<30d)"}
    registry = load_registry() or {}
    companies = registry.get("companies") or {}
    need: list[str] = []
    for ticker in DEFAULT_WATCHLIST:
        row = db.fetch_one(
            conn, "select cik from company where ticker = %s", (ticker,)
        )
        if not row:
            continue
        latest = db.fetch_one(
            conn,
            "select max(filed_at) as d from filing where cik = %s and form like '10-K%%'",
            (row["cik"],),
        )
        latest_filed = _as_date(latest["d"]) if latest else None
        entry = companies.get(ticker) or {}
        entry_date = _as_date(entry.get("as_of")) if entry.get("as_of") else None
        if latest_filed is None:
            continue
        if entry_date is None or latest_filed > entry_date:
            need.append(ticker)
    harvested = 0
    if need:
        with HttpClient() as client:
            result = harvest_tickers(conn, client, need)
        harvested = len(result.get("harvested") or {})
    else:
        # Rewrite the registry (preserving entries) to refresh its mtime/as_of
        # so the due-gate does not re-run the index scan on every open.
        with HttpClient() as client:
            harvest_tickers(conn, client, [])
    from . import deck as deck_mod

    deck_result = deck_mod.write_registry(conn)
    return {
        "harvested": harvested,
        "deck_current": deck_result.get("current"),
        "deck_stationary": (deck_result.get("weights") or {}).get("stationary"),
    }


def _step_fundamentals(conn) -> dict[str, Any]:
    from . import universe as universe_mod

    universe_mod.reclassify_sector_archetypes(conn)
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
    ("macro", _step_macro),
    ("sec_filings", _step_sec_filings),
    ("graph", _step_graph),
    ("filing_signals", _step_filing_signals),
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
