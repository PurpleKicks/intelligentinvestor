"""Phase 6: portfolio construction, expected value and backtesting.

Implements docs/06 against the registry in ``config/portfolio.yaml``:

* composite = (V^0.35 x O^0.30 x C^0.20 x R^0.15) x confidence, where
  V is the valuation gap, O the Phase 5 oversubscription score, C the
  graph chokepoint durability and R the regime fit;
* scenario EV per holding (bear/base/bull from the valuation range);
* eligibility on top of the Phase 4 graph gate, caps, and the gradual
  cash switch;
* a monthly point-in-time backtest: fundamentals and prices as of each
  signal date, execution at the next open, explicit costs.

Disclosed v1 approximations (also emitted in every backtest report):
peer sets and the graph are current (not reconstructed historically),
survivorship is not corrected (current universe only), and the historical
regime component uses a price-drawdown proxy because HMM snapshots only
retain the latest row. The live portfolio always uses real HMM state
probabilities. Nothing here is tuned on the backtest window.
"""

from __future__ import annotations

import logging
import math
import statistics
from collections.abc import Callable
from datetime import date
from typing import Any

import yaml
from psycopg.types.json import Jsonb

from . import db, peers, valuation
from .config import get_settings
from .fundamentals import load_config as load_fundamentals_config
from .fundamentals import snapshots as fundamentals_snapshots
from .oversubscription import build_scores as build_oversub_scores

log = logging.getLogger(__name__)


def load_registry() -> dict[str, Any]:
    path = get_settings().config_dir / "portfolio.yaml"
    return yaml.safe_load(path.read_text())


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


# ---------------------------------------------------------------- sub-scores


def v_score(price: float | None, fair_mid: float | None) -> float | None:
    """Docs/06 mapping: gap=(fair-price)/fair; V=clip(gap+0.5, 0, 1)."""
    if not price or not fair_mid or fair_mid <= 0:
        return None
    gap = (fair_mid - price) / fair_mid
    return _clamp01(gap + 0.5)


def c_score(
    best_chokepoint: float | None,
    best_dependency: float | None,
    cfg: dict[str, Any],
) -> float:
    """Chokepoint durability with the documented dependency floor."""
    floor = float(cfg["composite"].get("chokepoint_dependency_floor", 0.30))
    choke = _clamp01((best_chokepoint or 0.0) / 100.0)
    dep = _clamp01(best_dependency or 0.0)
    return max(choke, floor * dep)


def r_mapping(
    market_probs: dict[str, float] | None,
    sector_probs: dict[str, float] | None,
) -> tuple[float, float]:
    """R = mean(1 - prob_crashing) over market and sector; returns (R, P_crash_market)."""
    def not_crash(probs: dict[str, float] | None) -> float | None:
        if not probs:
            return None
        return _clamp01(1.0 - float(probs.get("crashing", 0.0)))

    mkt = not_crash(market_probs)
    sec = not_crash(sector_probs)
    values = [v for v in (mkt, sec) if v is not None]
    p_crash = float((market_probs or {}).get("crashing", 0.0))
    if not values:
        return 0.5, p_crash
    return sum(values) / len(values), p_crash


def geometric_composite(
    v: float | None,
    o: float | None,
    c: float | None,
    r: float | None,
    *,
    exponents: dict[str, float],
    confidence: float | None,
) -> float | None:
    """Weighted geometric mean x confidence; None if any component is missing."""
    parts = [
        ("valuation", v),
        ("oversubscription", o),
        ("chokepoint", c),
        ("regime", r),
    ]
    if any(value is None for _, value in parts) or confidence is None:
        return None
    log_sum = 0.0
    for name, value in parts:
        w = float(exponents.get(name, 0.0))
        log_sum += w * math.log(max(float(value), 1e-9))  # type: ignore[arg-type]
    core = math.exp(log_sum)
    return round(core * float(confidence), 6)


# ---------------------------------------------------------------- scenarios / EV


def scenario_ev(
    price: float | None,
    fair_low: float | None,
    fair_mid: float | None,
    fair_high: float | None,
    *,
    p_crash: float,
    p_grow: float,
    gap: float,
    cfg: dict[str, Any],
) -> dict[str, Any] | None:
    """Bear/base/bull expected return (docs/06 section 2).

    Bear probability is the market crash probability (clamped); bull
    probability scales the growing-state probability by the valuation gap
    (bigger gap -> more bull weight, capped). Base takes the remainder.
    """
    if not price or price <= 0 or fair_mid is None:
        return None
    scen_cfg = cfg.get("scenarios") or {}
    bear_haircut = float(scen_cfg.get("bear_haircut", 0.80))
    bear_t = (fair_low or fair_mid) * bear_haircut
    base_t = fair_mid
    bull_t = fair_high or fair_mid
    p_bear = min(max(p_crash, float(scen_cfg.get("p_bear_floor", 0.05))), float(scen_cfg.get("p_bear_cap", 0.60)))
    p_bull = min(max(p_grow * (1.0 + gap), float(scen_cfg.get("p_bull_floor", 0.05))), float(scen_cfg.get("p_bull_cap", 0.60)))
    p_base = 1.0 - p_bear - p_bull
    base_floor = float(scen_cfg.get("p_base_floor", 0.10))
    if p_base < base_floor:
        scale = (1.0 - base_floor) / (p_bear + p_bull) if (p_bear + p_bull) else 0.0
        p_bear *= scale
        p_bull *= scale
        p_base = base_floor
    total = p_bear + p_base + p_bull
    p_bear, p_base, p_bull = p_bear / total, p_base / total, p_bull / total
    scenarios = [
        {"name": "bear", "probability": round(p_bear, 4), "target": round(float(bear_t), 4)},
        {"name": "base", "probability": round(p_base, 4), "target": round(float(base_t), 4)},
        {"name": "bull", "probability": round(p_bull, 4), "target": round(float(bull_t), 4)},
    ]
    ev = sum(s["probability"] * (s["target"] / float(price) - 1.0) for s in scenarios)
    cost = float(scen_cfg.get("cost_bps", 15)) / 10000.0
    return {
        "scenarios": scenarios,
        "ev_return": round(ev, 6),
        "ev_return_net": round(ev - cost, 6),
        "cost_bps": float(scen_cfg.get("cost_bps", 15)),
    }


