"""Biotech Monte Carlo distribution (Phase 4F, docs/11 addendum).

A distribution AROUND a deterministic base, built on top of
``ii.rnpv.program_value`` outputs — no second DCF. The base is the
conservative SOTP rNPV by default, or the conditional promise base
(conditional PoS, global peaks) for promise-registered names; the
``anchor`` field in the output states which, so percentiles are never
misread against the wrong comparator:

* Per program, the deterministic rNPV is decomposed into a success value
  (unrisked NPV) and an implied failure value
  ``F = (rNPV - p * unrisked) / (1 - p)`` (dev costs sunk before failure),
  so path means reconcile to the rNPV base by construction.
* Approvals are drawn with a Gaussian copula: a shared latent factor
  correlates programs on a platform (platform failure clusters), near-zero
  correlation otherwise.
* Approved commercial value gets a mean-1 lognormal peak-sales draw,
  an optional evidence-linked ``ex_us_multiplier``, and — for one-time
  cures — pool-depletion damping (prevalence burns off, incidence remains).
* A financing state: cash shortfall vs burn-to-launch sizes a dilutive
  raise (shares up); with <1y runway some paths fail to finance and
  collapse to the net-cash floor. Pure function given a seed.

Output is stored as ``metrics.biotech_mc`` by the valuation layer. It never
replaces the conservative / promise-base / acquisition-ceiling lenses.
Calibration helpers (Brier, reliability buckets) score predicted approval
probabilities against realised outcomes — synthetic-tested here; no
universe backtest is claimed.
"""

from __future__ import annotations

from statistics import NormalDist
from typing import Any

import numpy as np
import yaml

from .config import get_settings

_NORM = NormalDist()


def load_mc_config() -> dict[str, Any]:
    return yaml.safe_load((get_settings().config_dir / "biotech_mc.yaml").read_text())


def _failure_value(rnpv: float, unrisked: float, p: float) -> float:
    if p >= 0.999:
        return rnpv
    return (rnpv - p * unrisked) / (1.0 - p)


