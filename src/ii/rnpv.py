"""Healthcare-specific rNPV valuation (Phase 4D, docs/11).

Sum-of-the-parts risk-adjusted NPV for development-stage healthcare:
each program's cash flows are weighted by the probability of reaching
the stage in which they occur (current stage at weight 1.0), revenue
carries the full probability of approval, and the discount rate is a
plain cost of equity — clinical risk lives in the probabilities only.
Peak sales come from the curated registry in config/peak_sales.yaml
(patients x penetration x net price, evidence-linked).

Outputs per company: per-program rNPV, SOTP equity value/share,
success/failure readout values for the lead program, price-implied
probability of success, and cash runway context. v1 uses BIO/Informa
base rates unadjusted (user decision); the implied-vs-base gap is the
output, not a hidden adjustment.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import yaml

from .config import get_settings


def load_config() -> dict[str, Any]:
    return yaml.safe_load((get_settings().config_dir / "rnpv.yaml").read_text())


def load_peak_registry() -> list[dict[str, Any]]:
    doc = yaml.safe_load((get_settings().config_dir / "peak_sales.yaml").read_text())
    return list(doc.get("programs") or [])


def stage_of(phases: list[str] | None) -> int | None:
    """Current stage 1|2|3 from CT.gov phase labels (None if post-marketing/unknown)."""
    if not phases:
        return None
    nums: list[int] = []
    for phase in phases:
        p = str(phase).upper()
        if "PHASE1" in p and "PHASE2" not in p and "PHASE3" not in p:
            nums.append(1)
        elif "PHASE2" in p:
            nums.append(2)
        elif "PHASE3" in p:
            nums.append(3)
        elif "PHASE4" in p:
            return None
    return max(nums) if nums else None


def _probs_for(cfg: dict[str, Any], area: str) -> dict[str, float]:
    table = (cfg.get("transition_probabilities") or {}).get(area) or {}
    overall = (cfg.get("transition_probabilities") or {}).get("overall") or {}
    return {k: float(table.get(k, overall.get(k, 0.0))) for k in
            ("phase1_to_2", "phase2_to_3", "phase3_to_filing", "filing_to_approval")}


def ptrs(stage: int, probs: dict[str, float]) -> float:
    """Probability of reaching approval from the current stage."""
    chain = [probs["phase1_to_2"], probs["phase2_to_3"], probs["phase3_to_filing"], probs["filing_to_approval"]]
    # chain index: transitions leaving stage1,2,3,filing
    remaining = chain[stage - 1:] if stage >= 1 else chain
    out = 1.0
    for p in remaining:
        out *= p
    return out


def _reach_probability(stage: int, target_stage: int, probs: dict[str, float]) -> float:
    """Probability of reaching `target_stage` from current `stage` (1.0 if already there)."""
    if target_stage <= stage:
        return 1.0
    chain = [probs["phase1_to_2"], probs["phase2_to_3"], probs["phase3_to_filing"], probs["filing_to_approval"]]
    out = 1.0
    for idx in range(stage - 1, target_stage - 1):
        out *= chain[idx]
    return out


def program_value(
    *,
    peak_sales_usd: float,
    stage: int,
    area: str,
    modality: str,
    cfg: dict[str, Any],
    as_of: date,
    primary_completion_date: date | None = None,
    discount_rate: float | None = None,
    exclusivity_years: int | None = None,
    pos_multiplier: float = 1.0,
    pos_cap: float = 0.95,
    coverage_fraction: float | None = None,
    approved: bool = False,
) -> dict[str, Any]:
    """Annual rNPV for one program. Pure function of registry inputs."""
    probs = _probs_for(cfg, area)
    rate = float(discount_rate if discount_rate is not None else cfg["discount_rate"].get("default", 0.12))
    durations = cfg.get("phase_duration_years") or {}
    costs = cfg.get("phase_cost_usd_m") or {}
    margin = float(((cfg.get("commercial_cash_margin") or {}).get(modality)) or cfg["commercial_cash_margin"]["default"])
    retained = float(((cfg.get("loe_retained_share") or {}).get(modality)) or cfg["loe_retained_share"]["default"])
    excl = int(exclusivity_years or ((cfg.get("exclusivity_years_after_launch") or {}).get(modality) or cfg["exclusivity_years_after_launch"]["default"]))
    ramp = list(cfg.get("launch_ramp") or [0.15, 0.35, 0.60, 0.85, 1.0])
    horizon = int(cfg.get("horizon_years", 25))
    # Reimbursement coverage (Phase 4F): realised share of peak after payer
    # restrictions. Explicit per-program value wins; else the stated
    # assumption default in config (tested configs without the block keep 1.0).
    if coverage_fraction is None:
        coverage_fraction = float(
            (cfg.get("reimbursement") or {}).get("default_coverage_fraction") or 1.0
        )
    coverage = min(1.0, max(0.0, float(coverage_fraction)))

    # Approved (Phase 4F tightening, docs/11 §9): a realised regulatory
    # approval is not a probability — PTRS = 1.0 for that indication, no
    # development segments remain, commercial ramp starts now. Execution
    # risk lives in peak/penetration, not in approval weighting. With no
    # segments and an empty filing window the annual loop below runs pure
    # commercial from year 0.
    stage_keys = {1: "phase1", 2: "phase2", 3: "phase3"}
    segments: list[tuple[int, float, float, float]] = []  # (stage, start, end, reach_prob)
    if approved:
        filing_start = filing_end = launch_offset = 0.0
        p_reach_filing = 1.0
        p_trs_base = 1.0
        p_trs = 1.0
    else:
        # Build stage segments from the current stage to filing.
        if primary_completion_date is not None and primary_completion_date > as_of:
            remaining_current = max(0.25, (primary_completion_date - as_of).days / 365.25)
        elif primary_completion_date is not None:
            remaining_current = 0.25  # readout due/past: filing path is imminent
        else:
            remaining_current = float(durations.get(stage_keys.get(stage, "phase3"), 3.0)) / 2.0
        cursor = 0.0
        for st in range(stage, 4):
            dur = remaining_current if st == stage else float(durations.get(stage_keys[st], 3.0))
            segments.append((st, cursor, cursor + dur, _reach_probability(stage, st, probs)))
            cursor += dur
        filing_start = cursor
        filing_end = cursor + float(durations.get("filing_review", 1.0))
        launch_offset = filing_end
        p_reach_filing = _reach_probability(stage, 3, probs) * probs["phase3_to_filing"]
        p_trs_base = ptrs(stage, probs)
        # Conditional PoS (Phase 4E promise lens): positive data multiplies the
        # remaining-stage probabilities, capped. Current-stage spend stays at 1.0.
        p_trs = min(pos_cap, p_trs_base * pos_multiplier)

    def _adj_reach(reach: float, current: bool = False) -> float:
        if current:
            return 1.0
        return min(1.0, reach * pos_multiplier)

    def stage_at(mid: float) -> int | None:
        for st, start, end, _rp in segments:
            if start <= mid < end:
                return st
        return None

    rnpv = 0.0
    unrisked = 0.0
    dev_cost_pv_risked = 0.0
    for year in range(horizon):
        mid = year + 0.5
        df = 1.0 / (1.0 + rate) ** mid
        st = stage_at(mid)
        dev_cost = 0.0
        dev_weight = 1.0
        if st is not None:
            dev_cost = float(costs.get(stage_keys[st], 0.0)) * 1e6
            dev_weight = _adj_reach(_reach_probability(stage, st, probs), current=(st == stage))
        elif filing_start <= mid < filing_end:
            dev_cost = float(costs.get("filing", 0.0)) * 1e6
            dev_weight = _adj_reach(p_reach_filing)
        # Pre-launch commercial build in the year before launch.
        if launch_offset - 1.0 <= mid < launch_offset:
            dev_cost += float(costs.get("prelaunch_commercial", 0.0)) * 1e6
            dev_weight = p_trs if dev_cost else dev_weight
        commercial = 0.0
        if mid >= launch_offset:
            sales_year = int(mid - launch_offset)
            frac = ramp[min(sales_year, len(ramp) - 1)]
            revenue = peak_sales_usd * frac * coverage
            if sales_year >= excl:
                revenue *= retained
            commercial = revenue * margin
        unrisked += (commercial - dev_cost) * df
        rnpv += (commercial * p_trs - dev_cost * dev_weight) * df
        dev_cost_pv_risked += dev_cost * dev_weight * df

    return {
        "stage": stage,
        "ptrs": round(p_trs, 4),
        "ptrs_base": round(p_trs_base, 4),
        "peak_sales_usd": peak_sales_usd,
        "launch_offset_years": round(launch_offset, 2),
        "launch_year": as_of.year + int(launch_offset),
        "unrisked_npv_usd": round(unrisked, 0),
        "rnpv_usd": round(rnpv, 0),
        "expected_dev_cost_pv_usd": round(dev_cost_pv_risked, 0),
        "discount_rate": rate,
        "coverage_fraction": coverage,
        "approved": approved,
    }


def match_programs(
    pipeline_rows: list[dict[str, Any]],
    registry_entries: list[dict[str, Any]],
    ticker: str,
) -> list[dict[str, Any]]:
    """Join CT.gov programs to peak-sales registry entries.

    NCT-pinned entries match first (exact trial). Substring entries then
    claim the claim the *highest-stage* matching study (a Phase 3 registrational
    trial over a Phase 1 dose study of the same molecule). One entry per study.
    """
    entries = [e for e in registry_entries if str(e.get("ticker", "")).upper() == ticker.upper()]
    if not entries:
        return []
    matched: list[dict[str, Any]] = []
    used_rows: set[str] = set()

    def build(row: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
        peak = (
            float(entry["patients_us"])
            * float(entry["peak_penetration"])
            * float(entry["net_price_usd"])
        )
        return {**row, "peak_entry": entry, "peak_sales_usd": peak}

    # 1) NCT-exact entries.
    by_nct = {str(r.get("nct_id") or "").upper(): r for r in pipeline_rows}
    for entry in entries:
        nct = str(entry.get("nct") or "").upper()
        if nct and nct in by_nct and nct not in used_rows:
            used_rows.add(nct)
            matched.append(build(by_nct[nct], entry))

    # 2) Substring entries: best remaining candidate per entry.
    def stage_rank(row: dict[str, Any]) -> tuple[int, int]:
        st = stage_of(row.get("phases") or []) or 0
        pcd = row.get("primary_completion_date")
        # Prefer higher stage, then earliest primary completion (catalyst proximity).
        ordinal = pcd.toordinal() if hasattr(pcd, "toordinal") else 9999999
        return (st, -ordinal)

    for entry in entries:
        if entry.get("nct"):
            continue
        needle = str(entry.get("match", "")).lower()
        if not needle:
            continue
        candidates = []
        for row in pipeline_rows:
            nct_id = str(row.get("nct_id") or "").upper()
            if nct_id in used_rows:
                continue
            haystack = " ".join(
                [str(row.get("intervention_name") or "")] + [str(x) for x in (row.get("other_names") or [])]
            ).lower()
            if needle in haystack:
                candidates.append(row)
        if candidates:
            best = max(candidates, key=stage_rank)
            used_rows.add(str(best.get("nct_id") or "").upper())
            matched.append(build(best, entry))
    return matched


def sotp_value(
    *,
    company: dict[str, Any],
    programs: list[dict[str, Any]],
    cfg: dict[str, Any],
    as_of: date,
    peak_scale: float = 1.0,
    discount_delta: float = 0.0,
) -> dict[str, Any] | None:
    """Sum-of-the-parts bridge. `company` needs cash/debt/shares/rnd/sga (+archetype)."""
    if not programs:
        return None
    archetype = str(company.get("archetype") or "")
    base_rate = float(((cfg.get("discount_rate") or {}).get(archetype)) or cfg["discount_rate"].get("default", 0.12))
    rate = round(base_rate + discount_delta, 6)
    results: list[dict[str, Any]] = []
    for prog in programs:
        entry = prog["peak_entry"]
        stage = stage_of(prog.get("phases") or [])
        if stage is None:
            continue
        pcd = prog.get("primary_completion_date")
        if isinstance(pcd, str):
            pcd = date.fromisoformat(pcd[:10])
        # value_share: partner/royalty economics only (e.g. PTGX/Takeda
        # opt-out royalties) — peak is scaled to the company's share.
        value_share = float(entry.get("value_share") or 1.0)
        val = program_value(
            peak_sales_usd=float(prog["peak_sales_usd"]) * peak_scale * value_share,
            stage=stage,
            area=str(entry.get("area") or "overall"),
            modality=str(entry.get("modality") or "default"),
            cfg=cfg,
            as_of=as_of,
            primary_completion_date=pcd,
            discount_rate=rate,
            exclusivity_years=entry.get("exclusivity_years"),
            coverage_fraction=entry.get("coverage_fraction"),
            approved=bool(entry.get("approved_us")),
        )
        results.append({
            "nct_id": prog.get("nct_id"),
            "intervention": prog.get("intervention_name"),
            "phase": stage,
            "peak_sales_usd": val["peak_sales_usd"],
            **val,
        })
    if not results:
        return None
    cash = float(company.get("cash") or 0.0)
    debt = float(company.get("total_debt") or 0.0)
    shares = float(company.get("shares") or 0.0)
    if not shares:
        return None
    net_cash = cash - debt
    # Corporate drag = SG&A TTM only. (R&D sits in program dev costs;
    # counting total R&D here as well would double-count it — the v1 bug
    # that drove every SOTP negative.)
    sga = float(company.get("sga") or 0.0)
    lead = max(results, key=lambda r: r["rnpv_usd"])
    corp_annual = max(0.0, sga * float(cfg.get("corporate_cost_factor", 1.0)))
    growth = float(cfg.get("corporate_cost_growth", 0.02))
    years = int(cfg.get("corporate_cost_years", 10))
    corp_pv = sum(
        corp_annual * (1.0 + growth) ** y / (1.0 + rate) ** (y + 0.5) for y in range(years)
    )
    sum_rnpv = sum(r["rnpv_usd"] for r in results)
    equity = sum_rnpv - corp_pv + net_cash
    # Readout values for the lead program.
    others = sum_rnpv - lead["rnpv_usd"]
    success_equity = others + lead["unrisked_npv_usd"] - corp_pv + net_cash
    failure_equity = max(others - corp_pv + net_cash, 0.0)
    price = company.get("price")
    implied = None
    implied_raw_value = None
    if price and success_equity > failure_equity:
        implied_raw_value = (float(price) * shares - failure_equity) / (success_equity - failure_equity)
        implied = round(max(0.0, min(1.0, implied_raw_value)), 4)
    return {
        "programs": results,
        "lead_intervention": lead["intervention"],
        "sum_rnpv_usd": round(sum_rnpv, 0),
        "corporate_cost_pv_usd": round(corp_pv, 0),
        "corporate_cost_annual_usd": round(corp_annual, 0),
        "net_cash_usd": round(net_cash, 0),
        "equity_value_usd": round(equity, 0),
        "per_share": round(equity / shares, 4),
        "success_per_share": round(success_equity / shares, 4),
        "failure_per_share": round(failure_equity / shares, 4),
        "implied_pos": implied,
        "implied_pos_raw": round(implied_raw_value, 3) if implied_raw_value is not None else None,
        "price_to_success_multiple": round(float(price) / (success_equity / shares), 2) if price and success_equity > 0 else None,
        "lead_ptrs": lead["ptrs"],
        "discount_rate": rate,
        "shares_used": shares,
    }
