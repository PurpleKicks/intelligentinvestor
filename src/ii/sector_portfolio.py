"""Healthcare sector sub-portfolio (Phase 4J): fully invested, pre-regime.

Built from the catch ranking (ranking.py): graph-qualified, valued names
ranked by catch score, weighted pro-rata to catch score under sleeve caps.
No market/sector regime inputs and no cash switch — allocation to cash is
the master portfolio's decision once all sectors exist. Performance is a
forward paper track record from inception (prices_daily adj_close ratios),
not a historical backtest.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import yaml
from psycopg.types.json import Jsonb

from . import db
from .config import get_settings
from .portfolio import apply_caps
from .ranking import build_ranking
from .ranking import load_registry as load_ranking_registry


def load_registry() -> dict[str, Any]:
    return yaml.safe_load((get_settings().config_dir / "sector_portfolio.yaml").read_text())


def select_holdings(ranked: list[dict[str, Any]], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Top graph-qualified names by catch score (pure selection, for tests)."""
    eligible = [r for r in ranked if r.get("graph_qualified") and r.get("value_ref") is not None]
    eligible.sort(key=lambda r: -float(r.get("catch_score") or 0.0))
    return eligible[: int(cfg.get("max_names", 12))]


def weights_for(holdings: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, float]:
    if not holdings:
        return {}
    raw = {h["ticker"]: float(h["catch_score"]) for h in holdings}
    archetype_of = {h["ticker"]: str(h.get("archetype") or "?") for h in holdings}
    caps_cfg = {
        "selection": {
            "max_single_name": float(cfg.get("max_single_name", 0.15)),
            "max_archetype": float(cfg.get("max_archetype", 0.35)),
            "min_position": float(cfg.get("min_position", 0.02)),
        }
    }
    return apply_caps(raw, dict(raw), archetype_of, 1.0, caps_cfg)


def build_subportfolio(conn, cfg: dict[str, Any], *, sector_key: str = "health_care", as_of: date | None = None) -> dict[str, Any]:
    as_of = as_of or date.today()
    ranking_cfg = load_ranking_registry()
    ranking = build_ranking(conn, ranking_cfg, sector_key=sector_key, as_of=as_of)
    selected = select_holdings(ranking["ranked"], cfg)
    weights = weights_for(selected, cfg)
    holdings = []
    for entry in selected:
        ticker = entry["ticker"]
        if ticker not in weights:
            continue
        holdings.append({
            "company_id": entry.get("company_id"),
            "ticker": ticker,
            "name": entry.get("name"),
            "archetype": entry.get("archetype"),
            "weight": weights[ticker],
            "catch_score": entry.get("catch_score"),
            "rank": entry.get("rank"),
            "value_ratio": entry.get("value_ratio"),
            "price_at_inception": entry.get("price"),
            "value_ref": entry.get("value_ref"),
            "value_source": entry.get("value_source"),
            "regime_tag": entry.get("regime_tag"),
            "oversub_score": entry.get("oversub_score"),
            "next_catalyst": entry.get("next_catalyst"),
        })
    holdings.sort(key=lambda h: -h["weight"])
    invested = round(sum(h["weight"] for h in holdings), 8)
    return {
        "as_of": str(as_of),
        "registry_version": str(cfg.get("version")),
        "sector_key": sector_key,
        "fully_invested": invested,
        "cash_weight": max(0.0, round(1.0 - invested, 8)),
        "holdings": holdings,
        "counts": {"candidates": ranking["counts"]["ranked"], "held": len(holdings)},
        "note": (
            "Pre-regime sector sleeve: no market/sector risk overlay, no cash switch. "
            "Cash allocation happens at master-portfolio construction. Performance is "
            "forward paper tracking from inception (adj_close ratios), not a backtest."
        ),
    }


