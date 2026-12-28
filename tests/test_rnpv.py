"""Phase 4D tests: rNPV engine, peak-registry matching, LOE cliffs, trials parser."""

from __future__ import annotations

from datetime import date

import pytest

from ii import db
from ii.ingest.trials import parse_study
from ii.rnpv import load_config, match_programs, program_value, ptrs, sotp_value
from ii.valuation import _projected_value

CFG = load_config()
ONCO = CFG["transition_probabilities"]["oncology"]
OVERALL = CFG["transition_probabilities"]["overall"]


def test_ptrs_matches_bio_base_rates() -> None:
    # Overall LOA from Phase 1 = 7.9% (BIO 2011-2020).
    assert ptrs(1, OVERALL) == pytest.approx(0.52 * 0.29 * 0.58 * 0.91, abs=0.002)
    # Oncology LOA from Phase 3 entry = 43.9%.
    assert ptrs(3, ONCO) == pytest.approx(0.48 * 0.92, abs=0.002)
    assert ptrs(3, ONCO) == pytest.approx(0.439, abs=0.01)


def test_program_value_risk_adjustment_and_peak_scaling() -> None:
    base = program_value(
        peak_sales_usd=1_000_000_000, stage=3, area="oncology", modality="small_molecule",
        cfg=CFG, as_of=date(2026, 12, 10), primary_completion_date=date(2028, 6, 1),
    )
    assert base["ptrs"] == pytest.approx(0.4416, abs=0.002)
    assert 0 < base["rnpv_usd"] < base["unrisked_npv_usd"]
    doubled = program_value(
        peak_sales_usd=2_000_000_000, stage=3, area="oncology", modality="small_molecule",
        cfg=CFG, as_of=date(2026, 12, 10), primary_completion_date=date(2028, 6, 1),
    )
    assert doubled["rnpv_usd"] > base["rnpv_usd"]


def test_earlier_stage_is_worth_less_at_same_peak() -> None:
    late = program_value(
        peak_sales_usd=1_000_000_000, stage=3, area="overall", modality="biologic",
        cfg=CFG, as_of=date(2026, 12, 10),
    )
    early = program_value(
        peak_sales_usd=1_000_000_000, stage=1, area="overall", modality="biologic",
        cfg=CFG, as_of=date(2026, 12, 10),
    )
    assert early["rnpv_usd"] < late["rnpv_usd"]
    assert early["ptrs"] < late["ptrs"]


def test_match_programs_prefers_highest_stage_and_nct() -> None:
    rows = [
        {"nct_id": "NCT00000001", "intervention_name": "DrugX dose study", "other_names": [], "phases": ["PHASE1"]},
        {"nct_id": "NCT00000002", "intervention_name": "DrugX pivotal", "other_names": [], "phases": ["PHASE3"]},
        {"nct_id": "NCT00000003", "intervention_name": "OtherDrug", "other_names": [], "phases": ["PHASE3"]},
    ]
    entries = [
        {"ticker": "AAA", "match": "drugx", "patients_us": 1000, "peak_penetration": 0.5, "net_price_usd": 100000},
    ]
    matched = match_programs(rows, entries, "AAA")
    assert len(matched) == 1
    assert matched[0]["nct_id"] == "NCT00000002"
    assert matched[0]["peak_sales_usd"] == 1000 * 0.5 * 100000

    nct_entries = [
        {"ticker": "AAA", "nct": "NCT00000001", "match": "drugx", "patients_us": 1000,
         "peak_penetration": 0.5, "net_price_usd": 100000},
    ]
    matched_nct = match_programs(rows, nct_entries, "AAA")
    assert matched_nct[0]["nct_id"] == "NCT00000001"