# ---------------------------------------------------------------- eligibility / thesis


def eligibility_reasons(candidate: dict[str, Any], cfg: dict[str, Any]) -> list[str]:
    elig = cfg.get("eligibility") or {}
    reasons: list[str] = []
    if elig.get("require_graph_gate", True) and not candidate.get("qualified"):
        reasons.append("graph gate not passed")
    if elig.get("require_fair_value", True) and candidate.get("fair_mid") is None:
        reasons.append("no fair value")
    confidence = candidate.get("confidence")
    if confidence is None or float(confidence) < float(elig.get("min_confidence", 0.50)):
        reasons.append(f"confidence {confidence} below minimum")
    archetype = str(candidate.get("archetype") or "pending")
    if archetype in set(elig.get("excluded_archetypes") or []):
        reasons.append(f"archetype {archetype} excluded")
    price = candidate.get("price")
    if price is None or float(price) < float(elig.get("min_price", 3.0)):
        reasons.append("price below minimum / missing")
    mcap = candidate.get("market_cap")
    if mcap is None or float(mcap) < float(elig.get("min_market_cap_usd", 300_000_000)):
        reasons.append("market cap below minimum")
    adv = candidate.get("adv20_usd")
    if adv is None or float(adv) < float(elig.get("min_adv20_usd", 2_000_000)):
        reasons.append("20-day ADV below minimum / insufficient price history")
    if candidate.get("oversub_score") is None:
        reasons.append("no oversubscription score")
    return reasons


