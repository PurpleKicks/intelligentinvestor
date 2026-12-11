"""Master portfolio (Phase 4K): combine pre-regime sector sleeves.

The only place market/sector regime is applied (user decision): sector
weights are proportional to regime fit (1 - P_crash_sector) under a sector
cap, and the market cash switch sets the total invested fraction. Sleeves
themselves stay fully invested and regime-free (sector_portfolio.py).
Performance is forward paper tracking from master inception.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import yaml
from psycopg.types.json import Jsonb

from . import db
from .config import get_settings
from .portfolio import latest_regime_probs
from .sector_portfolio import latest_subportfolio


def load_registry() -> dict[str, Any]:
    return yaml.safe_load((get_settings().config_dir / "master_portfolio.yaml").read_text())


MASTER_VERSION_PREFIX = "master-"


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def sector_weights(fits: dict[str, float], invested_target: float, cfg: dict[str, Any]) -> dict[str, float]:
    """Normalise regime fits to invested_target under the sector cap (pure)."""
    cap = float(cfg.get("sector_cap", 0.30))
    active = {s: max(f, 0.0) for s, f in fits.items() if f > 0}
    if not active or invested_target <= 0:
        return {}
    weights = {s: invested_target * f / sum(active.values()) for s, f in active.items()}
    # Iterative cap redistribution.
    for _ in range(50):
        excess = 0.0
        for sector in list(weights):
            if weights[sector] > cap:
                excess += weights[sector] - cap
                weights[sector] = cap
        if excess <= 1e-12:
            break
        room = [s for s in weights if weights[s] < cap - 1e-12]
        if not room:
            break
        denom = sum(active[s] for s in room)
        for sector in room:
            weights[sector] += excess * (active[sector] / denom if denom > 0 else 1.0 / len(room))
    return {s: round(w, 8) for s, w in weights.items() if w > 0}


def build_master(conn, cfg: dict[str, Any], *, as_of: date | None = None) -> dict[str, Any]:
    as_of = as_of or date.today()
    regime = latest_regime_probs(conn)
    market_probs = regime.get("__market__") or {}
    p_crash_market = float(market_probs.get("crashing", 0.0))
    switch = cfg.get("cash_switch") or {}
    start = float(switch.get("start", 0.35))
    max_cash = float(switch.get("max_cash", 1.0))
    cash_switch_weight = _clamp01((p_crash_market - start) / start) * max_cash if start > 0 else 0.0
    invested_target = max(0.0, 1.0 - cash_switch_weight)

    sector_keys = [
        row["sector_key"]
        for row in db.fetch_all(conn, "select distinct sector_key from sector_portfolio_snapshot order by sector_key")
    ]
    sleeves: dict[str, dict[str, Any]] = {}
    fits: dict[str, float] = {}
    for sector_key in sector_keys:
        snap = latest_subportfolio(conn, sector_key)
        if not snap:
            continue
        sleeves[sector_key] = snap
        probs = regime.get(sector_key) or market_probs
        fits[sector_key] = _clamp01(1.0 - float((probs or {}).get("crashing", 0.0)))

    weights = sector_weights(fits, invested_target, cfg)

    holdings: list[dict[str, Any]] = []
    for sector_key, sector_weight in sorted(weights.items(), key=lambda kv: -kv[1]):
        sleeve = sleeves[sector_key]["payload"]
        for h in sleeve.get("holdings") or []:
            master_weight = round(sector_weight * float(h["weight"]), 8)
            if master_weight <= 0:
                continue
            holdings.append({
                "ticker": h["ticker"],
                "name": h.get("name"),
                "sector_key": sector_key,
                "weight": master_weight,
                "sector_weight": sector_weight,
                "sleeve_weight": h["weight"],
                "catch_score": h.get("catch_score"),
                "price_at_inception": h.get("price_at_inception"),
            })
    holdings.sort(key=lambda h: -h["weight"])

    actual_invested = round(sum(h["weight"] for h in holdings), 8)
    return {
        "as_of": str(as_of),
        "registry_version": f"{MASTER_VERSION_PREFIX}{cfg.get('version')}",
        "type": "master",
        "cash_weight": max(0.0, round(1.0 - actual_invested, 8)),
        "cash_switch_weight": round(cash_switch_weight, 8),
        "p_crash_market": p_crash_market,
        "sector_weights": weights,
        "sector_fits": {k: round(v, 4) for k, v in fits.items()},
        "holdings": holdings,
        "counts": {"sectors": len(weights), "holdings": len(holdings)},
        "note": (
            "Master assembly: sector weights pro-rata to regime fit (1 - P_crash_sector) "
            "under sector cap; market cash switch sets total invested fraction. Sleeves "
            "themselves are pre-regime and fully invested."
        ),
    }


def persist_master(conn, payload: dict[str, Any]) -> int:
    as_of = date.fromisoformat(payload["as_of"])
    by_ticker = {
        r["ticker"]: r["company_id"]
        for r in db.fetch_all(conn, "select ticker, company_id from company where ticker is not null")
    }
    for h in payload["holdings"]:
        h.setdefault("company_id", by_ticker.get(h["ticker"]))
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into portfolio_snapshot (as_of, registry_version, cash_weight, payload)
            values (%s, %s, %s, %s)
            on conflict (as_of, registry_version) do update set
              cash_weight = excluded.cash_weight,
              payload = excluded.payload,
              created_at = now()
            returning snapshot_id
            """,
            (as_of, payload["registry_version"], payload["cash_weight"], Jsonb(payload)),
        )
        returned = cur.fetchone()
        snapshot_id = int(returned["snapshot_id"] if isinstance(returned, dict) else returned[0])
        cur.execute("delete from portfolio_holding where snapshot_id = %s", (snapshot_id,))
        cur.executemany(
            """
            insert into portfolio_holding
              (snapshot_id, ticker, company_id, weight, composite, ev_return, rationale)
            values (%s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    snapshot_id,
                    h["ticker"],
                    h.get("company_id") or h["ticker"],
                    h["weight"],
                    h.get("catch_score"),
                    None,
                    Jsonb(h),
                )
                for h in payload["holdings"]
            ],
        )
    conn.commit()
    return snapshot_id


def latest_master(conn) -> dict[str, Any] | None:
    row = db.fetch_one(
        conn,
        """
        select snapshot_id, as_of, registry_version, cash_weight, payload, created_at
          from portfolio_snapshot
         where registry_version like 'master-%'
         order by as_of desc, created_at desc limit 1
        """,
    )
    return dict(row) if row else None