def test_sotp_implied_multiple_uncapped() -> None:
    company = {
        "cash": 500_000_000, "total_debt": 0.0, "shares": 100_000_000,
        "rnd": 300_000_000, "sga": 50_000_000, "archetype": "late_clinical_biotech",
        "price": 100.0,
    }
    programs = [{
        "nct_id": "NCT1", "intervention_name": "DrugX", "phases": ["PHASE3"],
        "primary_completion_date": date(2028, 1, 1),
        "peak_sales_usd": 1_000_000_000,
        "peak_entry": {"area": "oncology", "modality": "small_molecule"},
    }]
    out = sotp_value(company=company, programs=programs, cfg=CFG, as_of=date(2026, 12, 10))
    assert out is not None
    assert out["per_share"] > 0
    assert out["success_per_share"] > out["per_share"] > out["failure_per_share"]
    # Price ($100) is far above even the success value here, so the raw
    # implied multiple must exceed 1 (no silent clamping hides it).
    assert out["implied_pos_raw"] is not None and out["implied_pos_raw"] > 1.0
    assert out["implied_pos"] == 1.0


def test_loe_cliff_reduces_projected_value() -> None:
    plain = _projected_value(
        base=100.0, growth0=0.05, years=10, terminal_growth=0.025, wacc=0.09,
        shares=1.0, debt=0.0, cash=0.0,
    )
    cliffed = _projected_value(
        base=100.0, growth0=0.05, years=10, terminal_growth=0.025, wacc=0.09,
        shares=1.0, debt=0.0, cash=0.0, cliffs=[(3, 0.41)],
    )
    assert cliffed["enterprise_value"] < plain["enterprise_value"] * 0.8


def test_trials_parser_extracts_core_fields() -> None:
    study = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT00000001", "briefTitle": "DrugX in cancer", "organization": {"fullName": "Acme Bio", "class": "INDUSTRY"}},
            "sponsorCollaboratorsModule": {"leadSponsor": {"name": "Acme Bio", "class": "INDUSTRY"}},
            "statusModule": {
                "overallStatus": "RECRUITING",
                "startDateStruct": {"date": "2025-01"},
                "primaryCompletionDateStruct": {"date": "2028-06-01"},
                "lastUpdatePostDateStruct": {"date": "2026-11-06"},
            },
            "designModule": {"phases": ["PHASE3"], "enrollmentInfo": {"count": 400, "type": "ESTIMATED"}},
            "conditionsModule": {"conditions": ["Pancreatic Cancer"]},
            "armsInterventionsModule": {"interventions": [{"type": "DRUG", "name": "DrugX", "otherNames": ["ACME-1"]}]},
        }
    }
    row = parse_study(study)
    assert row is not None
    assert row["nct_id"] == "NCT00000001"
    assert row["intervention_name"] == "DrugX"
    assert row["phases"] == ["PHASE3"]
    assert row["primary_completion_date"] == date(2028, 6, 1)
    assert row["enrollment"] == 400
    assert "ACME-1" in row["other_names"]


@pytest.mark.db
def test_rvmd_has_rnpv_metrics_after_rebuild() -> None:
    try:
        conn = db.connect()
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"postgres unavailable: {exc}")
    try:
        row = db.fetch_one(
            conn,
            "select metrics from company_valuation v join company c using(company_id) where c.ticker = 'RVMD'",
        )
        count = db.fetch_one(conn, "select count(*) as n from pipeline_program where ticker = 'RVMD'")
    finally:
        conn.close()
    assert row and row["metrics"].get("rnpv"), "RVMD valuation must carry rNPV SOTP metrics"
    rnpv = row["metrics"]["rnpv"]
    assert rnpv["programs"], "expected at least one valued program"
    assert rnpv["per_share"] is not None
    assert int(count["n"]) > 0


# ---------------------------------------------------------------- promise regime (Phase 4E)


def test_conditional_pos_multiplier_and_cap() -> None:
    boosted = program_value(
        peak_sales_usd=1_000_000_000, stage=3, area="oncology", modality="small_molecule",
        cfg=CFG, as_of=date(2026, 12, 10), pos_multiplier=3.0,
    )
    assert boosted["ptrs_base"] == pytest.approx(0.4416, abs=0.002)
    assert boosted["ptrs"] == pytest.approx(0.95)  # capped, not >1