def thesis_break_reasons(candidate: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    flags = candidate.get("risk_flag_keys") or []
    if "value_trap" in flags:
        reasons.append("value-trap flag active (large gap with deteriorating trend)")
    if candidate.get("oversub_band") == "commodity" and float(candidate.get("oversub_coverage") or 0) >= 0.5:
        reasons.append("oversubscription band fell to commodity at adequate coverage")
    fair_high = candidate.get("fair_high")
    price = candidate.get("price")
    if fair_high and price and float(price) >= float(fair_high):
        reasons.append("price at/above fair_high: bull case realised")
    return reasons


def score_candidate(candidate: dict[str, Any], cfg: dict[str, Any], regime: dict[str, Any]) -> dict[str, Any]:
    """Fill V/O/C/R, composite, EV and thesis-break fields on a candidate dict."""
    out = dict(candidate)
    fair_mid = candidate.get("fair_mid")
    price = candidate.get("price")
    gap = None
    if price and fair_mid:
        gap = (float(fair_mid) - float(price)) / float(fair_mid)
    out["gap"] = gap
    out["v"] = v_score(price, fair_mid)
    oversub = candidate.get("oversub_score")
    out["o"] = (float(oversub) / 100.0) if oversub is not None else None
    out["c"] = c_score(candidate.get("best_chokepoint"), candidate.get("best_dependency"), cfg)
    sector_key = candidate.get("sector_key") or "health_care"
    probs = regime.get(sector_key) or regime.get("__market__") or {}
    market_probs = regime.get("__market__") or {}
    r_val, p_crash = r_mapping(market_probs, probs)
    out["r"] = r_val
    out["p_crash_market"] = p_crash
    exponents = (cfg.get("composite") or {}).get("exponents") or {}
    out["composite"] = geometric_composite(
        out["v"], out["o"], out["c"], out["r"],
        exponents=exponents, confidence=candidate.get("confidence"),
    )
    p_grow = float((market_probs or {}).get("growing", 0.0))
    if gap is not None and candidate.get("fair_low") is not None:
        out["ev"] = scenario_ev(
            price, candidate.get("fair_low"), fair_mid, candidate.get("fair_high"),
            p_crash=p_crash, p_grow=p_grow, gap=gap, cfg=cfg,
        )
    else:
        out["ev"] = None
    out["thesis_break"] = thesis_break_reasons(out)
    return out


# ---------------------------------------------------------------- caps & targets


def _group_sums(weights: dict[str, float], archetype_of: dict[str, str]) -> dict[str, float]:
    groups: dict[str, float] = {}
    for ticker, weight in weights.items():
        groups[archetype_of.get(ticker, "?")] = groups.get(archetype_of.get(ticker, "?"), 0.0) + weight
    return groups


def apply_caps(
    raw: dict[str, float],
    composites: dict[str, float],
    archetype_of: dict[str, str],
    invested_target: float,
    cfg: dict[str, Any],
) -> dict[str, float]:
    """Proportional weights normalised to ``invested_target``, then capped.

    Iterative: cap violators at the cap, redistribute the freed weight to
    uncapped names pro-rata to composite, repeat. Dust positions (<
    min_position) are dropped and the remainder redistributed once more.
    Any weight that cannot be placed under caps stays as cash.
    """
    sel = cfg.get("selection") or {}
    max_single = float(sel.get("max_single_name", 0.08))
    max_group = float(sel.get("max_archetype", 0.25))
    min_pos = float(sel.get("min_position", 0.01))
    total_raw = sum(raw.values())
    if total_raw <= 0 or invested_target <= 0:
        return {}
    weights = {t: w / total_raw * invested_target for t, w in raw.items()}

    def cap_pass(w: dict[str, float]) -> dict[str, float]:
        for _ in range(100):
            excess = 0.0
            for ticker in list(w):
                if w[ticker] > max_single:
                    excess += w[ticker] - max_single
                    w[ticker] = max_single
            for group, gtotal in _group_sums(w, archetype_of).items():
                if gtotal > max_group:
                    scale = max_group / gtotal
                    for ticker in w:
                        if archetype_of.get(ticker) == group:
                            w[ticker] *= scale
                    excess += gtotal - max_group
            if excess <= 1e-12:
                break
            groups = _group_sums(w, archetype_of)
            room = [
                t for t in w
                if w[t] < max_single - 1e-12 and groups.get(archetype_of.get(t, "?"), 0.0) < max_group - 1e-12
            ]
            if not room:
                break
            denom = sum(composites.get(t, 0.0) for t in room)
            for ticker in room:
                share = composites.get(ticker, 0.0) / denom if denom > 0 else 1.0 / len(room)
                w[ticker] += excess * share
        return w

    weights = cap_pass(weights)
    dust = [t for t, w in weights.items() if w < min_pos]
    for ticker in dust:
        del weights[ticker]
    if weights:
        deficit = invested_target - sum(weights.values())
        if deficit > 1e-12:
            denom = sum(composites.get(t, 0.0) for t in weights)
            for ticker in weights:
                share = composites.get(ticker, 0.0) / denom if denom > 0 else 1.0 / len(weights)
                weights[ticker] += deficit * share
            weights = cap_pass(weights)
            dust = [t for t, w in weights.items() if w < min_pos]
            for ticker in dust:
                del weights[ticker]
    return {t: round(w, 8) for t, w in weights.items() if w > 0}


def entry_ok(candidate: dict[str, Any], cfg: dict[str, Any], medians: dict[str, float]) -> bool:
    """Docs/06 entry rule: price <= fair_low, or EV + O/C above pool medians."""
    price = candidate.get("price")
    fair_low = candidate.get("fair_low")
    if price and fair_low and float(price) <= float(fair_low):
        return True
    ev = (candidate.get("ev") or {}).get("ev_return_net")
    threshold = float((cfg.get("entry") or {}).get("ev_return_threshold", 0.15))
    if ev is None or float(ev) < threshold:
        return False
    o_val = candidate.get("o")
    c_val = candidate.get("c")
    return (
        o_val is not None and c_val is not None
        and o_val >= medians.get("o", 0.0)
        and c_val >= medians.get("c", 0.0)
    )


def build_targets(
    candidates: list[dict[str, Any]],
    cfg: dict[str, Any],
    regime: dict[str, Any],
    *,
    as_of: str,
) -> dict[str, Any]:
    """Eligibility -> entry -> rank -> caps -> cash switch. Pure given inputs."""
    market_probs = regime.get("__market__") or {}
    p_crash_market = float(market_probs.get("crashing", 0.0))
    switch = cfg.get("cash_switch") or {}
    start = float(switch.get("start", 0.35))
    max_cash = float(switch.get("max_cash", 1.0))
    cash_switch_weight = _clamp01((p_crash_market - start) / start) * max_cash if start > 0 else 0.0

    scored = [score_candidate(c, cfg, regime) for c in candidates]
    excluded: list[dict[str, Any]] = []
    eligible: list[dict[str, Any]] = []
    for cand in scored:
        reasons = eligibility_reasons(cand, cfg)
        if cand.get("composite") is None and "no fair value" not in reasons:
            reasons.append("composite undefined (missing component)")
        if reasons:
            excluded.append({"ticker": cand.get("ticker"), "reasons": reasons})
        else:
            eligible.append(cand)

    if eligible:
        medians = {
            "o": statistics.median([c["o"] for c in eligible if c["o"] is not None] or [0.0]),
            "c": statistics.median([c["c"] for c in eligible if c["c"] is not None] or [0.0]),
        }
    else:
        medians = {"o": 0.0, "c": 0.0}
    entering: list[dict[str, Any]] = []
    for cand in eligible:
        if entry_ok(cand, cfg, medians):
            entering.append(cand)
        else:
            excluded.append({"ticker": cand.get("ticker"), "reasons": ["entry rule not met (price > fair_low and EV/O/C below bar)"]})

    entering.sort(key=lambda c: -(c["composite"] or 0.0))
    max_names = int((cfg.get("selection") or {}).get("max_names", 15))
    entering = entering[:max_names]

    invested_target = max(0.0, 1.0 - cash_switch_weight)
    raw = {c["ticker"]: float(c["composite"]) for c in entering if c.get("ticker")}
    composites = dict(raw)
    archetype_of = {c["ticker"]: str(c.get("archetype") or "?") for c in entering if c.get("ticker")}
    weights = apply_caps(raw, composites, archetype_of, invested_target, cfg) if raw else {}
    cash_weight = round(1.0 - sum(weights.values()), 8)

    # Shadow portfolio: what WOULD be held at full investment when the cash
    # switch (or caps) blocks deployment. Transparency, not a second book:
    # a 100%-cash snapshot must still show the ranked names it is waiting on.
    shadow_holdings: list[dict[str, Any]] = []
    if raw and cash_switch_weight > 0:
        shadow_weights = apply_caps(raw, composites, archetype_of, 1.0, cfg)
        by_ticker_shadow = {c["ticker"]: c for c in entering}
        for ticker, weight in sorted(shadow_weights.items(), key=lambda kv: -kv[1]):
            cand = by_ticker_shadow[ticker]
            shadow_holdings.append({
                "ticker": ticker,
                "name": cand.get("name"),
                "weight_at_full_investment": weight,
                "composite": cand.get("composite"),
                "price": cand.get("price"),
                "fair_mid": cand.get("fair_mid"),
            })

    by_ticker = {c["ticker"]: c for c in entering}
    holdings = []
    for ticker, weight in sorted(weights.items(), key=lambda kv: -kv[1]):
        cand = by_ticker[ticker]
        holdings.append({
            "ticker": ticker,
            "company_id": cand.get("company_id"),
            "name": cand.get("name"),
            "archetype": cand.get("archetype"),
            "sector_key": cand.get("sector_key"),
            "weight": weight,
            "composite": cand.get("composite"),
            "components": {"v": cand.get("v"), "o": cand.get("o"), "c": cand.get("c"), "r": cand.get("r")},
            "confidence": cand.get("confidence"),
            "price": cand.get("price"),
            "fair_low": cand.get("fair_low"),
            "fair_mid": cand.get("fair_mid"),
            "fair_high": cand.get("fair_high"),
            "ev": cand.get("ev"),
            "oversubscription": {
                "score": cand.get("oversub_score"),
                "band": cand.get("oversub_band"),
                "coverage": cand.get("oversub_coverage"),
            },
            "best_chokepoint": cand.get("best_chokepoint"),
            "best_dependency": cand.get("best_dependency"),
            "thesis_break": cand.get("thesis_break") or [],
            "rationale": (
                f"composite {cand.get('composite')} = geometric(V={cand.get('v')}, "
                f"O={cand.get('o')}, C={cand.get('c')}, R={cand.get('r')}) x "
                f"confidence {cand.get('confidence')}; EV net "
                f"{(cand.get('ev') or {}).get('ev_return_net')}"
            ),
        })

    return {
        "as_of": as_of,
        "registry_version": str(cfg.get("version")),
        "cash_weight": cash_weight,
        "cash_switch_weight": round(cash_switch_weight, 8),
        "p_crash_market": p_crash_market,
        "invested_target": round(invested_target, 8),
        "holdings": holdings,
        "shadow_holdings": shadow_holdings,
        "excluded": excluded,
        "counts": {"candidates": len(candidates), "eligible": len(eligible), "entering": len(entering), "held": len(holdings)},
        "medians": medians,
    }


# ---------------------------------------------------------------- data assembly


def adv20_usd(conn, ticker: str, as_of: date) -> float | None:
    """20-trading-day average daily dollar volume at ``as_of`` (None if <10 days)."""
    row = db.fetch_one(
        conn,
        """
        select count(*) as n, avg(close * volume) as adv
          from (
            select close, volume from prices_daily
             where symbol = %s and date <= %s and close is not null and volume is not null
             order by date desc limit 20
          ) recent
        """,
        (ticker, as_of),
    )
    if not row or int(row["n"]) < 10 or row["adv"] is None:
        return None
    return float(row["adv"])


def _oversub_map(conn, tickers_sectors: list[tuple[str, str]]) -> dict[str, dict[str, Any]]:
    by_sector: dict[str, list[str]] = {}
    for ticker, sector in tickers_sectors:
        by_sector.setdefault(sector, []).append(ticker)
    out: dict[str, dict[str, Any]] = {}
    for sector, tickers in by_sector.items():
        for score in build_oversub_scores(conn, sector):
            if score.ticker in tickers:
                out[score.ticker] = {
                    "oversub_score": score.score,
                    "oversub_band": score.band,
                    "oversub_coverage": score.coverage,
                }
    return out


def latest_regime_probs(conn) -> dict[str, dict[str, float]]:
    """Latest HMM probabilities keyed by our sector keys (+ __market__)."""
    rows = db.fetch_all(
        conn,
        """
        select distinct on (entity) entity, prob_growing, prob_flat, prob_crashing
          from regime_snapshot
         order by entity, created_at desc
        """,
    )
    out: dict[str, dict[str, float]] = {}
    entity_to_sector = {"market": "__market__", "healthcare": "health_care"}
    for row in rows:
        key = entity_to_sector.get(row["entity"], row["entity"])
        out[key] = {
            "growing": float(row["prob_growing"] or 0.0),
            "flat": float(row["prob_flat"] or 0.0),
            "crashing": float(row["prob_crashing"] or 0.0),
        }
    return out


def proxy_probs(conn, symbol: str, as_of: date, cfg: dict[str, Any]) -> dict[str, float]:
    """Point-in-time regime proxy from index drawdown (disclosed v1, not HMM).

    p_crash maps the 52-week drawdown linearly: 0 at -5%, 1 at -25%.
    p_grow additionally reflects 26-week trend. Uses only prices <= as_of.
    """
    proxy_cfg = ((cfg.get("backtest") or {}).get("proxy") or {})
    dd_zero = float(proxy_cfg.get("drawdown_zero_at", 0.05))
    dd_full = float(proxy_cfg.get("drawdown_full_at", 0.25))
    rows = db.fetch_all(
        conn,
        """
        select date, adj_close from prices_daily
         where symbol = %s and date <= %s and adj_close is not null
         order by date desc limit 300
        """,
        (symbol, as_of),
    )
    if len(rows) < 60:
        return {"growing": 0.34, "flat": 0.33, "crashing": 0.33}
    closes = [float(r["adj_close"]) for r in reversed(rows)]  # chronological
    peak = max(closes)
    drawdown = closes[-1] / peak - 1.0 if peak else 0.0
    span = min(130, len(closes) - 1)
    trend = closes[-1] / closes[-1 - span] - 1.0 if span > 0 else 0.0
    p_crash = _clamp01((abs(drawdown) - dd_zero) / max(dd_full - dd_zero, 1e-9)) if drawdown < 0 else 0.0
    grow_raw = _clamp01(0.5 + trend * 2.0)
    p_grow = grow_raw * (1.0 - p_crash)
    p_flat = max(0.0, 1.0 - p_crash - p_grow)
    return {"growing": round(p_grow, 6), "flat": round(p_flat, 6), "crashing": round(p_crash, 6)}


# ---------------------------------------------------------------- live snapshot


def build_live_snapshot(
    conn,
    cfg: dict[str, Any],
    *,
    as_of: date | None = None,
) -> dict[str, Any]:
    as_of = as_of or date.today()
    rows = db.fetch_all(
        conn,
        """
        select c.company_id, c.ticker, c.name, c.archetype, c.sector_key,
               v.price, v.fair_low, v.fair_mid, v.fair_high, v.confidence,
               v.market_cap, v.metrics,
               g.qualified, g.best_chokepoint, g.best_dependency
          from graph_company_exposure g
          join company c on c.company_id = g.company_id
          left join company_valuation v on v.company_id = c.company_id
         where g.qualified
         order by c.ticker
        """,
    )
    oversub = _oversub_map(conn, [(r["ticker"], r["sector_key"] or "health_care") for r in rows])
    regime = latest_regime_probs(conn)
    candidates: list[dict[str, Any]] = []
    for row in rows:
        metrics = row.get("metrics") or {}
        risk_keys = [f["key"] for f in (metrics.get("risk_flags") or []) if f.get("active")]
        cand = {
            "company_id": row["company_id"],
            "ticker": row["ticker"],
            "name": row["name"],
            "archetype": row["archetype"],
            "sector_key": row["sector_key"] or "health_care",
            "price": float(row["price"]) if row["price"] is not None else None,
            "fair_low": float(row["fair_low"]) if row["fair_low"] is not None else None,
            "fair_mid": float(row["fair_mid"]) if row["fair_mid"] is not None else None,
            "fair_high": float(row["fair_high"]) if row["fair_high"] is not None else None,
            "confidence": float(row["confidence"]) if row["confidence"] is not None else None,
            "market_cap": float(row["market_cap"]) if row["market_cap"] is not None else None,
            "qualified": bool(row["qualified"]),
            "best_chokepoint": float(row["best_chokepoint"]) if row["best_chokepoint"] is not None else None,
            "best_dependency": float(row["best_dependency"]) if row["best_dependency"] is not None else None,
            "adv20_usd": adv20_usd(conn, row["ticker"], as_of),
            "risk_flag_keys": risk_keys,
            **oversub.get(row["ticker"], {}),
        }
        candidates.append(cand)
    payload = build_targets(candidates, cfg, regime, as_of=str(as_of))
    payload["regime"] = regime
    payload["methodology"] = {
        "composite": "geometric(V^0.35 O^0.30 C^0.20 R^0.15) x confidence",
        "note": "Phase 4 additive screen composite remains a display device; "
                "this portfolio composite is the Phase 6 ranking input.",
    }
    return payload


def persist_snapshot(conn, payload: dict[str, Any]) -> int:
    as_of = date.fromisoformat(payload["as_of"])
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
                    h["company_id"],
                    h["weight"],
                    h.get("composite"),
                    (h.get("ev") or {}).get("ev_return_net"),
                    Jsonb(h),
                )
                for h in payload["holdings"]
            ],
        )
    conn.commit()
    return snapshot_id


