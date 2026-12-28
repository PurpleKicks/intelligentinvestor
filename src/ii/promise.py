"""Promise-regime valuation (Phase 4E): pricing development-stage companies
the way VC/crossover/acquirer capital does (docs/11 addendum).

Three lenses, stated separately and never blended into a false point estimate:
1. Conservative rNPV SOTP (existing v1, US lead indications, base rates) = promise_low.
2. Conditional-promise rNPV: global multi-indication peaks, PoS lifted by
   documented data signals and platform correlation for followers.
3. Acquisition lens: global peak sales x stage deal multiple (the takeout ruler),
   at high-case peaks = promise_high ceiling.

Regime vs the market price: below promise_low = undervalued; inside
[low, high] = fairly valued (with distance-to-edge shown); above high =
overvalued vs even the strategic-buyer promise. `implied_peak_scale` solves
the global-peak multiple the price embeds at base-case PoS/margin/discount.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import yaml

from . import rnpv as rnpv_mod
from .config import get_settings


def load_registry() -> dict[str, Any]:
    cfg = yaml.safe_load((get_settings().config_dir / "promise.yaml").read_text())
    # Merge the generated signal overlay (src/ii/signals.py): auto-derived
    # signal/approved evidence wins unless signal_override is set manually.
    from . import signals as signals_mod

    return signals_mod.merge_overlay(cfg, signals_mod.load_overlay())


def _signal_multiplier(promise_cfg: dict[str, Any], signal: str) -> float:
    return float((promise_cfg.get("signal_multipliers") or {}).get(signal) or 1.0)


def _find_row(rows: list[dict[str, Any]], entry: dict[str, Any]) -> dict[str, Any] | None:
    nct = str(entry.get("nct") or "").upper()
    if nct:
        for row in rows:
            if str(row.get("nct_id") or "").upper() == nct:
                return row
    needle = str(entry.get("match") or "").lower()
    if not needle:
        return None
    candidates = []
    for row in rows:
        haystack = " ".join(
            [str(row.get("intervention_name") or "")] + [str(x) for x in (row.get("other_names") or [])]
        ).lower()
        if needle in haystack:
            candidates.append(row)
    if not candidates:
        return None
    return max(candidates, key=lambda r: (rnpv_mod.stage_of(r.get("phases") or []) or 0,))


def _program_stage(row: dict[str, Any] | None, fallback: int | None) -> int | None:
    if row:
        stage = rnpv_mod.stage_of(row.get("phases") or [])
        if stage:
            return stage
    return fallback


def compute_promise(
    *,
    company: dict[str, Any],
    ticker: str,
    pipeline_rows: list[dict[str, Any]],
    matched_v1: list[dict[str, Any]],
    conservative: dict[str, Any] | None,
    rnpv_cfg: dict[str, Any],
    promise_cfg: dict[str, Any],
    as_of: date,
) -> dict[str, Any] | None:
    """Promise-regime value for one development-stage company (or None if unregistered)."""
    entry_cfg = ((promise_cfg.get("companies") or {}).get(ticker.upper()) or {})
    lead_cfg = entry_cfg.get("lead")
    if not lead_cfg:
        return None
    shares = float(company.get("shares") or 0.0)
    if not shares:
        return None
    cash = float(company.get("cash") or 0.0)
    debt = float(company.get("total_debt") or 0.0)
    net_cash = cash - debt
    corp_pv = float((conservative or {}).get("corporate_cost_pv_usd") or 0.0)
    price = company.get("price")
    runway = company.get("cash_runway_years")
    haircut = 0.0
    if runway is not None and float(runway) < 1.0:
        haircut = float(promise_cfg.get("financing_haircut_runway_lt_1y", 0.15))
    pos_cap = float(promise_cfg.get("pos_cap", 0.95))
    platform_uplift = float(promise_cfg.get("platform_uplift", 1.25))
    deal_multiples = {int(k): float(v) for k, v in (promise_cfg.get("deal_multiple_ev_to_peak") or {}).items()}

    # Lead program: prefer the v1-matched row for modality/area/stage evidence.
    lead_row = _find_row(pipeline_rows, lead_cfg)
    v1_lead = None
    for m in matched_v1:
        hay = " ".join([str(m.get("intervention_name") or "")] + [str(x) for x in (m.get("other_names") or [])]).lower()
        if str(lead_cfg.get("match") or "").lower() in hay:
            v1_lead = m
            break
    lead_peak_entry = (v1_lead or {}).get("peak_entry") or {}
    modality = str(lead_peak_entry.get("modality") or lead_cfg.get("modality") or "small_molecule")
    area = str(lead_peak_entry.get("area") or lead_cfg.get("area") or "overall")
    lead_stage = _program_stage(lead_row or v1_lead, lead_cfg.get("stage")) or int(lead_cfg.get("stage") or 3)
    lead_pcd = (lead_row or v1_lead or {}).get("primary_completion_date")
    if isinstance(lead_pcd, str):
        lead_pcd = date.fromisoformat(lead_pcd[:10])
    lead_signal = str(lead_cfg.get("signal") or "none")
    lead_mult = _signal_multiplier(promise_cfg, lead_signal)

    followers_cfg = list(entry_cfg.get("followers") or [])
    follower_rows: list[tuple[dict[str, Any], dict[str, Any] | None, int]] = []
    for f in followers_cfg:
        row = _find_row(pipeline_rows, f)
        stage = _program_stage(row, f.get("stage")) or 2
        follower_rows.append((f, row, stage))

    archetype = str(company.get("archetype") or "late_clinical_biotech")
    base_rate = float(((rnpv_cfg.get("discount_rate") or {}).get(archetype)) or rnpv_cfg["discount_rate"].get("default", 0.12))

    def _value_share(cfg_entry: dict[str, Any]) -> float:
        # Partner/royalty-only economics (e.g. PTGX post Takeda opt-out):
        # scale gross peaks to the company's share before valuing.
        return float(cfg_entry.get("value_share") or 1.0)

    def _peak_ranges(cfg_entry: dict[str, Any], share: float) -> dict[str, float]:
        peaks = cfg_entry.get("global_peak_usd") or {}
        return {
            "low": float(peaks.get("low") or 0.0) * share,
            "base": float(peaks.get("base") or 0.0) * share,
            "high": float(peaks.get("high") or 0.0) * share,
        }

    def conditional_rnpv(peak_case: str, peak_scale: float = 1.0) -> tuple[float, list[dict[str, Any]]]:
        total = 0.0
        details: list[dict[str, Any]] = []
        lead_share = _value_share(lead_cfg)
        lead_peak = float((lead_cfg.get("global_peak_usd") or {}).get(peak_case) or 0.0) * peak_scale * lead_share
        lead_val = rnpv_mod.program_value(
            peak_sales_usd=lead_peak, stage=lead_stage, area=area, modality=modality,
            cfg=rnpv_cfg, as_of=as_of, primary_completion_date=lead_pcd,
            discount_rate=base_rate, pos_multiplier=lead_mult, pos_cap=pos_cap,
            # Global peaks here are realised-sales estimates; a registry
            # coverage override must not haircut them a second time.
            coverage_fraction=1.0,
            approved=bool(lead_cfg.get("approved_us")),
        )
        total += lead_val["rnpv_usd"]
        _lr = _peak_ranges(lead_cfg, lead_share)
        details.append({
            "intervention": (lead_row or v1_lead or {}).get("intervention_name") or lead_cfg.get("match"),
            "role": "lead",
            "stage": lead_stage,
            "signal": lead_signal,
            "approved": bool(lead_cfg.get("approved_us")),
            "value_share": lead_share,
            "area": area,
            "modality": modality,
            "launch_offset_years": lead_val["launch_offset_years"],
            "ptrs_base": lead_val["ptrs_base"],
            "ptrs_conditional": lead_val["ptrs"],
            "peak_global_usd": lead_peak,
            "peak_low_usd": _lr["low"],
            "peak_high_usd": _lr["high"],
            "rnpv_usd": lead_val["rnpv_usd"],
            "unrisked_npv_usd": lead_val["unrisked_npv_usd"],
        })
        for f_cfg, f_row, f_stage in follower_rows:
            f_share = _value_share(f_cfg)
            f_peak = float((f_cfg.get("global_peak_usd") or {}).get(peak_case) or 0.0) * peak_scale * f_share
            f_mult = _signal_multiplier(promise_cfg, str(f_cfg.get("signal") or "none"))
            if lead_signal != "none":
                f_mult *= platform_uplift
            f_pcd = (f_row or {}).get("primary_completion_date")
            if isinstance(f_pcd, str):
                f_pcd = date.fromisoformat(f_pcd[:10])
            f_val = rnpv_mod.program_value(
                peak_sales_usd=f_peak, stage=f_stage, area=area, modality=modality,
                cfg=rnpv_cfg, as_of=as_of, primary_completion_date=f_pcd if isinstance(f_pcd, date) else None,
                discount_rate=base_rate, pos_multiplier=f_mult, pos_cap=pos_cap,
                coverage_fraction=1.0,
                approved=bool(f_cfg.get("approved_us")),
            )
            total += f_val["rnpv_usd"]
            _fr = _peak_ranges(f_cfg, f_share)
            details.append({
                "intervention": (f_row or {}).get("intervention_name") or f_cfg.get("match"),
                "role": "follower",
                "stage": f_stage,
                "signal": f_cfg.get("signal"),
                "approved": bool(f_cfg.get("approved_us")),
                "value_share": f_share,
                "area": area,
                "modality": modality,
                "launch_offset_years": f_val["launch_offset_years"],
                "ptrs_base": f_val["ptrs_base"],
                "ptrs_conditional": f_val["ptrs"],
                "peak_global_usd": f_peak,
                "peak_low_usd": _fr["low"],
                "peak_high_usd": _fr["high"],
                "rnpv_usd": f_val["rnpv_usd"],
                "unrisked_npv_usd": f_val["unrisked_npv_usd"],
            })
        return total, details

    def equity_at(peak_case: str, peak_scale: float = 1.0) -> float:
        total_rnpv, _ = conditional_rnpv(peak_case, peak_scale)
        return (total_rnpv - corp_pv + net_cash) * (1.0 - haircut)

    def per_share(equity: float) -> float:
        return round(equity / shares, 4)

    conservative_ps = float((conservative or {}).get("per_share") or 0.0)
    base_equity = equity_at("base")
    promise_base_ps = per_share(base_equity)
    _total_base, base_details = conditional_rnpv("base")

    # Acquisition lens at high-case global peaks with stage deal multiples.
    acq_ev = 0.0
    lead_high_peak = float((lead_cfg.get("global_peak_usd") or {}).get("high") or 0.0) * _value_share(lead_cfg)
    acq_ev += lead_high_peak * float(deal_multiples.get(lead_stage, 2.5))
    for f_cfg, _row, f_stage in follower_rows:
        acq_ev += float((f_cfg.get("global_peak_usd") or {}).get("high") or 0.0) * _value_share(f_cfg) * float(deal_multiples.get(f_stage, 1.5))
    acq_equity = (acq_ev - corp_pv + net_cash) * (1.0 - haircut)
    cond_high_ps = per_share(equity_at("high"))
    promise_high_ps = max(per_share(acq_equity), cond_high_ps)
    promise_low_ps = conservative_ps

    regime = "fairly valued"
    if price is not None and float(price) > 0:
        if float(price) < promise_low_ps:
            regime = "undervalued"
        elif float(price) > promise_high_ps:
            regime = "overvalued"

    # Implied global-peak scale at base conditional PoS (two-point linear solve).
    implied_scale = None
    if price is not None and float(price) > 0:
        target_equity = float(price) * shares
        e1 = equity_at("base", 1.0)
        e2 = equity_at("base", 2.0)
        if e2 > e1:
            implied_scale = round(1.0 + (target_equity - e1) / (e2 - e1), 3)

    lead_detail = base_details[0] if base_details else {}
    # Signal staleness guard (docs/11 §9): signals are hand-maintained
    # evidence judgements; an undated or >180d-old judgement is marked
    # stale in metrics so it cannot silently drift out of date again.
    _checked_raw = entry_cfg.get("checked_as_of")
    _checked: date | None = None
    if isinstance(_checked_raw, date):
        _checked = _checked_raw
    elif _checked_raw:
        try:
            _checked = date.fromisoformat(str(_checked_raw)[:10])
        except ValueError:
            _checked = None
    signal_stale = _checked is None or (as_of - _checked).days > 180
    return {
        "signal_checked_as_of": _checked.isoformat() if _checked else None,
        "signal_stale": signal_stale,
        "signal_source": lead_cfg.get("signal_source", "manual"),
        "signal_conflict": bool(lead_cfg.get("signal_conflict")),
        "signal_evidence": lead_cfg.get("auto_evidence") or [],
        "regime": regime,
        "promise_low_per_share": round(promise_low_ps, 4),
        "promise_base_per_share": promise_base_ps,
        "promise_high_per_share": round(promise_high_ps, 4),
        "acquisition_lens_per_share": per_share(acq_equity),
        "conditional_high_per_share": cond_high_ps,
        "price": float(price) if price is not None else None,
        "lead_ptrs_base": lead_detail.get("ptrs_base"),
        "lead_ptrs_conditional": lead_detail.get("ptrs_conditional"),
        "lead_signal": lead_signal,
        "implied_global_peak_scale": implied_scale,
        "financing_haircut": haircut,
        "programs": base_details,
        "note": (
            "Promise lens (VC/acquirer): conditional PoS after documented data signals, "
            "global multi-indication peaks, follower platform options, acquisition-multiple "
            "ceiling. Conservative US-only SOTP remains the floor (metrics.rnpv)."
        ),
    }
