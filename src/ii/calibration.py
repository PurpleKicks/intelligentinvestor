"""Prediction calibration harness (docs/23 P1 #5).

The consultant review flagged that nothing in the system is validated
against realised outcomes. This module is the smallest honest instrument:
it scores predicted probabilities of approval against observed final
statuses in ClinicalTrials.gov pipeline data.

Outcome mapping (final CT.gov status only; recruiting/active programs
are unresolved and excluded):
    APPROVED_FOR_MARKETING -> 1 (success)
    TERMINATED / WITHDRAWN -> 0 (failure)

Predictions come from the same base-rate chain rNPV uses
(``rnpv.ptrs(stage, probs)`` at the program's highest recorded phase).
Reported: n, predicted mean, realised rate, Brier score, and the naive
Brier (constant base-rate forecast) so the score is read against a
baseline rather than in a vacuum. This is a diagnostic harness, not a
backtest: CT.gov statuses are current-state (no point-in-time), phases
are the program's highest phase recorded, and the population is this
app's covered sponsors — treat with those caveats.
"""

from __future__ import annotations

from typing import Any

from . import rnpv as rnpv_mod


def outcome_for_status(status: str | None) -> int | None:
    s = str(status or "").upper()
    if s == "APPROVED_FOR_MARKETING":
        return 1
    if s in {"TERMINATED", "WITHDRAWN"}:
        return 0
    return None


def approval_calibration(rows: list[dict[str, Any]], rnpv_cfg: dict[str, Any]) -> dict[str, Any]:
    """Score stage-based PoS predictions against realised final statuses."""
    probs = (rnpv_cfg.get("transition_probabilities") or {}).get("overall") or {}
    scored: list[tuple[float, int]] = []
    for row in rows:
        realised = outcome_for_status(row.get("overall_status"))
        if realised is None:
            continue
        stage = rnpv_mod.stage_of(row.get("phases") or [])
        if not stage:
            continue
        p = rnpv_mod.ptrs(stage, probs)
        scored.append((float(p), int(realised)))
    n = len(scored)
    if not n:
        return {"n": 0, "note": "no final-status programs with a phase recorded"}
    mean_p = sum(p for p, _ in scored) / n
    realised_rate = sum(y for _, y in scored) / n
    brier = sum((p - y) ** 2 for p, y in scored) / n
    naive = mean_p * (1.0 - mean_p)
    return {
        "n": n,
        "predicted_mean": round(mean_p, 4),
        "realised_rate": round(realised_rate, 4),
        "brier": round(brier, 4),
        "naive_brier": round(naive, 4),
        "better_than_naive": brier < naive,
        "note": (
            "Current-state CT.gov statuses (approved vs terminated/withdrawn); "
            "stage-based overall PoS; not point-in-time."
        ),
    }


def calibrate_pipeline(conn, rnpv_cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run approval calibration over the stored pipeline_program table.

    CT.gov approved-for-marketing records carry no phase (they are
    expanded-access/label studies); the phase is resolved from the same
    sponsor's sibling trial rows for the same drug, so approvals can be
    scored on the same stage-based prediction as failures.
    """
    from . import db

    cfg = rnpv_cfg or rnpv_mod.load_config()
    rows = [
        dict(r)
        for r in db.fetch_all(
            conn,
            """
            select nct_id, ticker, intervention_name, phases, overall_status
              from pipeline_program
             where overall_status in ('APPROVED_FOR_MARKETING','TERMINATED','WITHDRAWN')
            """,
        )
    ]
    phases_by_drug: dict[tuple[str, str], list[str]] = {}
    for r in db.fetch_all(
        conn,
        "select ticker, intervention_name, phases from pipeline_program where phases is not null",
    ):
        key = (str(r["ticker"] or "").upper(), str(r["intervention_name"] or "").lower())
        phases_by_drug[key] = list(r["phases"] or [])
    for row in rows:
        if row.get("phases"):
            continue
        if str(row.get("overall_status") or "").upper() != "APPROVED_FOR_MARKETING":
            continue
        key = (
            str(row.get("ticker") or "").upper(),
            str(row.get("intervention_name") or "").lower(),
        )
        sibling = phases_by_drug.get(key)
        if sibling:
            row["phases"] = sibling
    return approval_calibration(rows, cfg)