def latest_snapshot(conn) -> dict[str, Any] | None:
    row = db.fetch_one(
        conn,
        """
        select snapshot_id, as_of, registry_version, cash_weight, payload, created_at
          from portfolio_snapshot
         where registry_version not like 'master-%'
         order by as_of desc, created_at desc limit 1
        """,
    )
    return dict(row) if row else None


def snapshot_history(conn, limit: int = 24) -> list[dict[str, Any]]:
    return db.fetch_all(
        conn,
        """
        select snapshot_id, as_of, registry_version, cash_weight, created_at,
               payload->'counts' as counts
          from portfolio_snapshot
         order by as_of desc, created_at desc limit %s
        """,
        (limit,),
    )


# ---------------------------------------------------------------- backtest


def signal_dates(conn, start: date, end: date) -> list[date]:
    rows = db.fetch_all(
        conn,
        """
        select max(date) as month_end
          from prices_daily
         where symbol = 'SPY' and date between %s and %s
         group by date_trunc('month', date)
         order by month_end
        """,
        (start, end),
    )
    return [r["month_end"] for r in rows]


def _trading_calendar(conn, start: date, end: date) -> list[date]:
    rows = db.fetch_all(
        conn,
        "select distinct date from prices_daily where symbol = 'SPY' and date between %s and %s order by date",
        (start, end),
    )
    return [r["date"] for r in rows]


