"""Probability-weighted commodity price deck (D2 decision, 2026-12-30).

The deck stays a *range* (docs/16 discipline: never a point value at spot),
but scenarios get historically calibrated weights instead of equal thirds.
Regimes are quartile tiers of annual-average WTI prices over the full FRED
history; weights are the stationary distribution of the observed year-to-year
regime transition matrix (Markov structure estimated on prices, not news).
News enters valuation only as dated human-checked signals elsewhere in the
system -- never as unattended probability extraction (tested/rejected in
the healthcare pass).

Current limits, stated plainly: oil only (no gas series ingested); tiers are
in-sample quartiles (regime boundaries move as history grows); the deck
weights scenario NAVs once reserve volumes are ingested -- until then they
annotate the PV-10 cross-check and the reserve_nav_not_in_value gap.
"""

from __future__ import annotations

import logging
import statistics
from datetime import date
from pathlib import Path
from typing import Any

from . import db
from .config import get_settings

log = logging.getLogger(__name__)

REGISTRY_NAME = "price_deck.yaml"
SERIES_ID = "DCOILWTICO"


def annual_averages(observations: list[tuple[date, float]]) -> dict[int, float]:
    by_year: dict[int, list[float]] = {}
    for obs_date, value in observations:
        by_year.setdefault(obs_date.year, []).append(float(value))
    return {y: statistics.fmean(v) for y, v in sorted(by_year.items()) if v}


def regime_tiers(annual: dict[int, float]) -> list[dict[str, Any]]:
    """Quartile tiers of annual-average prices (in-sample, stated)."""
    values = sorted(annual.values())
    if len(values) < 8:
        return []
    cuts = [
        values[int(len(values) * q)] for q in (0.25, 0.50, 0.75)
    ]
    bounds = [float("-inf"), cuts[0], cuts[1], cuts[2], float("inf")]
    names = ["trough", "low_mid", "mid_high", "peak"]
    tiers = []
    counts = [0, 0, 0, 0]
    for v in annual.values():
        for i in range(4):
            if bounds[i] <= v < bounds[i + 1]:
                counts[i] += 1
                break
    for i, name in enumerate(names):
        tiers.append(
            {
                "regime": name,
                "lower": None if bounds[i] == float("-inf") else round(bounds[i], 2),
                "upper": None if bounds[i + 1] == float("inf") else round(bounds[i + 1], 2),
                "n_years": counts[i],
                "share": round(counts[i] / max(len(annual), 1), 4),
            }
        )
    return tiers


def _regime_of(value: float, cuts: list[float]) -> int:
    for i, cut in enumerate(cuts):
        if value < cut:
            return i
    return 3


def transition_weights(annual: dict[int, float]) -> dict[str, Any]:
    """Observed year-to-year transition matrix + stationary distribution."""
    tiers = regime_tiers(annual)
    if not tiers or len(annual) < 8:
        return {"transition": [], "stationary": {}, "note": "insufficient history"}
    cuts = [t["upper"] for t in tiers[:3]]
    years = sorted(annual)
    regimes = [_regime_of(annual[y], cuts) for y in years]
    # consecutive calendar years only
    pairs = [
        (a, b)
        for (ya, a), (yb, b) in zip(
            zip(years, regimes, strict=True),
            zip(years[1:], regimes[1:], strict=True),
            strict=False,
        )
        if yb - ya == 1
    ]
    counts = [[0] * 4 for _ in range(4)]
    for a, b in pairs:
        counts[a][b] += 1
    matrix = []
    for row in counts:
        total = sum(row)
        matrix.append([round(c / total, 4) if total else 0.0 for c in row])
    # Stationary distribution by power iteration from empirical shares.
    state = [max(t["share"], 1e-9) for t in tiers]
    s = sum(state)
    state = [x / s for x in state]
    for _ in range(200):
        nxt = [sum(state[i] * matrix[i][j] for i in range(4)) for j in range(4)]
        if max(abs(nxt[j] - state[j]) for j in range(4)) < 1e-10:
            state = nxt
            break
        state = nxt
    names = [t["regime"] for t in tiers]
    return {
        "transition": {names[i]: {names[j]: matrix[i][j] for j in range(4)} for i in range(4)},
        "stationary": {names[i]: round(state[i], 4) for i in range(4)},
        "n_transitions": len(pairs),
    }


def compute_deck(conn) -> dict[str, Any]:
    rows = db.fetch_all(
        conn,
        "select observation_date, value from macro_series where series_id = %s "
        "and value is not null order by observation_date",
        (SERIES_ID,),
    )
    obs = [(r["observation_date"], float(r["value"])) for r in rows]
    annual_all = annual_averages(obs)
    # Trailing-25y estimation window: full-history nominal quartiles put the
    # "trough" tier below $21 (1986-2003 price levels), which is not a
    # forward-relevant deck. Modern-regime tiers only; stated in registry.
    if annual_all:
        cutoff = max(annual_all) - 24
        annual = {y: v for y, v in annual_all.items() if y >= cutoff}
    else:
        annual = annual_all
    tiers = regime_tiers(annual)
    weights = transition_weights(annual)
    cuts = [t["upper"] for t in tiers[:3]] if tiers else []
    current = None
    if annual:
        latest_year = max(annual)
        latest_val = annual[latest_year]
        current = {
            "year": latest_year,
            "annual_avg_price": round(latest_val, 2),
            "regime": tiers[_regime_of(latest_val, cuts)]["regime"] if tiers else None,
        }
    return {
        "version": 1,
        "as_of": date.today().isoformat(),
        "series": SERIES_ID,
        "n_observations": len(obs),
        "first_year": min(annual) if annual else None,
        "last_year": max(annual) if annual else None,
        "tiers": tiers,
        "weights": weights,
        "current": current,
        "note": (
            "D2 probability-weighted deck: quartile regimes of annual-average "
            "WTI over the trailing 25 years; weights = stationary distribution "
            "of observed year-to-year transitions. Oil only; in-sample tiers "
            "move as history grows. Applies to scenario NAVs once reserve "
            "volumes are ingested."
        ),
    }


def registry_path() -> Path:
    return get_settings().config_dir / REGISTRY_NAME


def load_registry() -> dict[str, Any] | None:
    path = registry_path()
    if not path.exists():
        return None
    import yaml

    return yaml.safe_load(path.read_text()) or None


def write_registry(conn) -> dict[str, Any]:
    import yaml

    deck = compute_deck(conn)
    registry_path().write_text(yaml.safe_dump(deck, sort_keys=True))
    return deck