def persist_subportfolio(conn, payload: dict[str, Any]) -> int:
    as_of = date.fromisoformat(payload["as_of"])
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into sector_portfolio_snapshot (as_of, registry_version, sector_key, payload)
            values (%s, %s, %s, %s)
            on conflict (as_of, sector_key, registry_version) do update set
              payload = excluded.payload,
              created_at = now()
            returning snapshot_id
            """,
            (as_of, payload["registry_version"], payload["sector_key"], Jsonb(payload)),
        )
        returned = cur.fetchone()
        snapshot_id = int(returned["snapshot_id"] if isinstance(returned, dict) else returned[0])
    conn.commit()
    return snapshot_id


def latest_subportfolio(conn, sector_key: str = "health_care") -> dict[str, Any] | None:
    row = db.fetch_one(
        conn,
        """
        select snapshot_id, as_of, registry_version, sector_key, payload, created_at
          from sector_portfolio_snapshot
         where sector_key = %s
         order by as_of desc, created_at desc limit 1
        """,
        (sector_key,),
    )
    return dict(row) if row else None


def _adj_close_on(conn, ticker: str, on_or_before: date) -> float | None:
    row = db.fetch_one(
        conn,
        """
        select adj_close from prices_daily
         where symbol = %s and date <= %s and adj_close is not null
         order by date desc limit 1
        """,
        (ticker, on_or_before),
    )
    return float(row["adj_close"]) if row and row.get("adj_close") is not None else None


def performance(conn, snapshot: dict[str, Any]) -> dict[str, Any]:
    """Forward paper performance since inception from adj_close ratios.

    Inception anchors to the sector's *earliest* sleeve snapshot, not the
    snapshot passed in: decision refreshes persist newer snapshots with
    current holdings, and those must not reset the track record to 100.
    (Holdings are the latest snapshot's — a paper-rebalance approximation:
    past positions are not chain-linked.)
    """
    payload = snapshot["payload"]
    inception = date.fromisoformat(str(snapshot["as_of"])[:10])
    anchor = db.fetch_one(
        conn,
        "select min(as_of) as a from sector_portfolio_snapshot where sector_key = %s",
        (snapshot.get("sector_key"),),
    )
    if anchor and anchor.get("a"):
        earliest = anchor["a"]
        earliest = date.fromisoformat(str(earliest)[:10]) if not isinstance(earliest, date) else earliest
        inception = min(inception, earliest)
    holdings = payload.get("holdings") or []
    total = 0.0
    latest_date: date | None = None
    rows = []
    for h in holdings:
        ticker = h["ticker"]
        start = _adj_close_on(conn, ticker, inception)
        latest_row = db.fetch_one(
            conn,
            "select date, adj_close from prices_daily where symbol = %s and adj_close is not null order by date desc limit 1",
            (ticker,),
        )
        if not start or not latest_row:
            continue
        latest = float(latest_row["adj_close"])
        latest_date = max(latest_date or latest_row["date"], latest_row["date"])
        growth = latest / start
        contribution = float(h["weight"]) * growth
        total += contribution
        rows.append({
            "ticker": ticker,
            "weight": h["weight"],
            "price_at_inception": h.get("price_at_inception"),
            "adj_close_at_inception": start,
            "adj_close_latest": latest,
            "growth_multiple": round(growth, 4),
            "contribution": round(contribution, 6),
        })
    invested = float(payload.get("fully_invested") or 0.0)
    # Normalize by invested weight: a thin sleeve (few qualified names under
    # caps) still indexes to 100 at inception — the uninvested remainder is
    # cap leftover, not a loss.
    priced_weight = sum(float(r["weight"]) for r in rows) or invested or 1.0
    indexed = round(100.0 * total / priced_weight, 2) if holdings else 100.0

    # Daily indexed series (sleeve vs SPY) from inception to latest prices.
    series: list[dict[str, Any]] = []
    days_held = 0
    if holdings and latest_date is not None:
        days_held = max((latest_date - inception).days, 0)
        tickers = [h["ticker"] for h in holdings]
        weights = {h["ticker"]: float(h["weight"]) for h in holdings}
        starts = {h["ticker"]: h["adj_close_at_inception"] for h in rows}
        from datetime import timedelta

        fetch_from = inception - timedelta(days=10)
        price_rows = db.fetch_all(
            conn,
            """
            select symbol, date, adj_close from prices_daily
             where symbol = any(%s) and date >= %s and adj_close is not null
             order by symbol, date
            """,
            ([*tickers, "SPY"], fetch_from),
        )
        by_symbol: dict[str, list[tuple[Any, float]]] = {}
        for r in price_rows:
            by_symbol.setdefault(r["symbol"], []).append((r["date"], float(r["adj_close"])))
        spy_base = _adj_close_on(conn, "SPY", inception)
        # Base date = last trading day on/before inception (series = 100 there).
        base_candidates = [d for pts in by_symbol.values() for d, _v in pts if d <= inception]
        base_date = max(base_candidates) if base_candidates else inception
        calendar = sorted({d for pts in by_symbol.values() for d, _v in pts if d >= base_date})
        pointers: dict[str, int] = {t: 0 for t in [*tickers, "SPY"]}
        last_val: dict[str, float] = {}
        for day in calendar:
            for sym in [*tickers, "SPY"]:
                pts = by_symbol.get(sym) or []
                idx = pointers[sym]
                while idx < len(pts) and pts[idx][0] <= day:
                    last_val[sym] = pts[idx][1]
                    idx += 1
                pointers[sym] = idx
            if all(t in last_val for t in tickers) and starts and all(starts.get(t) for t in tickers):
                wsum = sum(weights[t] for t in tickers) or 1.0
                sleeve = 100.0 * sum(weights[t] * last_val[t] / starts[t] for t in tickers) / wsum
                spy_idx = None
                if spy_base and "SPY" in last_val:
                    spy_idx = round(100.0 * last_val["SPY"] / spy_base, 4)
                series.append({
                    "date": str(day),
                    "sleeve_indexed": round(sleeve, 4),
                    "spy_indexed": spy_idx,
                })
        if series:
            indexed = series[-1]["sleeve_indexed"]
            total = indexed / 100.0

    annualized = None
    if days_held >= 7 and indexed > 0:
        annualized = round((indexed / 100.0) ** (365.25 / days_held) - 1.0, 6)
    best = max(rows, key=lambda r: r["growth_multiple"]) if rows else None
    worst = min(rows, key=lambda r: r["growth_multiple"]) if rows else None
    return {
        "priced_weight": priced_weight,
        "inception_date": str(inception),
        "latest_price_date": str(latest_date) if latest_date else None,
        "indexed_value_100": indexed,
        "total_return": round(total - 1.0, 6) if holdings else 0.0,
        "annualized_return": annualized,
        "days_held": days_held,
        "best_holding": best["ticker"] if best else None,
        "worst_holding": worst["ticker"] if worst else None,
        "series": series,
        "holdings": rows,
        "note": (
            f"Fully-invested sleeve weight {invested:.0%}; indexed value {indexed} "
            f"(inception=100). Residual cash weight {payload.get('cash_weight')} is cap "
            "leftover, not a regime call."
        ),
    }