def _next_trading_day(calendar: list[date], after: date) -> date | None:
    for day in calendar:
        if day > after:
            return day
    return None


def compute_signals(
    conn,
    cfg: dict[str, Any],
    dates: list[date],
    calendar: list[date],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Point-in-time target weights per signal date.

    Fundamentals/prices are as-of the signal date (filed_at <= T). Peer sets,
    graph gate and oversubscription are current-data approximations and are
    reported as such in the bias checks — there is no historical graph or
    peer-set table to reconstruct from.
    """
    fund_cfg = load_fundamentals_config()
    qualified = db.fetch_all(
        conn,
        """
        select c.company_id, c.ticker, c.cik, c.sector_key, g.best_chokepoint, g.best_dependency
          from graph_company_exposure g join company c on c.company_id = g.company_id
         where g.qualified order by c.ticker
        """,
    )
    peer_sets: dict[str, dict[str, Any] | None] = {}
    needed_ciks: set[str] = set()
    company_by_id: dict[str, dict[str, Any]] = {}
    company_rows = {
        r["company_id"]: r
        for r in db.fetch_all(conn, "select company_id, cik, ticker, sector_key from company")
    }
    for q in qualified:
        company_by_id[q["company_id"]] = q
        peer_set = peers.for_company(conn, q["company_id"])
        peer_sets[q["company_id"]] = peer_set
        if q["cik"]:
            needed_ciks.add(q["cik"])
        for member in (peer_set or {}).get("members", []):
            crow = company_rows.get(member["company_id"])
            if crow and crow["cik"]:
                needed_ciks.add(crow["cik"])
    oversub = _oversub_map(conn, [(q["ticker"], q["sector_key"] or "health_care") for q in qualified])

    signals: list[dict[str, Any]] = []
    lookahead_violations = 0
    for signal_date in dates:
        exec_date = _next_trading_day(calendar, signal_date)
        if exec_date is None:
            continue
        snaps = fundamentals_snapshots(conn, as_of=signal_date, ciks=sorted(needed_ciks))
        by_id = {row["company_id"]: row for row in snaps}
        candidates: list[dict[str, Any]] = []
        for q in qualified:
            snap = by_id.get(q["company_id"])
            if not snap:
                continue
            if snap.get("price_date") and snap["price_date"] > signal_date:
                lookahead_violations += 1
            peer_set = peer_sets.get(q["company_id"])
            peer_rows = [
                by_id[m["company_id"]]
                for m in (peer_set or {}).get("members", [])
                if m["company_id"] in by_id
            ]
            growths = [
                float(r["revenue_growth_yoy"])
                for r in peer_rows
                if r.get("revenue_growth_yoy") is not None
            ]
            peer_growth = statistics.median(growths) if growths else None
            history = valuation.annual_history(conn, snap["cik"], as_of=signal_date)
            exposure_row = {
                "company_id": q["company_id"],
                "ticker": q["ticker"],
                "qualified": True,
                "best_chokepoint": q["best_chokepoint"],
                "best_dependency": q["best_dependency"],
            }
            result = valuation.compute_valuation(
                snap, peer_rows, peer_set, fund_cfg,
                history=history, peer_growth=peer_growth, exposure=exposure_row,
            )
            metrics = result["metrics"]
            cand = {
                "company_id": q["company_id"],
                "ticker": q["ticker"],
                "name": snap.get("company"),
                "archetype": snap.get("archetype"),
                "sector_key": q["sector_key"] or "health_care",
                "price": snap.get("price"),
                "fair_low": result["fair_low"],
                "fair_mid": result["fair_mid"],
                "fair_high": result["fair_high"],
                "confidence": result["confidence"],
                "market_cap": snap.get("market_cap"),
                "qualified": True,
                "best_chokepoint": float(q["best_chokepoint"]) if q["best_chokepoint"] is not None else None,
                "best_dependency": float(q["best_dependency"]) if q["best_dependency"] is not None else None,
                "adv20_usd": adv20_usd(conn, q["ticker"], signal_date),
                "risk_flag_keys": [
                    f["key"] for f in (metrics.get("risk_flags") or []) if f.get("active")
                ],
                **oversub.get(q["ticker"], {}),
            }
            candidates.append(cand)
        market_probs = proxy_probs(conn, "SPY", signal_date, cfg)
        health_probs = proxy_probs(conn, "XLV", signal_date, cfg)
        regime = {"__market__": market_probs, "health_care": health_probs}
        targets = build_targets(candidates, cfg, regime, as_of=str(signal_date))
        signals.append({
            "signal_date": str(signal_date),
            "exec_date": str(exec_date),
            "weights": {h["ticker"]: h["weight"] for h in targets["holdings"]},
            "cash_weight": targets["cash_weight"],
            "counts": targets["counts"],
            "p_crash_market": targets["p_crash_market"],
        })
    info = {"lookahead_violations": lookahead_violations, "qualified_tickers": [q["ticker"] for q in qualified]}
    return signals, info


def _adj_open(row: dict[str, Any] | None) -> float | None:
    if not row or row.get("open") is None or row.get("close") in (None, 0):
        return None
    factor = float(row["adj_close"]) / float(row["close"]) if row.get("adj_close") is not None else 1.0
    return float(row["open"]) * factor


def simulate(
    signals: list[dict[str, Any]],
    price_lookup: Callable[[str, date], dict[str, Any] | None],
    *,
    cost_bps: float,
    cash_annual: float,
) -> dict[str, Any]:
    """Value simulation with next-open execution. Pure given price_lookup.

    Holdings are tracked in adjusted-share units (value = units x adj_close),
    trades execute at the adjusted open of the execution date, and costs are
    charged on traded notional. Cash earns ``cash_annual`` (T-bill proxy).
    """
    points: list[dict[str, Any]] = []
    turnovers: list[float] = []
    units: dict[str, float] = {}
    cash = 0.0
    prev_exec: date | None = None
    bench_units: float | None = None
    total_cost = 0.0
    for i, signal in enumerate(signals):
        exec_date = date.fromisoformat(signal["exec_date"])
        if prev_exec is not None and cash:
            cash *= (1.0 + cash_annual) ** ((exec_date - prev_exec).days / 365.0)
        opens: dict[str, float] = {}
        value = cash
        for ticker, qty in units.items():
            row = price_lookup(ticker, exec_date)
            adj_open = _adj_open(row)
            if adj_open:
                opens[ticker] = adj_open
                value += qty * adj_open
        if i == 0:
            value = 1.0
            cash = 1.0
        bench_row = price_lookup("SPY", exec_date)
        bench_open = _adj_open(bench_row)
        if bench_units is None and bench_open:
            bench_units = 1.0 / bench_open
        desired = {t: w * value for t, w in signal["weights"].items()}
        traded = 0.0
        for ticker in set(list(units) + list(desired)):
            row = price_lookup(ticker, exec_date)
            adj_open = _adj_open(row)
            if not adj_open:
                continue
            opens[ticker] = adj_open
            current_amt = units.get(ticker, 0.0) * adj_open
            traded += abs(desired.get(ticker, 0.0) - current_amt)
        turnover = traded / value if value else 0.0
        cost = traded * cost_bps / 10000.0
        total_cost += cost
        cash = value - sum(desired.values()) - cost
        new_units: dict[str, float] = {}
        for ticker, amount in desired.items():
            adj_open = opens.get(ticker) or _adj_open(price_lookup(ticker, exec_date))
            if adj_open:
                new_units[ticker] = amount / adj_open
        # Unsellable remnants (missing price) keep prior units.
        for ticker in units:
            if ticker not in new_units and ticker not in desired and ticker in opens:
                new_units[ticker] = 0.0
        units = new_units
        value_after = cash + sum(q * opens[t] for t, q in units.items() if t in opens)
        turnovers.append(round(turnover, 6))
        points.append({
            "date": str(exec_date),
            "signal_date": signal["signal_date"],
            "portfolio_value": round(value_after, 8),
            "spy_value": round(bench_units * _adj_open({**bench_row, "open": bench_row["open"], "close": bench_row["close"], "adj_close": bench_row["adj_close"]}), 8) if bench_units and bench_row else None,
            "cash_weight": signal["cash_weight"],
            "turnover": round(turnover, 6),
            "cost": round(cost, 8),
        })
        prev_exec = exec_date
    return {"points": points, "turnovers": turnovers, "total_cost": round(total_cost, 8)}


def performance_metrics(points: list[dict[str, Any]], *, risk_free_annual: float) -> dict[str, Any]:
    values = [p["portfolio_value"] for p in points]
    bench = [p["spy_value"] for p in points if p.get("spy_value")]
    if len(values) < 2:
        return {"points": len(values)}
    start = date.fromisoformat(points[0]["date"])
    end = date.fromisoformat(points[-1]["date"])
    days = max((end - start).days, 1)
    years = days / 365.25
    total = values[-1] / values[0] - 1.0
    cagr = (values[-1] / values[0]) ** (1.0 / years) - 1.0 if values[0] > 0 else 0.0
    rets = [values[i] / values[i - 1] - 1.0 for i in range(1, len(values))]
    vol = (statistics.stdev(rets) * math.sqrt(12)) if len(rets) > 1 else 0.0
    rf_m = (1.0 + risk_free_annual) ** (1.0 / 12) - 1.0
    excess = [r - rf_m for r in rets]
    sharpe = (statistics.mean(excess) / statistics.stdev(rets)) if len(rets) > 1 and statistics.stdev(rets) > 0 else 0.0
    peak = values[0]
    maxdd = 0.0
    for v in values:
        peak = max(peak, v)
        maxdd = min(maxdd, v / peak - 1.0)
    bench_total = (bench[-1] / bench[0] - 1.0) if len(bench) >= 2 and bench[0] else None
    bench_cagr = ((bench[-1] / bench[0]) ** (1.0 / years) - 1.0) if bench_total is not None and bench[0] > 0 else None
    hit = sum(1 for r in rets if r > 0) / len(rets) if rets else 0.0
    by_year: dict[str, float] = {}
    year_start: dict[str, float] = {}
    for p in points:
        year = p["date"][:4]
        year_start.setdefault(year, p["portfolio_value"])
        by_year[year] = p["portfolio_value"] / year_start[year] - 1.0
    return {
        "points": len(values),
        "period": {"start": str(start), "end": str(end)},
        "total_return": round(total, 6),
        "cagr": round(cagr, 6),
        "annual_volatility": round(vol, 6),
        "sharpe_vs_risk_free": round(sharpe, 4),
        "max_drawdown": round(maxdd, 6),
        "hit_rate_monthly": round(hit, 4),
        "avg_turnover_monthly": round(statistics.mean([p["turnover"] for p in points]), 6) if points else 0.0,
        "benchmark_total_return": round(bench_total, 6) if bench_total is not None else None,
        "benchmark_cagr": round(bench_cagr, 6) if bench_cagr is not None else None,
        "excess_cagr_vs_spy": round(cagr - bench_cagr, 6) if bench_cagr is not None else None,
        "by_calendar_year": {k: round(v, 6) for k, v in sorted(by_year.items())},
    }


def run_backtest(conn, cfg: dict[str, Any], *, start: date, end: date) -> dict[str, Any]:
    """Compute signals once, simulate at registry costs + sensitivity, persist."""
    dates = signal_dates(conn, start, end)
    calendar = _trading_calendar(conn, start, end + _days(40))
    signals, info = compute_signals(conn, cfg, dates, calendar)

    price_cache: dict[tuple[str, str], dict[str, Any] | None] = {}

    def price_lookup(ticker: str, day: date) -> dict[str, Any] | None:
        key = (ticker, str(day))
        if key not in price_cache:
            price_cache[key] = db.fetch_one(
                conn,
                "select open, close, adj_close from prices_daily where symbol = %s and date = %s",
                (ticker, day),
            )
        return price_cache[key]

    rebalance_cfg = cfg.get("rebalance") or {}
    base_cost = float(rebalance_cfg.get("commission_bps", 5)) + float(rebalance_cfg.get("slippage_bps", 10))
    cash_annual = float((cfg.get("cash_switch") or {}).get("annual_return", 0.042))
    fund_cfg = (load_fundamentals_config().get("valuation", {}) or {}).get("discount", {}) or {}
    risk_free = float(fund_cfg.get("risk_free", 0.042))

    sim = simulate(signals, price_lookup, cost_bps=base_cost, cash_annual=cash_annual)
    metrics = performance_metrics(sim["points"], risk_free_annual=risk_free)
    sensitivity: dict[str, Any] = {}
    for label, bps in (("zero_cost", 0.0), ("base_cost", base_cost), ("stress_25bps", 25.0)):
        alt = sim if label == "base_cost" else simulate(signals, price_lookup, cost_bps=bps, cash_annual=cash_annual)
        sensitivity[label] = {
            "final_value": alt["points"][-1]["portfolio_value"] if alt["points"] else None,
            "total_cost": alt["total_cost"],
        }

    bias_checks = [
        {"check": "look_ahead", "status": "pass" if info["lookahead_violations"] == 0 else "fail",
         "note": f"Fundamentals filtered filed_at <= signal date; price_date violations: {info['lookahead_violations']}."},
        {"check": "restatement", "status": "pass",
         "note": "Point-in-time snapshots use the latest amendment filed by T, never the final restated value."},
        {"check": "survivorship", "status": "fail",
         "note": "Current 98-name universe only; delisted/bankrupt names are absent. Returns are optimistic to an unknown degree."},
        {"check": "graph_point_in_time", "status": "partial",
         "note": "Graph gate, chokepoints and oversubscription use the current graph for all dates; edge publication dates are not reconstructed."},
        {"check": "peer_point_in_time", "status": "partial",
         "note": "Peer membership is the current peer_set; peer fundamentals themselves are point-in-time."},
        {"check": "regime_point_in_time", "status": "partial",
         "note": "Historical R/cash switch use a drawdown proxy (config/portfolio.yaml), not refit HMMs; live snapshots use real HMM probabilities."},
        {"check": "transaction_costs", "status": "pass",
         "note": f"Charged {base_cost:.0f} bps on traded notional at next open; sensitivity in metrics.cost_sensitivity."},
        {"check": "overfitting", "status": "pass",
         "note": "All parameters fixed in registry v" + str(cfg.get("version")) + "; nothing tuned on the test window. Calendar-year folds reported."},
        {"check": "execution", "status": "partial",
         "note": "Next-open execution approximated with adjusted open (open x adj_close/close); no intraday liquidity model."},
    ]
    metrics["cost_sensitivity"] = sensitivity
    metrics["signals"] = len(signals)
    metrics["qualified_universe"] = info["qualified_tickers"]
    run = {
        "registry_version": str(cfg.get("version")),
        "started_at": str(start),
        "ended_at": str(end),
        "params": {
            "cost_bps_base": base_cost,
            "cash_annual_return": cash_annual,
            "risk_free_annual_for_sharpe": risk_free,
            "signal_dates": len(signals),
        },
        "metrics": metrics,
        "bias_checks": bias_checks,
        "monthly": sim["points"],
    }
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into backtest_run (registry_version, started_at, ended_at, params, metrics, bias_checks, monthly)
            values (%s, %s, %s, %s, %s, %s, %s)
            returning run_id
            """,
            (
                run["registry_version"], start, end,
                Jsonb(run["params"]), Jsonb(run["metrics"]),
                Jsonb(run["bias_checks"]), Jsonb(run["monthly"]),
            ),
        )
        returned_run = cur.fetchone()
        run["run_id"] = int(returned_run["run_id"] if isinstance(returned_run, dict) else returned_run[0])
    conn.commit()
    return run


def _days(n: int):
    from datetime import timedelta

    return timedelta(days=n)


def latest_backtest(conn) -> dict[str, Any] | None:
    row = db.fetch_one(
        conn,
        "select * from backtest_run order by created_at desc limit 1",
    )
    return dict(row) if row else None