def simulate_company_mc(
    company: dict[str, Any],
    programs: list[dict[str, Any]],
    cfg: dict[str, Any] | None = None,
    *,
    corp_pv_usd: float = 0.0,
    n_paths: int | None = None,
    seed: int | None = None,
    anchor: str = "rnpv_sotp_conservative",
) -> dict[str, Any] | None:
    """Per-share value distribution for one development-stage company.

    ``programs`` are ``sotp_value()["programs"]`` rows (ptrs, rnpv_usd,
    unrisked_npv_usd, launch_offset_years) optionally carrying
    ``ptrs_sim``, ``cure``, ``ex_us_multiplier`` and ``area``.
    ``company`` needs shares; cash/total_debt/rnd/sga/price/
    cash_runway_years/annual_burn_usd are used when present.
    """
    cfg = cfg or {}
    shares = float(company.get("shares") or 0.0)
    if not shares or not programs:
        return None
    n = int(n_paths or cfg.get("paths_default") or 2000)
    rng = np.random.default_rng(int(cfg.get("seed", 42) if seed is None else seed))
    sigma = float(cfg.get("peak_logsigma", 0.5))
    cure_factor = float(cfg.get("cure_pool_pv_factor", 0.55))
    corr_cfg = cfg.get("correlation") or {}
    archetype = str(company.get("archetype") or "")
    is_platform = archetype == "platform_biotech" or any(p.get("platform") for p in programs)
    rho = float(
        corr_cfg.get("platform_biotech", 0.30) if is_platform else corr_cfg.get("default", 0.10)
    )
    rho = min(1.0, max(0.0, rho))
    fin = cfg.get("financing") or {}

    cash = float(company.get("cash") or 0.0)
    net_cash = cash - float(company.get("total_debt") or 0.0)
    burn = company.get("annual_burn_usd")
    if burn is None:
        burn = float(company.get("rnd") or 0.0) + float(company.get("sga") or 0.0)
    burn = float(burn or 0.0)
    runway = company.get("cash_runway_years")
    if runway is None and burn > 0:
        runway = cash / burn
    launch_years = max((float(p.get("launch_offset_years") or 5.0) for p in programs), default=5.0)
    needed = burn * launch_years
    shortfall = max(0.0, 1.0 - cash / needed) if needed > 0 else 0.0
    dilution = min(
        float(fin.get("max_dilution_fraction", 0.50)),
        shortfall * float(fin.get("dilution_per_unit_shortfall", 1.0)),
    )
    fail_prob = 0.0
    if runway is not None and float(runway) < 1.0:
        fail_prob = float(fin.get("failure_prob_runway_lt_1y", 0.25))
    shares_path = shares * (1.0 + dilution)

    m = len(programs)
    probs = np.array(
        [min(0.999, max(0.0, float(p.get("ptrs_sim") or p.get("ptrs") or 0.0))) for p in programs]
    )
    thresholds = np.array([_NORM.inv_cdf(float(p)) for p in probs])
    unrisked = np.array([float(p.get("unrisked_npv_usd") or 0.0) for p in programs])
    rnpvs = np.array([float(p.get("rnpv_usd") or 0.0) for p in programs])
    failures = np.array(
        [
            _failure_value(float(r), float(u), float(p))
            for r, u, p in zip(rnpvs, unrisked, probs, strict=True)
        ]
    )
    ex_us = np.array([float(p.get("ex_us_multiplier") or 1.0) for p in programs])
    cures = np.array([bool(p.get("cure")) for p in programs])

    platform_z = rng.standard_normal(n)
    eps = rng.standard_normal((n, m))
    z = np.sqrt(rho) * platform_z[:, None] + np.sqrt(1.0 - rho) * eps
    approved = z < thresholds[None, :]
    peak_draw = np.exp(sigma * rng.standard_normal((n, m)) - 0.5 * sigma**2) * ex_us[None, :]
    # Peak-range sampling (docs/11 §9): when the registry states low/base/
    # high peaks, draw from that triangular range (normalised to mean 1 so
    # the anchored base mean is preserved) instead of a generic lognormal —
    # the stated range, not an invented sigma, drives the tails.
    has_range = np.array(
        [
            bool(p.get("peak_low_usd") and p.get("peak_high_usd") and p.get("peak_global_usd"))
            for p in programs
        ]
    )
    if has_range.any():
        lo = np.array([float(p.get("peak_low_usd") or 0.0) for p in programs])
        base = np.array([float(p.get("peak_global_usd") or 0.0) for p in programs])
        hi = np.array([float(p.get("peak_high_usd") or 0.0) for p in programs])
        with np.errstate(divide="ignore", invalid="ignore"):
            a = np.where(base > 0, lo / np.where(base == 0, 1.0, base), 1.0)
            b = np.where(base > 0, hi / np.where(base == 0, 1.0, base), 1.0)
        a = np.minimum(a, 1.0)
        b = np.maximum(b, 1.0)
        u = rng.random((n, m))
        fc = np.where(b > a, (1.0 - a) / np.where(b == a, 1.0, b - a), 0.5)
        tri = np.where(
            u < fc[None, :],
            a[None, :] + np.sqrt(u * (b - a)[None, :] * (1.0 - a)[None, :]),
            b[None, :] - np.sqrt((1.0 - u) * (b - a)[None, :] * (b - 1.0)[None, :]),
        )
        tri_mean = (a + b + 1.0) / 3.0
        tri = tri / np.where(tri_mean == 0, 1.0, tri_mean)[None, :]
        peak_draw = np.where(has_range[None, :], tri * ex_us[None, :], peak_draw)
    success = unrisked[None, :] * peak_draw
    if cures.any():
        damped = failures[None, :] + (success - failures[None, :]) * cure_factor
        success = np.where(cures[None, :], damped, success)
    path_programs = np.where(approved, success, failures[None, :])
    equity = path_programs.sum(axis=1) - float(corp_pv_usd) + net_cash

    financing_failed = rng.random(n) < fail_prob
    if financing_failed.any():
        equity[financing_failed] = np.minimum(equity[financing_failed], max(net_cash, 0.0))
    # Limited liability: equity value per share floors at 0 (as the SOTP
    # failure value does); corporate-cost-heavy failure paths cannot print
    # negative per-share values.
    per_share = np.maximum(equity, 0.0) / shares_path

    price = company.get("price")
    p10, p50, p90 = (float(v) for v in np.percentile(per_share, [10, 50, 90]))
    return {
        "anchor": anchor,
        "n_paths": n,
        "seed": int(cfg.get("seed", 42) if seed is None else seed),
        "per_share_p10": round(p10, 4),
        "per_share_p50": round(p50, 4),
        "per_share_p90": round(p90, 4),
        "per_share_mean": round(float(per_share.mean()), 4),
        "prob_price_above_value": (
            round(float(np.mean(float(price) > per_share)), 4) if price else None
        ),
        "financing_failure_rate": round(float(financing_failed.mean()), 4),
        "expected_dilution_fraction": round(dilution, 4),
        "cash_runway_years_used": round(float(runway), 4) if runway is not None else None,
        "correlation_rho": rho,
        "programs": [
            {
                "intervention": p.get("intervention"),
                "area": p.get("area"),
                "ptrs_input": round(float(probs[i]), 4),
                "approval_rate_sim": round(float(approved[:, i].mean()), 4),
                "approved": bool(p.get("approved")),
                "cure": bool(cures[i]),
            }
            for i, p in enumerate(programs)
        ],
        "note": (
            "Phase 4F Monte Carlo around the anchored base (anchor field; "
            "docs/11): correlated approvals, peak-sales draws, cure pool "
            "damping, financing/dilution state. Assumptions in "
            "config/biotech_mc.yaml; does not replace metrics.rnpv / "
            "metrics.promise."
        ),
    }


# ---------------------------------------------------------------- calibration


def brier_score(predicted: list[float], realised: list[Any]) -> float:
    """Mean squared error of probabilistic binary forecasts (lower better)."""
    if len(predicted) != len(realised) or not predicted:
        raise ValueError("predicted/realised must be non-empty and equal length")
    return float(
        np.mean(
            [(float(p) - float(bool(y))) ** 2 for p, y in zip(predicted, realised, strict=True)]
        )
    )


def reliability_buckets(
    predicted: list[float], realised: list[Any], n_buckets: int = 5
) -> list[dict[str, Any]]:
    """Predicted-vs-realised approval rate by probability bucket."""
    if len(predicted) != len(realised):
        raise ValueError("predicted/realised length mismatch")
    buckets: list[dict[str, Any]] = []
    for b in range(n_buckets):
        lo, hi = b / n_buckets, (b + 1) / n_buckets
        idx = [
            i
            for i, p in enumerate(predicted)
            if (lo <= float(p) < hi or (b == n_buckets - 1 and float(p) == 1.0))
        ]
        buckets.append(
            {
                "bucket": b,
                "range": [round(lo, 3), round(hi, 3)],
                "n": len(idx),
                "predicted_mean": (
                    round(float(np.mean([predicted[i] for i in idx])), 4) if idx else None
                ),
                "realised_rate": (
                    round(float(np.mean([float(bool(realised[i])) for i in idx])), 4)
                    if idx
                    else None
                ),
            }
        )
    return buckets