def _promise_fixture(price: float, lead_extra: dict | None = None, checked: bool = True):
    from ii.promise import compute_promise

    promise_cfg = {
        "signal_multipliers": {"none": 1.0, "positive_pivotal": 1.9},
        "pos_cap": 0.95,
        "platform_uplift": 1.25,
        "deal_multiple_ev_to_peak": {"1": 0.5, "2": 1.5, "3": 2.5, "4": 4.5},
        "financing_haircut_runway_lt_1y": 0.15,
        "companies": {
            "AAA": {
                **({"checked_as_of": "2026-12-10"} if checked else {}),
                "lead": {
                    "match": "drugx", "signal": "positive_pivotal",
                    "global_peak_usd": {"low": 1_000_000_000, "base": 2_000_000_000, "high": 4_000_000_000},
                    **(lead_extra or {}),
                },
                "followers": [],
            }
        },
    }
    company = {
        "cash": 500_000_000, "total_debt": 0.0, "shares": 100_000_000,
        "archetype": "late_clinical_biotech", "price": price, "cash_runway_years": 2.0,
    }
    rows = [{
        "nct_id": "NCT1", "intervention_name": "DrugX", "other_names": [],
        "phases": ["PHASE3"], "primary_completion_date": date(2028, 1, 1),
    }]
    matched = [{**rows[0], "peak_entry": {"modality": "small_molecule", "area": "oncology"}, "peak_sales_usd": 1_000_000_000}]
    conservative = {"per_share": 5.0, "corporate_cost_pv_usd": 100_000_000}
    return compute_promise(
        company=company, ticker="AAA", pipeline_rows=rows, matched_v1=matched,
        conservative=conservative, rnpv_cfg=CFG, promise_cfg=promise_cfg,
        as_of=date(2026, 12, 10),
    )


def test_promise_regime_classification() -> None:
    low = _promise_fixture(price=2.0)
    assert low is not None and low["regime"] == "undervalued"
    assert low["promise_low_per_share"] == 5.0

    mid_price = (low["promise_low_per_share"] + low["promise_high_per_share"]) / 2
    mid = _promise_fixture(price=mid_price)
    assert mid is not None and mid["regime"] == "fairly valued"
    assert mid["lead_ptrs_conditional"] > mid["lead_ptrs_base"]
    assert mid["programs"][0]["launch_offset_years"] > 0
    assert mid["programs"][0]["area"] == "oncology"

    high = _promise_fixture(price=low["promise_high_per_share"] * 3)
    assert high is not None and high["regime"] == "overvalued"
    assert high["implied_global_peak_scale"] is not None and high["implied_global_peak_scale"] > 3


def test_promise_approved_lead_and_signal_staleness() -> None:
    # Approved lead: approval is realised, not probabilistic (docs/11 §9).
    approved = _promise_fixture(price=2.0, lead_extra={"approved_us": True})
    assert approved["lead_ptrs_conditional"] == 1.0
    assert approved["programs"][0]["approved"] is True
    assert approved["programs"][0]["launch_offset_years"] == 0.0
    assert approved["signal_stale"] is False  # checked on as_of date
    undated = _promise_fixture(price=2.0, checked=False)
    assert undated["signal_stale"] is True
    assert undated["signal_checked_as_of"] is None


def test_promise_value_share_scales_peaks() -> None:
    full = _promise_fixture(price=2.0)
    shared = _promise_fixture(price=2.0, lead_extra={"value_share": 0.21})
    assert shared["programs"][0]["peak_global_usd"] == pytest.approx(
        full["programs"][0]["peak_global_usd"] * 0.21
    )
    assert shared["promise_base_per_share"] < full["promise_base_per_share"]


def test_promise_unregistered_ticker_returns_none() -> None:
    from ii.promise import compute_promise

    out = compute_promise(
        company={"shares": 1_000_000, "price": 10.0, "archetype": "late_clinical_biotech"},
        ticker="ZZZZ", pipeline_rows=[], matched_v1=[], conservative=None,
        rnpv_cfg=CFG, promise_cfg={"companies": {}}, as_of=date(2026, 12, 10),
    )
    assert out is None
