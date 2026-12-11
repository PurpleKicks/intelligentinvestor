"""Pre-regime healthcare catch ranking (Phase 4F).

Ranks sector names by how much *company-level* promise the market has not
yet priced: value ratio (promise base or fair value vs price), Phase 5
oversubscription, graph chokepoint, and clinical signal strength.

Deliberately contains NO market/sector regime inputs (user decision
2026-12-11): regime and the cash switch apply only when sector rankings
are combined into the final multi-sector portfolio. The graph gate is
shown as a column, not a filter — early breakthroughs are caught in
pipeline view first and flagged honestly when not yet graph-connected.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

import yaml
from psycopg.types.json import Jsonb

from . import db
from .config import get_settings
from .oversubscription import build_scores as build_oversub_scores


def load_registry() -> dict[str, Any]:
    return yaml.safe_load((get_settings().config_dir / "ranking.yaml").read_text())


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def catch_score(
    *,
    value_ref: float | None,
    price: float | None,
    oversub_score: float | None,
    best_chokepoint: float | None,
    signal_score: float,
    cfg: dict[str, Any],
) -> float | None:
    """Weighted catch score 0-100 (None when no value reference exists)."""
    if not value_ref or not price or float(price) <= 0:
        return None
    vr_cfg = cfg.get("value_ratio") or {}
    center = float(vr_cfg.get("center", 50.0))
    per_doubling = float(vr_cfg.get("per_doubling", 25.0))
    ratio = float(value_ref) / float(price)
    value_score = _clamp(center + per_doubling * math.log2(max(ratio, 1e-9)), 0.0, 100.0)
    weights = cfg.get("weights") or {}
    score = (
        float(weights.get("value_ratio", 0.45)) * value_score
        + float(weights.get("oversubscription", 0.25)) * float(oversub_score or 0.0)
        + float(weights.get("chokepoint", 0.15)) * float(best_chokepoint or 0.0)
        + float(weights.get("signal", 0.15)) * float(signal_score)
    )
    return round(_clamp(score, 0.0, 100.0), 2)


def build_ranking(conn, cfg: dict[str, Any], *, sector_key: str = "health_care", as_of: date | None = None) -> dict[str, Any]:
    as_of = as_of or date.today()
    signal_scores = cfg.get("signal_scores") or {}
    if sector_key == "health_care":
        # Healthcare vertical scope: business-model members (incl. materials/
        # industrials suppliers like APD/LIN/BWXT) regardless of sector_key.
        rows = db.fetch_all(
            conn,
            """
            select c.company_id, c.ticker, c.name, c.archetype, c.sector_key,
                   v.price, v.fair_low, v.fair_mid, v.fair_high, v.confidence, v.metrics,
                   g.qualified, g.qualification, g.best_chokepoint, g.best_dependency
              from company c
              join universe_mapping u on u.cik = c.cik and u.in_vertical
              join company_valuation v on v.company_id = c.company_id
              left join graph_company_exposure g on g.company_id = c.company_id
             where v.price is not null and v.price > 3
             order by c.ticker
            """,
        )
    else:
        rows = db.fetch_all(
            conn,
            """
            select c.company_id, c.ticker, c.name, c.archetype, c.sector_key,
                   v.price, v.fair_low, v.fair_mid, v.fair_high, v.confidence, v.metrics,
                   g.qualified, g.qualification, g.best_chokepoint, g.best_dependency
              from company c
              join company_valuation v on v.company_id = c.company_id
              left join graph_company_exposure g on g.company_id = c.company_id
             where c.sector_key = %s and v.price is not null and v.price > 3
             order by c.ticker
            """,
            (sector_key,),
        )
    # Oversubscription is computed per sector_key; merge across the sectors
    # represented in the scoped universe (suppliers sit in materials etc.).
    oversub = {}
    for sk in {r.get("sector_key") or sector_key for r in rows}:
        for scored in build_oversub_scores(conn, sk):
            if scored.ticker:
                oversub[scored.ticker] = scored
    # Next catalyst per ticker from the pipeline table.
    catalysts: dict[str, dict[str, Any]] = {}
    for row in db.fetch_all(
        conn,
        """
        select ticker, intervention_name, primary_completion_date
          from pipeline_program
         where primary_completion_date is not null
         order by (primary_completion_date >= %s) desc,
                  case when primary_completion_date >= %s
                       then primary_completion_date end asc,
                  primary_completion_date desc
        """,
        (as_of, as_of),
    ):
        ticker = row.get("ticker")
        if ticker and ticker not in catalysts:
            catalysts[ticker] = {
                "intervention": row["intervention_name"],
                "date": str(row["primary_completion_date"]),
            }

    ranked: list[dict[str, Any]] = []
    unranked: list[dict[str, Any]] = []
    for row in rows:
        ticker = row["ticker"]
        metrics = row.get("metrics") or {}
        promise = metrics.get("promise") or {}
        value_ref = promise.get("promise_base_per_share") or row.get("fair_mid")
        if value_ref is None:
            unranked.append({"ticker": ticker, "reason": "no fair/promise value"})
            continue
        if promise:
            signal_name = str(promise.get("lead_signal") or "none")
            signal_score = float(signal_scores.get(signal_name, 25.0))
            source = "promise signal"
        else:
            trend = ((metrics.get("composite") or {}).get("components") or {}).get("trend")
            signal_score = float(trend) if trend is not None else 50.0
            source = "trend component"
        o = oversub.get(ticker)
        score = catch_score(
            value_ref=float(value_ref),
            price=float(row["price"]),
            oversub_score=float(o.score) if o and o.score is not None else 0.0,
            best_chokepoint=float(row["best_chokepoint"]) if row.get("best_chokepoint") is not None else 0.0,
            signal_score=signal_score,
            cfg=cfg,
        )
        if score is None:
            unranked.append({"ticker": ticker, "reason": "no value reference vs price"})
            continue
        ranked.append({
            "company_id": row["company_id"],
            "ticker": ticker,
            "name": row["name"],
            "archetype": row["archetype"],
            "catch_score": score,
            "value_ref": round(float(value_ref), 4),
            "value_source": "promise_base" if promise else "fair_mid",
            "price": float(row["price"]),
            "value_ratio": round(float(value_ref) / float(row["price"]), 4),
            "regime_tag": promise.get("regime"),
            "fair_low": float(row["fair_low"]) if row.get("fair_low") is not None else None,
            "fair_mid": float(row["fair_mid"]) if row.get("fair_mid") is not None else None,
            "confidence": float(row["confidence"]) if row.get("confidence") is not None else None,
            "oversub_score": float(o.score) if o and o.score is not None else None,
            "oversub_band": o.band if o else None,
            "best_chokepoint": float(row["best_chokepoint"]) if row.get("best_chokepoint") is not None else None,
            "graph_qualified": bool(row.get("qualified")),
            "graph_qualification": row.get("qualification"),
            "signal": promise.get("lead_signal") if promise else source,
            "signal_score": round(signal_score, 1),
            "next_catalyst": catalysts.get(ticker),
        })
    ranked.sort(key=lambda r: -r["catch_score"])
    for i, entry in enumerate(ranked, start=1):
        entry["rank"] = i
    return {
        "as_of": str(as_of),
        "registry_version": str(cfg.get("version")),
        "sector_key": sector_key,
        "note": "Pre-regime ranking: no market/sector risk overlay (applied only at final multi-sector portfolio).",
        "ranked": ranked,
        "unranked": unranked,
        "counts": {"ranked": len(ranked), "unranked": len(unranked)},
    }


def persist_ranking(conn, payload: dict[str, Any]) -> int:
    as_of = date.fromisoformat(payload["as_of"])
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into ranking_snapshot (as_of, registry_version, sector_key, payload)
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


def latest_ranking(conn, sector_key: str = "health_care") -> dict[str, Any] | None:
    row = db.fetch_one(
        conn,
        """
        select snapshot_id, as_of, registry_version, sector_key, payload, created_at
          from ranking_snapshot
         where sector_key = %s
         order by as_of desc, created_at desc limit 1
        """,
        (sector_key,),
    )
    return dict(row) if row else None
