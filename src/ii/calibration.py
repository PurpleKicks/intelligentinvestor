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


def quintile_buckets(pairs: list[tuple[float, float]], n_buckets: int = 5) -> list[dict[str, Any]]:
    """Bucket (gap, forward_return) pairs by gap quintile. Pure."""
    if not pairs:
        return []
    ordered = sorted(pairs, key=lambda p: p[0])
    size = max(1, len(ordered) // n_buckets)
    buckets = []
    for i in range(n_buckets):
        chunk = ordered[i * size : (i + 1) * size] if i < n_buckets - 1 else ordered[i * size :]
        if not chunk:
            continue
        buckets.append(
            {
                "bucket": i,
                "n": len(chunk),
                "gap_mean": round(sum(p[0] for p in chunk) / len(chunk), 3),
                "fwd_mean": round(sum(p[1] for p in chunk) / len(chunk), 4),
                "hit_rate": round(sum(1 for p in chunk if p[1] > 0) / len(chunk), 3),
            }
        )
    return buckets


def gap_forward_study(conn, dates: list) -> dict[str, Any]:
    """Does the generic fair-value gap predict forward returns?

    For each past date T: recompute generic valuations point-in-time
    (fundamentals as filed by T), record fair_mid/price, pair with the
    realised return to the latest stored price. Caveats: peer sets are
    current-state (composition drift is mild over 1-2 years); pipeline/
    promise lenses are excluded because CT.gov history is current-state
    only — this validates the generic stack for commercial/devices/tools.
    """
    from . import db, fundamentals, peers, valuation

    config = fundamentals.load_config()
    hc = {
        str(r["ticker"]).upper()
        for r in db.fetch_all(
            conn,
            "select ticker from company where sector_key = 'health_care' and ticker is not null",
        )
    }
    latest_price: dict[str, float] = {}
    for r in db.fetch_all(
        conn,
        """
        select symbol, close from prices_daily p
         where date = (select max(date) from prices_daily where symbol = p.symbol)
        """,
    ):
        if r.get("close"):
            latest_price[str(r["symbol"]).upper()] = float(r["close"])
    pairs: list[tuple[float, float]] = []
    for as_of in dates:
        snaps = fundamentals.snapshots(conn, as_of=as_of)
        by_id = {row["company_id"]: row for row in snaps}
        for snap in snaps:
            ticker = str(snap.get("ticker") or "").upper()
            if ticker not in hc or ticker not in latest_price:
                continue
            price_t = snap.get("price")
            if not price_t:
                continue
            peer_set = peers.for_company(conn, snap["company_id"])
            peer_rows = [
                by_id[m["company_id"]]
                for m in (peer_set or {}).get("members", [])
                if m["company_id"] in by_id
            ]
            try:
                result = valuation.compute_valuation(dict(snap), peer_rows, peer_set, config)
            except Exception:
                continue
            mid = result.get("fair_mid")
            if not mid or mid <= 0:
                continue
            fwd = latest_price[ticker] / float(price_t) - 1.0
            pairs.append((float(mid) / float(price_t), float(fwd)))
    return {
        "dates": [d.isoformat() for d in dates],
        "n_pairs": len(pairs),
        "buckets": quintile_buckets(pairs),
        "note": (
            "Generic stack only (no promise/pipeline lens — CT.gov history "
            "is current-state); peer sets current-state; forward = to latest "
            "stored price. Bucket 0 = cheapest gap (low fair/price)."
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
