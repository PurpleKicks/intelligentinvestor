from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from . import __version__, db, fundamentals, peers, sectors, valuation
from .config import get_settings
from .extract import engine as extract_engine
from .extract import report as extract_report
from .graph import compute as graph_compute
from .graph import landscape as graph_landscape
from .graph import seed as graph_seed
from .http import HttpClient, HttpError
from .ingest import fred, prices, sec
from .logging import setup_logging
from .regime import features as regime_features
from .regime import hmm as regime_hmm
from .regime import publish as regime_publish
from .run import record_run
from .universe import (
    load_universe_config,
    read_seed_csv,
    report,
    resolve,
    upsert_seed,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------- output helpers


def _print_table(rows: list[dict[str, Any]], columns: list[str]) -> None:
    if not rows:
        print("  (none)")
        return
    widths = {
        column: max(len(column), *(len(str(row.get(column, ""))) for row in rows))
        for column in columns
    }
    header = "  ".join(column.ljust(widths[column]) for column in columns)
    print("  " + header)
    print("  " + "  ".join("-" * widths[column] for column in columns))
    for row in rows:
        print(
            "  " + "  ".join(str(row.get(column, "")).ljust(widths[column]) for column in columns)
        )


def _print_counts(label: str, counts: dict[str, Any]) -> None:
    print(f"\n{label}")
    for key, value in counts.items():
        print(f"  {key:16s} {value}")


# ---------------------------------------------------------------- commands


def cmd_db_migrate(_: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        applied = db.migrate(conn)
    finally:
        conn.close()
    if applied:
        print(f"applied: {', '.join(applied)}")
    else:
        print("database is up to date")
    return 0


def cmd_db_reset(args: argparse.Namespace) -> int:
    if not args.yes:
        print("refusing to drop the schema without --yes", file=sys.stderr)
        return 2
    conn = db.connect()
    try:
        db.reset_database(conn)
    finally:
        conn.close()
    print("database reset and migrated")
    return 0



def cmd_universe_expand(args: argparse.Namespace) -> int:
    from .universe import expand_sector_universe

    conn = db.connect()
    try:
        stats = expand_sector_universe(conn, per_sector=args.per_sector)
    finally:
        conn.close()
    print(f"universe expand: {stats['created']} companies created (top {stats['per_sector']}/sector)")
    for sector, count in sorted(stats["by_sector"].items()):
        print(f"  {sector}: {count}")
    return 0


def cmd_universe_classify(args: argparse.Namespace) -> int:
    from .universe import reclassify_sector_archetypes

    conn = db.connect()
    try:
        stats = reclassify_sector_archetypes(conn)
    finally:
        conn.close()
    print(f"universe classify: {stats['reclassified']} reclassified of {stats['companies']} non-healthcare companies")
    return 0


def cmd_universe_load(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    path = Path(args.file) if args.file else settings.seed_csv
    if not path.exists():
        print(f"seed file not found: {path}", file=sys.stderr)
        return 2

    snapshot_override = date.fromisoformat(args.snapshot_date) if args.snapshot_date else None
    snapshot_at, rows = read_seed_csv(path, snapshot_date=snapshot_override)
    config = load_universe_config()
    print(f"seed: {len(rows)} rows, snapshot {snapshot_at.isoformat()}")

    conn = db.connect()
    try:
        with (
            HttpClient() as client,
            record_run(
                conn,
                source="universe",
                dataset="seed",
                params={"file": path.name, "snapshot_at": snapshot_at.isoformat()},
            ) as handle,
        ):
            seeded = upsert_seed(conn, snapshot_at, rows)
            handle.add_rows(seeded)
            ticker_map = sec.fetch_ticker_map(conn, client, handle=handle)
            counts = resolve(conn, snapshot_at, ticker_map, config)
            handle.add_rows(counts["rows"])
            handle.note(seed_rows=seeded, **counts)
    finally:
        conn.close()

    _print_counts("universe load", counts)
    return 0


def cmd_universe_report(_: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        data = report(conn)
    finally:
        conn.close()
    _print_counts("universe summary", data["summary"])
    print("\nby role")
    _print_table(data["roles"], ["vertical_role", "n"])
    print("\nby archetype (in vertical)")
    _print_table(data["archetypes"], ["archetype_hint", "n"])
    print("\nunmapped in-vertical names")
    _print_table(
        [
            {
                "ticker": row["ticker"],
                "company": (row["company_name"] or "")[:42],
                "sector": row["tradingview_sector"],
            }
            for row in data["unmapped"]
        ],
        ["ticker", "company", "sector"],
    )
    return 0


def _ingest_tickers(tickers: list[str], *, label: str, max_filings: int | None) -> int:
    conn = db.connect()
    summaries: list[dict[str, Any]] = []
    try:
        with (
            HttpClient() as client,
            record_run(
                conn,
                source="sec",
                dataset="company_batch",
                params={"tickers": tickers, "label": label},
            ) as handle,
        ):
            ticker_map = sec.fetch_ticker_map(conn, client, handle=handle)
            for ticker in tickers:
                try:
                    summaries.append(
                        sec.ingest_company(
                            conn,
                            client,
                            ticker,
                            ticker_map=ticker_map,
                            handle=handle,
                            max_filings=max_filings,
                        )
                    )
                except (HttpError, sec.UnknownTicker) as exc:
                    log.error("sec %s failed: %s", ticker, exc)
                    db.incident(
                        conn,
                        code="sec_company_failed",
                        detail=f"{ticker}: {exc}",
                        severity="error",
                        source="sec",
                        run_id=handle.run_id,
                    )
                    conn.commit()
                    summaries.append({"ticker": ticker, "error": str(exc)})
            handle.add_rows(len(summaries))
            handle.note(companies=len(summaries))
    finally:
        conn.close()

    print(f"\nSEC ingest ({label})")
    _print_table(
        [
            {
                "ticker": row.get("ticker", ""),
                "cik": row.get("cik", ""),
                "filings": row.get("filings", 0),
                "facts": row.get("facts", 0),
                "error": (row.get("error") or "")[:48],
            }
            for row in summaries
        ],
        ["ticker", "cik", "filings", "facts", "error"],
    )
    return 0 if all("error" not in row for row in summaries) else 1


def cmd_ingest_sec(args: argparse.Namespace) -> int:
    return _ingest_tickers(
        [ticker.upper() for ticker in args.tickers],
        label="explicit list",
        max_filings=args.max_filings,
    )


def cmd_ingest_healthcare(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        rows = db.fetch_all(
            conn,
            """
            select s.ticker
              from universe_mapping m
              join universe_seed s using (seed_id)
             where m.in_vertical and m.cik is not null
             order by s.market_cap_usd desc nulls last
             limit %s
            """,
            (args.limit,),
        )
    finally:
        conn.close()
    tickers = [row["ticker"] for row in rows]
    if not tickers:
        print("no in-vertical names in the database; run 'ii universe load' first", file=sys.stderr)
        return 2
    return _ingest_tickers(
        tickers, label=f"top {len(tickers)} healthcare", max_filings=args.max_filings
    )


def cmd_ingest_fred(args: argparse.Namespace) -> int:
    config = fred.load_series_config()
    available = list(config["series"])
    series_ids = args.series or available
    unknown = [series_id for series_id in series_ids if series_id not in available]
    if unknown:
        print(
            f"unknown series: {', '.join(unknown)}; known: {', '.join(available)}", file=sys.stderr
        )
        return 2

    conn = db.connect()
    try:
        with (
            HttpClient() as client,
            record_run(
                conn,
                source="fred",
                dataset="macro",
                params={"series": series_ids},
            ) as handle,
        ):
            results = fred.ingest_many(conn, client, series_ids, handle=handle)
            handle.note(results=results)
    finally:
        conn.close()

    print("\nFRED ingest")
    _print_table(
        [{"series": key, "observations": value} for key, value in results.items()],
        ["series", "observations"],
    )
    return 0 if all(value >= 0 for value in results.values()) else 1


def cmd_prices_ingest(args: argparse.Namespace) -> int:
    config = prices.load_price_config()
    conn = db.connect()
    try:
        if args.companies:
            rows = db.fetch_all(
                conn,
                """
                select c.ticker, max(s.market_cap_usd) as market_cap_usd
                  from company c
                  join universe_mapping u on u.cik = c.cik
                  left join universe_seed s on s.seed_id = u.seed_id
                 where (u.in_vertical or c.sector_key is not null) and c.ticker is not null
                 group by c.ticker
                 order by market_cap_usd desc nulls last, c.ticker
                 limit %s
                """,
                (args.limit,),
            )
            symbols = [row["ticker"].upper() for row in rows]
        else:
            symbols = [s.upper() for s in (args.symbols or list(config["symbols"]))]
            unknown = [s for s in symbols if s not in config["symbols"]]
            if unknown:
                print(f"unknown symbols: {', '.join(unknown)}", file=sys.stderr)
                return 2

        with record_run(
            conn,
            source="yfinance",
            dataset="prices",
            params={"symbols": symbols, "companies": bool(args.companies)},
        ) as handle:
            results = prices.ingest_symbols(conn, symbols, handle=handle)
            handle.note(symbols=len(results))
    finally:
        conn.close()

    print("\nprice ingest")
    _print_table(results, ["symbol", "rows", "actions", "start", "end"])
    return 0


def cmd_fundamentals_normalize(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        with record_run(
            conn,
            source="fundamentals",
            dataset="normalize",
            params={"tickers": args.tickers, "as_of": args.as_of},
        ) as handle:
            ciks = None
            if args.tickers:
                rows = db.fetch_all(
                    conn,
                    "select cik from company where ticker = any(%s)",
                    ([ticker.upper() for ticker in args.tickers],),
                )
                ciks = [row["cik"] for row in rows]
                if not ciks:
                    print("no matching companies", file=sys.stderr)
                    return 2
            stats = fundamentals.normalize(conn, ciks=ciks)
            handle.add_rows(stats["rows"])
            handle.note(**stats)
    finally:
        conn.close()

    print("\nfundamentals normalize")
    _print_counts(
        "summary",
        {"companies": stats["companies"], "facts_scanned": stats["facts_scanned"], "rows": stats["rows"]},
    )
    _print_table(
        [{"metric": key, "rows": value} for key, value in stats["by_metric"].items()],
        ["metric", "rows"],
    )
    return 0


def cmd_fundamentals_peers(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        stats = peers.build(conn, as_of=date.fromisoformat(args.as_of) if args.as_of else None)
    finally:
        conn.close()
    print("\npeer sets")
    _print_counts("summary", {"companies": stats["companies"], "members": stats["members"]})
    _print_table(
        [{"method": key, "companies": value} for key, value in stats["methods"].items()],
        ["method", "companies"],
    )
    return 0


def cmd_fundamentals_value(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        stats = valuation.build(
            conn, as_of=date.fromisoformat(args.as_of) if args.as_of else None
        )
    finally:
        conn.close()
    print("\nvaluation preview")
    _print_counts(
        "summary",
        {
            "companies": stats["companies"],
            "evaluated": stats["evaluated"],
            "with_fair_value": stats["with_fair_value"],
        },
    )
    return 0


def cmd_fundamentals_explain(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        rows = [valuation.explain(conn, ticker) for ticker in args.tickers]
    finally:
        conn.close()

    def fmt(value: Any, digits: int = 2, suffix: str = "") -> str:
        if value is None:
            return "—"
        number = float(value)
        if suffix == "$":
            abs_value = abs(number)
            if abs_value >= 1e12:
                return f"${number / 1e12:,.{digits}f}T"
            if abs_value >= 1e9:
                return f"${number / 1e9:,.{digits}f}B"
            if abs_value >= 1e6:
                return f"${number / 1e6:,.{digits}f}M"
            return f"${number:,.{digits}f}"
        return f"{number:,.{digits}f}{suffix}"

    for row in rows:
        metrics = row.get("metrics") or {}
        inputs = metrics.get("inputs") or {}
        print(f"\n{row['ticker']} — {row['name']} ({row.get('archetype')})")
        print(f"  status: {metrics.get('valuation_status')}")
        print(f"  note:   {metrics.get('valuation_note')}")
        _print_counts(
            "inputs",
            {
                "price": fmt(inputs.get("price"), 2, "$"),
                "price date": inputs.get("price_date") or "—",
                "shares": fmt(inputs.get("shares"), 0),
                "market cap": fmt(inputs.get("market_cap"), 2, "$"),
                "enterprise value": fmt(inputs.get("enterprise_value"), 2, "$"),
                "debt": fmt(inputs.get("total_debt"), 2, "$"),
                "cash": fmt(inputs.get("cash"), 2, "$"),
                "revenue TTM": fmt(inputs.get("revenue_ttm"), 2, "$"),
                "net income TTM": fmt(inputs.get("net_income_ttm"), 2, "$"),
                "free cash flow TTM": fmt(inputs.get("fcf_ttm"), 2, "$"),
                "peer set": (
                    f"{metrics.get('peer_set_method')} "
                    f"({metrics.get('peer_set_count')} members)"
                ),
            },
        )

        peers = metrics.get("peer_members") or []
        print("\npeer observations")
        _print_table(
            [
                {
                    "ticker": peer.get("ticker") or "—",
                    "name": (peer.get("name") or "")[:28],
                    "market cap": fmt(peer.get("market_cap"), 2, "$"),
                    "EV/Sales": fmt(peer.get("ev_sales"), 3, "x"),
                    "P/E": fmt(peer.get("pe"), 2, "x"),
                    "FCF yield": (
                        f"{100 * float(peer['fcf_yield']):.2f}%"
                        if peer.get("fcf_yield") is not None
                        else "—"
                    ),
                    "included": ", ".join(
                        key for key, value in (peer.get("included") or {}).items() if value
                    )
                    or "—",
                }
                for peer in peers
            ],
            ["ticker", "name", "market cap", "EV/Sales", "P/E", "FCF yield", "included"],
        )

        print("\nmethods")
        _print_table(
            [
                {
                    "method": detail.get("label", method),
                    "status": "accepted" if detail.get("accepted") else "skipped",
                    "median": fmt(detail.get("median"), 3, "x"),
                    "peers": detail.get("peer_count", 0),
                    "value": fmt(detail.get("value"), 2, "$"),
                    "calculation": detail.get("calculation") or detail.get("reason") or "—",
                }
                for method, detail in (metrics.get("method_details") or {}).items()
            ],
            ["method", "status", "median", "peers", "value", "calculation"],
        )

        clinical = metrics.get("clinical")
        if clinical:
            _print_counts(
                "clinical stage",
                {
                    "cash": fmt(clinical.get("cash"), 2, "$"),
                    "annual burn": fmt(clinical.get("annual_burn"), 2, "$"),
                    "cash runway": fmt(clinical.get("cash_runway_years"), 2, "y"),
                    "revenue TTM": fmt(clinical.get("revenue_ttm"), 2, "$"),
                    "enterprise value": fmt(clinical.get("enterprise_value"), 2, "$"),
                    "EV/Sales": fmt(clinical.get("ev_sales"), 1, "x"),
                },
            )
            print(f"  {clinical.get('note')}")

        confidence = metrics.get("confidence_detail") or {}
        _print_counts(
            "result",
            {
                "fair low": fmt(row.get("fair_low"), 2, "$"),
                "fair mid": fmt(row.get("fair_mid"), 2, "$"),
                "fair high": fmt(row.get("fair_high"), 2, "$"),
                "upside": (
                    f"{100 * valuation.upside(row.get('price'), row.get('fair_mid')):.1f}%"
                    if valuation.upside(row.get("price"), row.get("fair_mid")) is not None
                    else "—"
                ),
                "confidence": (
                    f"{100 * float(row['confidence']):.0f}% ({confidence.get('formula')})"
                    if row.get("confidence") is not None
                    else "—"
                ),
            },
        )
    return 0


def cmd_fundamentals_verify(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        rows = fundamentals.verification(
            conn,
            tickers=[ticker.upper() for ticker in args.tickers] if args.tickers else None,
            as_of=date.fromisoformat(args.as_of) if args.as_of else None,
        )
    finally:
        conn.close()
    print(f"\nfundamentals verification ({len(rows)} rows)")
    _print_table(
        [
            {
                "ticker": row["ticker"],
                "metric": row["metric"],
                "value": row["value"],
                "period": row["period_end"],
                "type": row["period_type"],
                "form": row["form"],
                "filed": row["filed_at"],
                "tag": row["source_tag"],
            }
            for row in rows
        ],
        ["ticker", "metric", "value", "period", "type", "form", "filed", "tag"],
    )
    return 0


def cmd_fundamentals_report(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        report = fundamentals.coverage(
            conn, as_of=date.fromisoformat(args.as_of) if args.as_of else None
        )
    finally:
        conn.close()
    total = report["total"]
    print(f"\nPhase 2 coverage as of {report['as_of'] or 'latest'}")
    _print_counts(
        "total",
        {
            "companies": total["companies"],
            "fundamentals": total["fundamentals"],
            "3y facts": total["three_year_facts"],
            "prices": total["prices"],
            "peers": total["peers"],
            "valuation": total["valuation"],
        },
    )
    print("\nby archetype")
    _print_table(
        [
            {
                **row,
                "fundamentals_pct": f"{100 * row['fundamentals'] / row['companies']:.0f}%",
                "prices_pct": f"{100 * row['prices'] / row['companies']:.0f}%",
            }
            for row in report["by_archetype"]
        ],
        [
            "archetype",
            "companies",
            "fundamentals",
            "three_year_facts",
            "prices",
            "peers",
            "valuation",
            "fundamentals_pct",
            "prices_pct",
        ],
    )
    return 0


def cmd_fundamentals_build(args: argparse.Namespace) -> int:
    as_of = date.fromisoformat(args.as_of) if args.as_of else None
    conn = db.connect()
    try:
        with record_run(
            conn,
            source="fundamentals",
            dataset="build",
            params={"as_of": args.as_of},
        ) as handle:
            normalized = fundamentals.normalize(conn)
            peer_stats = peers.build(conn, as_of=as_of)
            sectors.build(conn)
            graph_landscape.build_positions(conn, as_of=as_of)
            exposure_stats = graph_landscape.build_exposure(conn)
            value_stats = valuation.build(conn, as_of=as_of)
            pruned = 0 if getattr(args, "no_prune", False) else fundamentals.prune_unreferenced_facts(conn)
            handle.add_rows(normalized["rows"] + value_stats["companies"])
            handle.note(
                normalized=normalized,
                peers=peer_stats,
                exposure=exposure_stats,
                valuation=value_stats,
                pruned_facts=pruned,
            )
    finally:
        conn.close()
    print(
        f"\nfundamentals: {normalized['companies']} companies, {normalized['rows']} normalized facts\n"
        f"peers: {peer_stats['companies']} sets, {peer_stats['members']} members\n"
        f"valuation: {value_stats['with_fair_value']}/{value_stats['companies']} with a fair value"
    )
    print(f"pruned unreferenced facts: {pruned}")
    return 0


def cmd_regime_run(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    config = regime_features.load_config()
    conn = db.connect()
    summary: list[dict[str, Any]] = []
    try:
        panel, coverage = regime_features.build_panel(conn, config)
        entities = args.entities or list(config["entities"])
        unknown = [entity for entity in entities if entity not in config["entities"]]
        if unknown:
            print(f"unknown entities: {', '.join(unknown)}", file=sys.stderr)
            return 2

        with record_run(
            conn,
            source="regime",
            dataset="snapshot",
            params={"entities": entities, "model_version": regime_publish.model_version(config)},
        ) as handle:
            for entity in entities:
                frame, state_features, crash_features, symbol = regime_features.entity_frame(
                    panel, config, entity
                )
                entity_config = config["entities"][entity]
                metrics: dict[str, Any] = {}
                result = None
                if not args.no_walk_forward:
                    result, metrics = regime_hmm.walk_forward(
                        frame,
                        state_features,
                        config,
                        crash_features=crash_features,
                    )
                    regime_publish.write_artefacts(result, metrics, entity)

                fit, predictions = regime_hmm.latest_snapshot(
                    frame,
                    state_features,
                    config,
                    crash_features=crash_features,
                )
                latest = predictions.iloc[-1]
                as_of = latest.name.date()
                if fit.crash_importance:
                    metrics["crash_feature_importance"] = fit.crash_importance

                # Persist the explanation, not just the state. The transition matrix
                # is the fitted HMM; the empirical table is what actually happened in
                # the walk-forward history. Both are shown and labelled separately.
                transition = regime_hmm.named_transition(fit)
                metrics["transition_matrix"] = transition
                metrics["expected_duration_weeks"] = regime_hmm.expected_durations(transition)
                metrics["empirical_transitions"] = (
                    regime_hmm.empirical_transitions(result) if result is not None else None
                )
                metrics["state_definitions"] = config.get("state_definitions") or {}
                metrics["level"] = entity_config.get("level", "market")
                metrics["level_label"] = (config.get("levels") or {}).get(
                    entity_config.get("level", "market")
                )
                metrics["parent"] = entity_config.get("parent")
                metrics["sector_key"] = entity_config.get("sector_key")
                if not metrics["sector_key"] and entity_config.get("parent"):
                    parent = config["entities"].get(entity_config["parent"], {})
                    metrics["sector_key"] = parent.get("sector_key")
                metrics["label"] = entity_config.get("label")
                metrics["price_symbol"] = symbol

                driver_details = []
                latest_row = frame.loc[latest.name]
                feature_meta = config.get("features") or {}
                for driver in latest["drivers"]:
                    feature = driver["feature"]
                    meta = feature_meta.get(feature) or {}
                    raw = latest_row.get(feature)
                    driver_details.append(
                        {
                            **driver,
                            "value": None if pd.isna(raw) else round(float(raw), 4),
                            "purpose": meta.get("purpose"),
                            "source": meta.get("source"),
                        }
                    )
                metrics["drivers_detail"] = driver_details
                metrics["crash_model_note"] = (
                    "crash_prob is a separate forward-crash overlay calibrated on "
                    "stress features; it is not the HMM crashing-state probability."
                )

                regime_publish.save_snapshot(
                    conn,
                    entity=entity,
                    as_of=as_of,
                    row=latest,
                    version=regime_publish.model_version(config),
                    metrics=metrics,
                )
                handle.add_rows(1)
                summary.append(
                    {
                        "entity": entity,
                        "symbol": symbol,
                        "as_of": as_of.isoformat(),
                        "state": latest["state"],
                        "p_grow": round(float(latest["growing"]), 3),
                        "p_flat": round(float(latest["flat"]), 3),
                        "p_crash": round(float(latest["crashing"]), 3),
                        "crash_prob": round(float(latest["crash_prob"]), 3),
                        "oos_auc": (metrics.get("model") or {}).get("auc", ""),
                        "oos_brier": (metrics.get("model") or {}).get("brier", ""),
                        "drivers": latest["drivers"],
                        "crash_importance": fit.crash_importance,
                    }
                )
            handle.note(entities=entities, weeks=coverage["weeks"])
        conn.commit()
    finally:
        conn.close()

    print("\nregime snapshot")
    _print_table(
        [
            {
                key: row[key]
                for key in (
                    "entity",
                    "as_of",
                    "state",
                    "p_grow",
                    "p_flat",
                    "p_crash",
                    "crash_prob",
                    "oos_auc",
                    "oos_brier",
                )
            }
            for row in summary
        ],
        [
            "entity",
            "as_of",
            "state",
            "p_grow",
            "p_flat",
            "p_crash",
            "crash_prob",
            "oos_auc",
            "oos_brier",
        ],
    )
    for row in summary:
        print(f"\n{row['entity']} state drivers ({row['state']})")
        _print_table(row["drivers"], ["feature", "z", "contribution"])
        if row.get("crash_importance"):
            ranked = sorted(
                row["crash_importance"].items(), key=lambda item: abs(item[1]), reverse=True
            )
            print(f"\n{row['entity']} crash-model importance (permutation, ROC-AUC drop)")
            _print_table(
                [{"feature": name, "importance": value} for name, value in ranked],
                ["feature", "importance"],
            )
    return 0


def cmd_regime_report(args: argparse.Namespace) -> int:
    config = regime_features.load_config()
    entities = args.entities or list(config["entities"])
    conn = db.connect()
    try:
        latest = [regime_publish.latest_snapshot(conn, entity) for entity in entities]
    finally:
        conn.close()
    latest = [row for row in latest if row]
    if not latest:
        print("no regime snapshots; run 'ii regime run' first", file=sys.stderr)
        return 2

    print("\nlatest regime")
    _print_table(
        [
            {
                "entity": row["entity"],
                "as_of": str(row["as_of"]),
                "state": row["state"],
                "p_grow": round(float(row["prob_growing"]), 3),
                "p_flat": round(float(row["prob_flat"]), 3),
                "p_crash": round(float(row["prob_crashing"]), 3),
                "crash_prob": round(float(row["crash_prob"]), 3),
            }
            for row in latest
        ],
        ["entity", "as_of", "state", "p_grow", "p_flat", "p_crash", "crash_prob"],
    )
    for row in latest:
        stress = (row["metrics"] or {}).get("stress") or {}
        if stress:
            print(f"\n{row['entity']} stress windows")
            _print_table(
                [{"window": key, **value} for key, value in stress.items()],
                ["window", "weeks", "mean_crash_prob", "max_crash_prob", "share_crashing"],
            )
    return 0


def cmd_sectors_build(_: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        stats = sectors.build(conn)
        rows = sectors.list_sectors(conn)
    finally:
        conn.close()
    print(
        f"\nsectors: {stats['sectors']} canonical, "
        f"{stats['mapped']}/{stats['companies']} companies mapped"
    )
    if stats["unmapped"]:
        print(f"unmapped: {', '.join(stats['unmapped'])}", file=sys.stderr)
    _print_table(
        [
            {
                "sector": row["sector_key"],
                "label": row["label"],
                "active": row["is_active"],
                "companies": row["companies"],
                "vertical": row["vertical_companies"],
            }
            for row in rows
        ],
        ["sector", "label", "active", "companies", "vertical"],
    )
    return 0


def cmd_graph_exposure(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        positions = graph_landscape.build_positions(conn)
        stats = graph_landscape.build_exposure(
            conn,
            chokepoint_threshold=args.chokepoint_threshold,
            dependency_threshold=args.dependency_threshold,
        )
    finally:
        conn.close()
    print(
        f"\ngraph exposure: {stats['qualified']}/{stats['companies']} qualified "
        f"(chokepoint >= {stats['thresholds']['chokepoint']} or "
        f"dependency >= {stats['thresholds']['dependency']})"
    )
    print(f"company positions: {positions['positions']} rows")
    return 0


def cmd_graph_seed(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    chain_file = args.chain or "all"
    conn = db.connect()
    total = {"nodes": 0, "evidence": 0, "edges": 0}
    try:
        if chain_file == "all":
            chains = graph_seed.list_chains()
            if not chains:
                print("no chain templates found under config/graph/", file=sys.stderr)
                return 2
            for name in chains:
                doc = graph_seed.load_seed(f"{name}.yaml")
                counts = graph_seed.ingest_chain(conn, doc)
                for k in total:
                    total[k] += counts[k]
                print(
                    f"  {name}: {counts['nodes']} nodes, {counts['evidence']} evidence, {counts['edges']} edges"
                )
        else:
            doc = graph_seed.load_seed(chain_file)
            counts = graph_seed.ingest_chain(conn, doc)
            total = counts
    finally:
        conn.close()
    print(
        f"\ngraph seed: {total['nodes']} nodes, {total['evidence']} evidence, {total['edges']} edges"
    )
    return 0


def cmd_graph_compute(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    conn = db.connect()
    try:
        graph_landscape.build_positions(conn)
        if args.anchors:
            anchors = args.anchors
        else:
            # Unified graph: every anchor_demand node is an entry view into
            # the same graph. Discover them instead of hardcoding subdomains.
            anchors = [
                row["node_id"]
                for row in db.fetch_all(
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
        version = args.version
        for anchor in anchors:
            if not args.yes:
                print(f"compute chain for {anchor} (version {version})? [y/N] ", end="")
                if sys.stdin.readline().strip().lower() not in ("y", "yes"):
                    print("  skipped")
                    continue
            summary = graph_compute.compute_chain(conn, anchor, version, max_depth=args.depth)
            print(
                f"  {anchor}: {summary['node_count']} nodes, {summary['edge_count']} edges, "
                f"max depth {summary['max_depth']}, {len(summary['single_points'])} single points"
            )
    finally:
        conn.close()
    return 0


def cmd_graph_report(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        anchors = args.anchors
        if not anchors:
            rows = db.fetch_all(
                conn, "select distinct anchor_node from graph_chain_summary order by anchor_node"
            )
            anchors = [r["anchor_node"] for r in rows]
        for anchor in anchors:
            row = db.fetch_one(
                conn,
                """
                select anchor_node, chain_version, node_count, edge_count, max_depth,
                       top_chokepoints, single_points, countries, materials, coverage_pct, computed_at
                  from graph_chain_summary
                 where anchor_node = %s
                 order by computed_at desc
                 limit 1
                """,
                (anchor,),
            )
            if not row:
                print(f"\n{anchor}: no chain computed; run 'ii graph compute'")
                continue
            print(f"\n{anchor} ({row['chain_version']}) as of {row['computed_at'].date()}")
            print(
                f"  nodes={row['node_count']} edges={row['edge_count']} max_depth={row['max_depth']} coverage={row['coverage_pct']}%"
            )
            print(f"  countries: {', '.join(row['countries']) or '(none)'}")
            print(f"  materials: {', '.join(row['materials']) or '(none)'}")
            print("  top chokepoints:")
            for cp in row["top_chokepoints"][:5]:
                print(f"    - {cp['node']}: score={cp['score']} depth={cp['depth']}")
            if row["single_points"]:
                print("  single points of failure:")
                for sp in row["single_points"]:
                    print(f"    - {sp['node']} (score={sp['score']})")
    finally:
        conn.close()
    return 0


def cmd_oversubscription_build(args: argparse.Namespace) -> int:
    """Build the oversubscription scorecard for a sector (or one ticker)."""
    from .oversubscription import build_scores, company_detail

    conn = db.connect()
    try:
        if getattr(args, "ticker", None):
            detail = company_detail(conn, args.ticker)
            if not detail:
                print(f"no oversubscription detail for {args.ticker}")
                return 0
            print(
                f"\n{detail.ticker} · {detail.name} · score={detail.score} "
                f"band={detail.band or '—'} conf={detail.confidence} "
                f"coverage={detail.coverage} qualified={detail.qualified}"
            )
            for driver in detail.drivers:
                dscore = f"{driver.score:.2f}" if driver.score is not None else "—"
                print(f"  [{driver.label}] score={dscore} coverage={driver.coverage}")
                for rule in driver.rules:
                    value = rule.value if rule.value is not None else "—"
                    rscore = f"{rule.score:.2f}" if rule.score is not None else "—"
                    fired = "FIRED" if rule.active else "     "
                    print(
                        f"    {fired} {rule.rule_id} ({rule.source}) "
                        f"value={value} score={rscore} thr={rule.threshold}"
                    )
            return 0
        scores = build_scores(conn, args.sector or "health_care", limit=args.limit)
    finally:
        conn.close()

    print(f"\noversubscription scorecard · {args.sector or 'health_care'} · {len(scores)} companies")
    for s in scores[: args.limit or 20]:
        tag = " [OVERSUBSCRIBED]" if s.band == "oversubscribed" else f" [{s.band}]" if s.band else ""
        low = " LOW-CONF" if s.low_confidence else ""
        score = f"{s.score}" if s.score is not None else "—"
        print(
            f"  {s.ticker or '—'}: score={score} band={s.band or '—'} "
            f"conf={s.confidence} cov={s.coverage} qualified={s.qualified} "
            f"best_choke={s.best_chokepoint}{tag}{low}"
        )
    return 0




def cmd_ingest_trials(args: argparse.Namespace) -> int:
    from .ingest.trials import SPONSOR_TERMS, ingest_tickers

    conn = db.connect()
    try:
        if args.tickers:
            tickers = args.tickers
        else:
            tickers = [
                row["ticker"]
                for row in db.fetch_all(
                    conn,
                    "select ticker from company where archetype = 'late_clinical_biotech' order by ticker",
                )
                if row.get("ticker")
            ]
        if not args.tickers and not getattr(args, "all", False):
            tickers = [t for t in tickers if t.upper() in SPONSOR_TERMS]
        elif getattr(args, "all", False) and not args.tickers:
            tickers = [
                row["ticker"]
                for row in db.fetch_all(conn, "select ticker from company where ticker is not null order by ticker")
                if row.get("ticker")
            ]
        stats = ingest_tickers(conn, tickers)
    finally:
        conn.close()
    print(f"\ntrials ingest: {stats['studies_seen']} seen, {stats['studies_matched']} matched/upserted")
    for ticker, result in stats["tickers"].items():
        print(f"  {ticker}: {result}")
    return 0


def cmd_signals_calibrate(args: argparse.Namespace) -> int:
    from . import calibration

    conn = db.connect()
    try:
        result = calibration.calibrate_pipeline(conn)
    finally:
        conn.close()
    print(result)
    return 0


def cmd_signals_validate(args: argparse.Namespace) -> int:
    from datetime import date as _date

    from . import calibration

    conn = db.connect()
    try:
        if getattr(args, "dates", None):
            dates = [_date.fromisoformat(d.strip()) for d in args.dates.split(",") if d.strip()]
        else:
            dates = [
                _date.fromisoformat(str(r["a"])[:10])
                for r in db.fetch_all(
                    conn, "select distinct as_of a from company_valuation order by as_of"
                )
                if r.get("a")
            ]
        sector = getattr(args, "sector", None)
        if sector == "all":
            result = calibration.gap_forward_study_by_sector(conn, dates)
        else:
            result = calibration.gap_forward_study(
                conn, dates, sector_key=sector or "health_care"
            )
    finally:
        conn.close()
    print(result)
    return 0


def cmd_signals_deck(args: argparse.Namespace) -> int:
    from . import deck as deck_mod

    conn = db.connect()
    try:
        result = deck_mod.write_registry(conn)
    finally:
        conn.close()
    print(result.get("current"), result.get("weights", {}).get("stationary"))
    return 0


def cmd_signals_harvest(args: argparse.Namespace) -> int:
    from .extract.filing_signals import DEFAULT_WATCHLIST, harvest_tickers
    from .http import HttpClient

    tickers = [t.upper() for t in (args.tickers or [])] or DEFAULT_WATCHLIST
    conn = db.connect()
    try:
        with HttpClient() as client:
            result = harvest_tickers(conn, client, tickers)
    finally:
        conn.close()
    for ticker, entry in sorted(result["harvested"].items()):
        if "error" in entry:
            print(f"{ticker}: ERROR {entry['error']}")
        else:
            print(
                f"{ticker}: backlog={entry.get('backlog_usd')} "
                f"btb={entry.get('book_to_bill')} roe={entry.get('allowed_roe_pct')} "
                f"pv10={entry.get('pv10_standardized_measure_usd')} "
                f"noi={entry.get('noi_usd')} as_of={entry.get('as_of')}"
            )
    print(f"\nregistry companies: {result['companies_total']}")
    return 0


def cmd_signals_refresh(args: argparse.Namespace) -> int:
    from . import signals

    conn = db.connect()
    try:
        result = signals.refresh_overlay(conn, tickers=args.tickers or None)
    finally:
        conn.close()
    print(f"\nsignal overlay refreshed as of {result['as_of']} -> {signals.overlay_path()}")
    for ticker, info in sorted(result["tickers"].items()):
        print(f"  {ticker}: {info}")
    return 0


def cmd_portfolio_build(args: argparse.Namespace) -> int:
    from datetime import date as _date

    from .portfolio import build_live_snapshot, load_registry, persist_snapshot

    cfg = load_registry()
    as_of = _date.fromisoformat(args.as_of) if args.as_of else None
    conn = db.connect()
    try:
        payload = build_live_snapshot(conn, cfg, as_of=as_of)
        snapshot_id = persist_snapshot(conn, payload)
    finally:
        conn.close()
    print(
        f"\nportfolio snapshot #{snapshot_id} as of {payload['as_of']} "
        f"(registry v{payload['registry_version']})"
    )
    print(f"  cash: {float(payload['cash_weight']):.1%} (switch {float(payload['cash_switch_weight']):.1%}, "
          f"P_crash {payload['p_crash_market']:.2f})")
    for h in payload["holdings"]:
        ev = (h.get("ev") or {}).get("ev_return_net")
        print(
            f"  {h['ticker']}: weight={float(h['weight']):.2%} composite={h['composite']} "
            f"EVnet={ev} thesis_break={h['thesis_break'] or '—'}"
        )
    for ex in payload["excluded"]:
        print(f"  excluded {ex['ticker']}: {'; '.join(ex['reasons'])}")
    return 0



def cmd_portfolio_master(args: argparse.Namespace) -> int:
    from .master_portfolio import build_master, load_registry, persist_master

    cfg = load_registry()
    conn = db.connect()
    try:
        payload = build_master(conn, cfg)
        snapshot_id = persist_master(conn, payload)
    finally:
        conn.close()
    print(f"\nmaster portfolio #{snapshot_id} as of {payload['as_of']} (invested {1 - payload['cash_weight']:.0%}, cash switch {payload['cash_switch_weight']:.0%})")
    for sector, weight in sorted(payload["sector_weights"].items(), key=lambda kv: -kv[1]):
        print(f"  {sector}: {weight:.1%} (fit {payload['sector_fits'].get(sector)})")
    for h in payload["holdings"][:10]:
        print(f"  {h['ticker']} [{h['sector_key']}]: {float(h['weight']):.2%}")
    return 0


def cmd_portfolio_report(args: argparse.Namespace) -> int:
    from .portfolio import latest_snapshot

    conn = db.connect()
    try:
        snap = latest_snapshot(conn)
    finally:
        conn.close()
    if snap:
        print(f"\nlatest portfolio snapshot #{snap['snapshot_id']} as of {snap['as_of']} cash={float(snap['cash_weight']):.1%}")
        for h in snap["payload"].get("holdings", []):
            print(f"  {h['ticker']}: {float(h['weight']):.2%} composite={h['composite']}")
    else:
        print("\nno portfolio snapshot yet; run 'ii portfolio build'")
    print("\n(backtest retired 2026-12-10: forward-looking strategy, docs/11)")
    return 0




def cmd_graph_suppliers(args: argparse.Namespace) -> int:
    """Load View-B market/competition supplier data (config/graph/suppliers.yaml)."""
    import yaml

    from .graph import seed as graph_seed

    settings = get_settings()
    doc = yaml.safe_load((settings.config_dir / "graph" / "suppliers.yaml").read_text())
    conn = db.connect()
    try:
        counts = graph_seed.load_suppliers(conn, doc)
    finally:
        conn.close()
    print(
        f"\ngraph suppliers: {counts['nodes']} company nodes, "
        f"{counts['edges']} supplies edges, {counts['evidence']} evidence rows"
    )
    return 0


def cmd_graph_deep(args: argparse.Namespace) -> int:
    from .graph import deep as graph_deep

    conn = db.connect()
    try:
        rows = graph_deep.deep_dependencies(conn, limit=args.limit, min_depth=args.min_depth)
    finally:
        conn.close()
    print(f"\ndeep shared dependencies (depth >= {args.min_depth}, cross-anchor totals)")
    print(f"  {'node':42s} {'type':12s} {'anchors':>7s} {'sum_dep':>8s} {'max_dep':>8s} {'choke':>6s} {'depth':>5s}")
    for r in rows:
        print(
            f"  {r['node_id']:42s} {r['node_type']!s:12s} {r['anchor_count']:7d} "
            f"{r['dependency_sum_x']:8.2f} {r['dependency_max_x']:8.2f} "
            f"{r['best_chokepoint']:6.1f} {r['max_depth']:5d}  {r['label'] or ''}"
        )
    return 0



def cmd_ranking_build(args: argparse.Namespace) -> int:
    from .ranking import build_ranking, load_registry, persist_ranking

    cfg = load_registry()
    conn = db.connect()
    try:
        payload = build_ranking(conn, cfg, sector_key=args.sector or "health_care")
        snapshot_id = persist_ranking(conn, payload)
    finally:
        conn.close()
    print(f"\nranking snapshot #{snapshot_id} {payload['sector_key']} as of {payload['as_of']} (registry v{payload['registry_version']})")
    for entry in payload["ranked"][:20]:
        print(
            f"  #{entry['rank']:2d} {entry['ticker']}: catch={entry['catch_score']} "
            f"ratio={entry['value_ratio']:.2f}x regime={entry.get('regime_tag') or 'n/a'} "
            f"graph={'qualified' if entry['graph_qualified'] else entry.get('graph_qualification')} "
            f"signal={entry.get('signal')}"
        )
    return 0


def cmd_ranking_report(args: argparse.Namespace) -> int:
    from .ranking import latest_ranking

    conn = db.connect()
    try:
        snap = latest_ranking(conn, args.sector or "health_care")
    finally:
        conn.close()
    if not snap:
        print("\nno ranking snapshot yet; run 'ii ranking build'")
        return 0
    payload = snap["payload"]
    print(f"\nlatest ranking #{snap['snapshot_id']} {payload['sector_key']} as of {snap['as_of']}")
    for entry in payload.get("ranked", [])[:15]:
        print(f"  #{entry['rank']:2d} {entry['ticker']}: catch={entry['catch_score']} ratio={entry['value_ratio']:.2f}x")
    return 0



def cmd_graph_discover(args: argparse.Namespace) -> int:
    from .graph import discover as graph_discover

    conn = db.connect()
    try:
        report = graph_discover.discover(conn)
    finally:
        conn.close()
    print(
        f"\ndiscovery: {report['sec_hypothesis_edges']} SEC hypothesis edges, "
        f"{report['sec_edges_after_quality_filter']} pass quality filter, "
        f"{len(report['clusters'])} clusters "
        f"({report['attachable_clusters']} attachable, {report['new_chain_clusters']} new-chain)"
    )
    for cluster in report["clusters"][:25]:
        print(
            f"  [{cluster['classification']}] {cluster['candidate']!r} x{cluster['company_count']} "
            f"companies {cluster['companies'][:6]}"
            + (f" -> {cluster['best_match']['node_id']}" if cluster.get("best_match") else "")
        )
        for quote in cluster["sample_quotes"][:1]:
            print(f"      {quote[:160]}")
    print(f"\npipeline candidates (graph-unconnected companies, new interventions): {report['pipeline_new_candidate_count']}")
    for cand in report["pipeline_new_candidates"][:15]:
        print(f"  {cand['ticker']}: {cand['intervention']} {cand['phases']} {cand['primary_completion_date'] or ''}")
    return 0



def cmd_ranking_subportfolio(args: argparse.Namespace) -> int:
    from .sector_portfolio import (
        build_subportfolio,
        load_registry,
        performance,
        persist_subportfolio,
    )

    cfg = load_registry()
    conn = db.connect()
    try:
        payload = build_subportfolio(conn, cfg, sector_key=args.sector or "health_care")
        snapshot_id = persist_subportfolio(conn, payload)
        from .sector_portfolio import latest_subportfolio

        snap = latest_subportfolio(conn, args.sector or "health_care")
        perf = performance(conn, snap) if snap else {}
    finally:
        conn.close()
    print(f"\nsector sub-portfolio #{snapshot_id} {payload['sector_key']} as of {payload['as_of']} (fully invested {payload['fully_invested']:.0%})")
    for h in payload["holdings"]:
        print(f"  {h['ticker']}: weight={float(h['weight']):.2%} catch={h['catch_score']} ratio={h['value_ratio']:.2f}x")
    if perf:
        print(f"  indexed value: {perf.get('indexed_value_100')} (return {perf.get('total_return')}) since {perf.get('inception_date')}")
    return 0



def cmd_ranking_monitor(args: argparse.Namespace) -> int:
    """Print healthcare sleeve performance; optionally refresh prices first."""
    from datetime import date as _date

    from .ingest import prices as prices_ingest
    from .run import record_run
    from .sector_portfolio import latest_subportfolio, performance

    conn = db.connect()
    try:
        snap = latest_subportfolio(conn, args.sector or "health_care")
        if not snap:
            print("\nno sector sub-portfolio yet; run 'ii ranking subportfolio'")
            return 0
        payload = snap["payload"]
        if getattr(args, "refresh", False):
            inception = _date.fromisoformat(str(snap["as_of"])[:10])
            symbols = [h["ticker"] for h in payload.get("holdings") or []] + ["SPY"]
            print(f"refreshing prices for {len(symbols)} symbols from {inception}...")
            with record_run(conn, source="yfinance", dataset="prices_sleeve_monitor", params={"symbols": symbols}) as handle:
                prices_ingest.ingest_symbols(conn, symbols, start=inception, handle=handle)
        perf = performance(conn, snap)
    finally:
        conn.close()
    print(f"\nhealthcare sleeve monitor · inception {perf['inception_date']} · prices to {perf['latest_price_date']}")
    print(f"  indexed (inception=100): {perf['indexed_value_100']}")
    print(f"  total return: {perf['total_return']:+.2%}  ·  annualized: {perf['annualized_return']}")
    print(f"  days held: {perf['days_held']}  ·  best: {perf['best_holding']}  ·  worst: {perf['worst_holding']}")
    print(f"  {perf['note']}")
    for row in perf["holdings"]:
        print(f"    {row['ticker']}: weight={row['weight']:.2%} growth={row['growth_multiple']:.3f}x contribution={row['contribution']:.4f}")
    return 0



def cmd_graph_leaves(args: argparse.Namespace) -> int:
    from .graph import leaves as graph_leaves

    conn = db.connect()
    try:
        report = graph_leaves.incomplete_leaves(conn)
    finally:
        conn.close()
    total = 0
    for entry in report:
        leaves = entry["incomplete_leaves"]
        total += len(leaves)
        print(f"\n{entry['anchor']} ({entry['anchor_label']}) — {entry['node_count']} nodes, {len(leaves)} incomplete leaves")
        for leaf in leaves:
            print(f"  depth {leaf['depth']} {leaf['node_type']}: {leaf['label']} ({leaf['node_id']})")
    print(f"\ntotal incomplete leaves: {total} across {len(report)} anchors")
    return 0


def cmd_extract_run(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    conn = db.connect()
    try:
        with record_run(
            conn,
            source="extract",
            dataset="graph",
            params={
                "roots": args.roots,
                "extractors": args.extractors,
                "max_depth": args.max_depth,
                "max_nodes": args.max_nodes,
                "year": args.year,
                "force": args.force,
            },
        ) as handle:
            stats = extract_engine.run(
                conn,
                args.roots,
                extractors=args.extractors,
                max_depth=args.max_depth,
                max_nodes=args.max_nodes,
                year=args.year,
                retry_skipped=args.retry_skipped,
                force=args.force,
                follow_existing=not args.no_follow_existing,
            )
            handle.add_rows(stats["edges_created"])
            handle.note(**stats)
    finally:
        conn.close()

    print(
        f"\nextract: {stats['processed']} nodes processed, "
        f"{stats['nodes_created']} new nodes, {stats['edges_created']} edges, "
        f"{stats['skipped']} skipped, {stats['failed']} failed"
    )
    for name, count in stats["by_extractor"].items():
        print(f"  {name:10s} {count} edges")
    if stats["discovered"]:
        print("  newly queued:")
        for node in stats["discovered"][:20]:
            print(f"    - {node}")
        if len(stats["discovered"]) > 20:
            print(f"    ... and {len(stats['discovered']) - 20} more")
    return 0


def cmd_extract_report(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        report = extract_report.collect(conn, limit=args.limit)
    finally:
        conn.close()

    print("\nnodes by type")
    _print_table(report["nodes_by_type"], ["node_type", "total", "active"])

    print("\nexpansion coverage (any extractor)")
    coverage = [
        {
            "node_type": row["node_type"],
            "total": row["total"],
            "expanded": row["expanded"],
            "pct": f"{100.0 * row['expanded'] / row['total']:.0f}%" if row["total"] else "0%",
        }
        for row in report["coverage"]
    ]
    _print_table(coverage, ["node_type", "total", "expanded", "pct"])

    print("\nexpansion state")
    _print_table(report["expansion"], ["extractor", "status", "total"])

    print("\nopen edges")
    _print_table(report["edges"], ["extractor", "status", "total"])

    print("\nsource documents")
    _print_table(report["sources"], ["source_type", "total"])

    print("\ntop stop reasons")
    _print_table(report["stop_reasons"], ["extractor", "status", "reason", "total"])

    print(f"\nunexpanded high-value nodes (limit {args.limit})")
    _print_table(report["unexpanded"], ["node_id", "node_type", "label"])
    return 0


def cmd_graph_review(args: argparse.Namespace) -> int:
    conn = db.connect()
    sql = """
        select e.edge_id, e.src_node_id, e.dst_node_id, e.relation,
               e.criticality, e.confidence, e.extractor, ev.quote
          from graph_edges e
          join graph_evidence ev on ev.evidence_id = e.evidence_id
         where e.valid_to is null and e.status = 'hypothesis'
    """
    params: list[Any] = []
    if args.extractor:
        sql += " and e.extractor = %s"
        params.append(args.extractor)
    sql += " order by e.confidence desc, e.edge_id limit %s"
    params.append(args.limit)
    try:
        rows = db.fetch_all(conn, sql, tuple(params))
    finally:
        conn.close()

    if not rows:
        print("no hypothesis edges to review")
        return 0
    for row in rows:
        quote = (row["quote"] or "")[:120].replace("\n", " ")
        print(
            f"#{row['edge_id']}  {row['src_node_id']} -> {row['dst_node_id']} "
            f"[{row['relation']}] conf={row['confidence']} crit={row['criticality']} "
            f"by={row['extractor']}\n    {quote}"
        )
    print(f"\n{len(rows)} hypothesis edges; accept with: ii graph accept <edge_id> ...")
    return 0


def cmd_graph_accept(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                update graph_edges
                   set status = 'published'
                 where edge_id = any(%s) and valid_to is null and status = 'hypothesis'
                """,
                (args.edge_ids,),
            )
            accepted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    print(f"accepted {accepted} of {len(args.edge_ids)} edges")
    return 0


def cmd_graph_reject(args: argparse.Namespace) -> int:
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                update graph_edges
                   set valid_to = current_date
                 where edge_id = any(%s) and valid_to is null and status = 'hypothesis'
                """,
                (args.edge_ids,),
            )
            rejected = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    print(f"rejected {rejected} of {len(args.edge_ids)} edges")
    return 0


def cmd_refresh(args: argparse.Namespace) -> int:
    """Autonomous decision refresh: prices -> valuations -> regime -> rankings/sleeves -> master."""
    from . import refresh

    conn = db.connect()
    try:
        st = refresh.status(conn)
    finally:
        conn.close()
    print(
        f"prices to {st['max_price_date']} · ranking {st['latest_ranking_as_of']} · "
        f"regime {st['latest_regime_as_of']} · master {st['latest_master_as_of']} · "
        f"needs_refresh={st['needs_refresh']} (prices_due={st['prices_due']}, "
        f"pipeline_due={st['pipeline_due']})"
    )
    if args.status:
        return 0
    if not args.force and not st["needs_refresh"]:
        print("nothing due; use --force to run anyway")
        return 0
    result = refresh.run_pipeline(force=args.force)
    for step in ("prices", "fundamentals_valuation", "regime", "rankings_sleeves_master"):
        print(f"  {step}: {result.get(step)}")
    if result.get("error"):
        print(f"  ERROR: {result['error']}", file=sys.stderr)
        return 1
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    settings = get_settings()
    ok = True
    print(f"ii {__version__}")
    print(f"repo data dir: {settings.data_dir}")

    try:
        settings.ensure_dirs()
        probe = settings.data_dir / ".write-probe"
        probe.write_text("ok")
        probe.unlink()
        print("data dir writable: yes")
    except OSError as exc:
        ok = False
        print(f"data dir writable: NO ({exc})")

    if "example.com" in settings.sec_user_agent:
        print("SEC_USER_AGENT: placeholder — set a real contact before non-local use")

    try:
        conn = db.connect()
        try:
            migration = db.fetch_one(conn, "select count(*) as n from schema_migration")
            print(f"database: connected, {migration['n']} migrations applied")
            # Storage guardrails (docs/22): warn, never fail doctor on size alone.
            size_row = db.fetch_one(
                conn,
                """
                select pg_database_size(current_database()) as bytes,
                       (select count(*) from fact f
                         where not exists (select 1 from company_fundamental cf
                                            where cf.fact_id = f.fact_id)) as orphan_facts
                """,
            )
            db_mb = (size_row["bytes"] or 0) / 1e6
            print(f"database size: {db_mb:,.0f} MB")
            if db_mb > 10_000:
                print("  WARN: database > 10 GB — run retention (fundamentals build prunes facts)")
            orphans = int(size_row["orphan_facts"] or 0)
            print(f"unreferenced facts: {orphans:,}")
            if orphans > 100_000:
                print("  WARN: >100k unreferenced facts — next fundamentals build will prune them")
            raw_dir = settings.data_dir / "raw"
            if raw_dir.exists():
                raw_bytes = sum(f.stat().st_size for f in raw_dir.rglob("*") if f.is_file())
                print(f"raw zone: {raw_bytes / 1e6:,.0f} MB (immutable evidence layer)")
        finally:
            conn.close()
    except Exception as exc:
        ok = False
        print(f"database: NO ({exc})")
        print("  start it with: make db-up && make migrate")

    if args.network:
        try:
            with HttpClient() as client:
                response = client.get(sec.TICKER_MAP_URL, accept="application/json")
                print(f"SEC: reachable ({response.status_code})")
                response = client.get(fred.CSV_URL, params={"id": "DGS10"})
                print(f"FRED: reachable ({response.status_code})")
        except Exception as exc:
            ok = False
            print(f"network: NO ({exc})")

    return 0 if ok else 1


# ---------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ii", description="Intelligent Investor pipelines")
    parser.add_argument("--version", action="version", version=f"ii {__version__}")
    parser.add_argument("--log-level", default=None, help="DEBUG, INFO, WARNING, ERROR")
    sub = parser.add_subparsers(dest="command", required=True)

    db_parser = sub.add_parser("db", help="database maintenance")
    db_sub = db_parser.add_subparsers(dest="db_command", required=True)
    db_sub.add_parser("migrate", help="apply pending migrations").set_defaults(func=cmd_db_migrate)
    reset = db_sub.add_parser("reset", help="drop and recreate the schema (destructive)")
    reset.add_argument("--yes", action="store_true")
    reset.set_defaults(func=cmd_db_reset)

    universe_parser = sub.add_parser("universe", help="seed universe")
    universe_sub = universe_parser.add_subparsers(dest="universe_command", required=True)
    load = universe_sub.add_parser("load", help="load and map the seed CSV")
    load.add_argument("--file", help="path to the seed CSV (default: data/universe/...)")
    load.add_argument("--snapshot-date", help="override snapshot date, YYYY-MM-DD")
    load.set_defaults(func=cmd_universe_load)
    expand = universe_sub.add_parser("expand", help="create top-N companies per non-healthcare sector")
    expand.add_argument("--per-sector", type=int, default=20)
    expand.set_defaults(func=cmd_universe_expand)
    classify_cmd = universe_sub.add_parser("classify", help="re-run sector archetype classification (uses SIC)")
    classify_cmd.set_defaults(func=cmd_universe_classify)
    universe_sub.add_parser("report", help="coverage and unmapped names").set_defaults(
        func=cmd_universe_report
    )

    ingest_parser = sub.add_parser("ingest", help="ingest external data")
    ingest_sub = ingest_parser.add_subparsers(dest="ingest_command", required=True)

    sec_parser = ingest_sub.add_parser("sec", help="SEC submissions + XBRL facts")
    sec_parser.add_argument("tickers", nargs="+")
    sec_parser.add_argument("--max-filings", type=int, default=None)
    sec_parser.set_defaults(func=cmd_ingest_sec)

    healthcare = ingest_sub.add_parser("healthcare", help="SEC ingest for the top healthcare names")
    healthcare.add_argument("--limit", type=int, default=20)
    healthcare.add_argument("--max-filings", type=int, default=None)
    healthcare.set_defaults(func=cmd_ingest_healthcare)

    fred_parser = ingest_sub.add_parser("fred", help="FRED macro series")
    fred_parser.add_argument("--series", nargs="*", help="subset of series ids from config")
    fred_parser.set_defaults(func=cmd_ingest_fred)

    prices_parser = ingest_sub.add_parser("prices", help="daily prices via yfinance")
    prices_parser.add_argument("--symbols", nargs="*", help="subset of config symbols")
    prices_parser.add_argument(
        "--companies",
        action="store_true",
        help="ingest in-vertical company tickers instead of the configured ETFs",
    )
    prices_parser.add_argument("--limit", type=int, default=200, help="company limit")
    prices_parser.set_defaults(func=cmd_prices_ingest)

    trials_parser = ingest_sub.add_parser("trials", help="ClinicalTrials.gov pipeline ingest")
    trials_parser.add_argument("tickers", nargs="*", help="tickers (default: late-clinical archetype)")
    trials_parser.add_argument("--all", action="store_true", help="ingest all 98 companies")
    trials_parser.set_defaults(func=cmd_ingest_trials)

    signals_parser = sub.add_parser(
        "signals", help="automated promise-signal derivation (docs/11 §9)"
    )
    signals_sub = signals_parser.add_subparsers(dest="signals_command", required=True)
    signals_cal = signals_sub.add_parser(
        "calibrate", help="score stage-based PoS predictions against realised trial outcomes"
    )
    signals_cal.set_defaults(func=cmd_signals_calibrate)
    signals_val = signals_sub.add_parser(
        "validate", help="forward-return study: generic fair-value gap vs realised returns (healthcare)"
    )
    signals_val.add_argument(
        "--dates", default=None,
        help="comma-separated snapshot dates (default: stored valuation dates)",
    )
    signals_val.add_argument(
        "--sector", default=None,
        help="sector_key to study (default health_care); 'all' = per-sector studies",
    )
    signals_val.set_defaults(func=cmd_signals_validate)
    signals_deck = signals_sub.add_parser(
        "deck", help="recompute probability-weighted oil price deck -> price_deck.yaml"
    )
    signals_deck.set_defaults(func=cmd_signals_deck)
    signals_harvest = signals_sub.add_parser(
        "harvest", help="deterministic 10-K text harvest: backlog/allowed-ROE/PV-10/NOI -> filing_signals.yaml"
    )
    signals_harvest.add_argument(
        "tickers", nargs="*", help="subset of tickers (default: built-in watchlist)"
    )
    signals_harvest.set_defaults(func=cmd_signals_harvest)
    signals_refresh = signals_sub.add_parser(
        "refresh", help="derive signals from CT.gov/openFDA/SEC evidence -> signal_overlay.yaml"
    )
    signals_refresh.add_argument("tickers", nargs="*", help="subset of tickers (default: all promise-registered)")
    signals_refresh.set_defaults(func=cmd_signals_refresh)

    fundamentals_parser = sub.add_parser("fundamentals", help="Phase 2 fundamentals and peers")
    fundamentals_sub = fundamentals_parser.add_subparsers(
        dest="fundamentals_command", required=True
    )
    normalize = fundamentals_sub.add_parser(
        "normalize", help="map XBRL facts to the curated fundamental metrics"
    )
    normalize.add_argument("--tickers", nargs="*", help="subset of tickers")
    normalize.add_argument("--as-of", help="point-in-time date, YYYY-MM-DD")
    normalize.set_defaults(func=cmd_fundamentals_normalize)
    peer_parser = fundamentals_sub.add_parser("peers", help="build peer sets")
    peer_parser.add_argument("--as-of", help="point-in-time date, YYYY-MM-DD")
    peer_parser.set_defaults(func=cmd_fundamentals_peers)
    value_parser = fundamentals_sub.add_parser(
        "value", help="peer-multiple valuation preview (Phase 2, not Phase 4)"
    )
    value_parser.add_argument("--as-of", help="point-in-time date, YYYY-MM-DD")
    value_parser.set_defaults(func=cmd_fundamentals_value)
    build = fundamentals_sub.add_parser(
        "build", help="normalize + peers + valuation preview"
    )
    build.add_argument("--as-of", help="point-in-time date, YYYY-MM-DD")
    build.add_argument("--no-prune", action="store_true", help="skip unreferenced-fact retention prune")
    build.set_defaults(func=cmd_fundamentals_build)
    fundamentals_report = fundamentals_sub.add_parser(
        "report", help="coverage by archetype and data type"
    )
    fundamentals_report.add_argument("--as-of", help="point-in-time date, YYYY-MM-DD")
    fundamentals_report.set_defaults(func=cmd_fundamentals_report)
    verify = fundamentals_sub.add_parser(
        "verify", help="show the source filing row behind headline fundamentals"
    )
    verify.add_argument("--tickers", nargs="*", help="subset of tickers")
    verify.add_argument("--as-of", help="point-in-time date, YYYY-MM-DD")
    verify.set_defaults(func=cmd_fundamentals_verify)
    explain = fundamentals_sub.add_parser(
        "explain", help="step-by-step valuation math and peer observations"
    )
    explain.add_argument("tickers", nargs="+", help="ticker symbols (e.g. COR RVMD)")
    explain.set_defaults(func=cmd_fundamentals_explain)

    sectors_parser = sub.add_parser("sectors", help="canonical sectors and mapping")
    sectors_sub = sectors_parser.add_subparsers(dest="sectors_command", required=True)
    sectors_sub.add_parser("build", help="upsert sectors and map companies").set_defaults(
        func=cmd_sectors_build
    )

    regime_parser = sub.add_parser("regime", help="market/sector regime model")
    regime_sub = regime_parser.add_subparsers(dest="regime_command", required=True)
    run_regime = regime_sub.add_parser("run", help="fit, validate and publish regime snapshots")
    run_regime.add_argument("--entities", nargs="*", help="subset of entities from config")
    run_regime.add_argument(
        "--no-walk-forward",
        action="store_true",
        help="skip out-of-sample validation (faster)",
    )
    run_regime.set_defaults(func=cmd_regime_run)
    report_regime = regime_sub.add_parser("report", help="show the latest published regime")
    report_regime.add_argument("--entities", nargs="*")
    report_regime.set_defaults(func=cmd_regime_report)

    graph_parser = sub.add_parser("graph", help="supply-chain knowledge graph")
    graph_sub = graph_parser.add_subparsers(dest="graph_command", required=True)
    seed = graph_sub.add_parser(
        "seed", help="load hand-authored chain templates from config/graph/"
    )
    seed.add_argument("chain", nargs="?", help="chain file name (e.g. glp1_obesity.yaml) or 'all'")
    seed.set_defaults(func=cmd_graph_seed)
    compute = graph_sub.add_parser("compute", help="traverse, score and persist chokepoints")
    compute.add_argument(
        "anchors", nargs="*", help="anchor node ids (default: all Phase 1 anchors)"
    )
    compute.add_argument("--version", default="1.0.0", help="chain version tag")
    compute.add_argument("--depth", type=int, default=6, help="max traversal depth (1-12)")
    compute.add_argument("--yes", action="store_true", help="skip confirmation prompt")
    compute.set_defaults(func=cmd_graph_compute)
    exposure = graph_sub.add_parser(
        "exposure", help="build company positions and graph qualification"
    )
    exposure.add_argument("--chokepoint-threshold", type=float, default=20.0)
    exposure.add_argument("--dependency-threshold", type=float, default=0.5)
    exposure.set_defaults(func=cmd_graph_exposure)

    deep = graph_sub.add_parser(
        "deep", help="cross-anchor deep shared dependencies (unified graph view)"
    )
    deep.add_argument("--limit", type=int, default=25)
    deep.add_argument("--min-depth", type=int, default=3)
    deep.set_defaults(func=cmd_graph_deep)

    suppliers_cmd = graph_sub.add_parser(
        "suppliers", help="load View-B supplier/competition edges (suppliers.yaml)"
    )
    suppliers_cmd.set_defaults(func=cmd_graph_suppliers)

    discover_cmd = graph_sub.add_parser(
        "discover", help="bottom-up supply-chain discovery from SEC hypothesis edges + pipeline"
    )
    discover_cmd.set_defaults(func=cmd_graph_discover)

    leaves_cmd = graph_sub.add_parser(
        "leaves", help="audit BOMs for nodes with no inputs yet (deepening worklist)"
    )
    leaves_cmd.set_defaults(func=cmd_graph_leaves)

    report = graph_sub.add_parser("report", help="show latest chain summaries and chokepoints")
    report.add_argument("anchors", nargs="*", default=None, help="anchor node ids (default: all)")
    report.set_defaults(func=cmd_graph_report)

    review = graph_sub.add_parser("review", help="list hypothesis edges awaiting review")
    review.add_argument("--extractor", help="filter by extractor (usgs, openfda, sec)")
    review.add_argument("--limit", type=int, default=50)
    review.set_defaults(func=cmd_graph_review)

    accept = graph_sub.add_parser("accept", help="publish hypothesis edges by id")
    accept.add_argument("edge_ids", nargs="+", type=int)
    accept.set_defaults(func=cmd_graph_accept)

    reject = graph_sub.add_parser("reject", help="close hypothesis edges by id")
    reject.add_argument("edge_ids", nargs="+", type=int)
    reject.set_defaults(func=cmd_graph_reject)

    oversub_parser = sub.add_parser("oversubscription", help="oversubscription scorecard")
    oversub_parser.add_argument("--sector", default="health_care", help="sector key")
    oversub_parser.add_argument("--limit", type=int, default=None, help="max companies to show")
    oversub_parser.add_argument("--ticker", default=None, help="show the full driver/rule breakdown for one ticker")
    oversub_parser.set_defaults(func=cmd_oversubscription_build)

    portfolio_parser = sub.add_parser("portfolio", help="Phase 6 portfolio and backtest")
    portfolio_sub = portfolio_parser.add_subparsers(dest="portfolio_command", required=True)
    p_build = portfolio_sub.add_parser("build", help="build + persist the live portfolio snapshot")
    p_build.add_argument("--as-of", help="snapshot date YYYY-MM-DD (default today)")
    p_build.set_defaults(func=cmd_portfolio_build)
    p_report = portfolio_sub.add_parser("report", help="show latest snapshot + backtest")
    p_report.set_defaults(func=cmd_portfolio_report)

    p_master = portfolio_sub.add_parser("master", help="build the regime-applied master portfolio from sector sleeves")
    p_master.set_defaults(func=cmd_portfolio_master)

    ranking_parser = sub.add_parser("ranking", help="pre-regime catch ranking (no market/sector overlay)")
    ranking_sub = ranking_parser.add_subparsers(dest="ranking_command", required=True)
    r_build = ranking_sub.add_parser("build", help="build + persist the sector catch ranking")
    r_build.add_argument("--sector", default="health_care", help="sector key")
    r_build.set_defaults(func=cmd_ranking_build)
    r_report = ranking_sub.add_parser("report", help="show latest ranking")
    r_report.add_argument("--sector", default="health_care", help="sector key")
    r_report.set_defaults(func=cmd_ranking_report)

    r_sub = ranking_sub.add_parser("subportfolio", help="build the pre-regime fully-invested sector sleeve")
    r_sub.add_argument("--sector", default="health_care", help="sector key")
    r_sub.set_defaults(func=cmd_ranking_subportfolio)

    r_mon = ranking_sub.add_parser("monitor", help="print sleeve performance (optionally refresh prices)")
    r_mon.add_argument("--sector", default="health_care", help="sector key")
    r_mon.add_argument("--refresh", action="store_true", help="re-download prices for sleeve holdings first")
    r_mon.set_defaults(func=cmd_ranking_monitor)

    extract_parser = sub.add_parser("extract", help="recursive supply-chain extraction")
    extract_sub = extract_parser.add_subparsers(dest="extract_command", required=True)
    run_extract = extract_sub.add_parser("run", help="expand roots from one or more sources")
    run_extract.add_argument("roots", nargs="+", help="node ids to expand (e.g. material:niobium)")
    run_extract.add_argument(
        "--extractors",
        nargs="+",
        choices=sorted(extract_engine.EXTRACTORS),
        help="default: usgs, openfda, sec (llm is opt-in)",
    )
    run_extract.add_argument("--max-depth", type=int, default=4)
    run_extract.add_argument("--max-nodes", type=int, default=200)
    run_extract.add_argument("--year", type=int, default=2026, help="USGS MCS year")
    run_extract.add_argument(
        "--retry-skipped", action="store_true", help="retry nodes previously skipped"
    )
    run_extract.add_argument(
        "--force", action="store_true", help="re-run extractors even if already done"
    )
    run_extract.add_argument(
        "--no-follow-existing",
        action="store_true",
        help="do not walk upstream neighbours already in the graph",
    )
    run_extract.set_defaults(func=cmd_extract_run)

    report_extract = extract_sub.add_parser("report", help="coverage and stop-reason report")
    report_extract.add_argument("--limit", type=int, default=20)
    report_extract.set_defaults(func=cmd_extract_report)

    doctor = sub.add_parser("doctor", help="check local setup")
    doctor.add_argument("--network", action="store_true", help="also test SEC and FRED")
    doctor.set_defaults(func=cmd_doctor)

    refresh_cmd = sub.add_parser(
        "refresh",
        help="autonomous decision refresh (prices -> valuations -> regime -> rankings/sleeves -> master)",
    )
    refresh_cmd.add_argument("--force", action="store_true", help="run even if nothing is due")
    refresh_cmd.add_argument("--status", action="store_true", help="print staleness status only")
    refresh_cmd.set_defaults(func=cmd_refresh)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.log_level or get_settings().log_level)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
