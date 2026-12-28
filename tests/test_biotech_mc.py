"""Phase 4F tests: indication PoS, reimbursement coverage, MC engine,
financing state, calibration helpers, valuation wire-through."""

from __future__ import annotations

from datetime import date

import pytest

from ii import biotech_mc
from ii.biotech_mc import brier_score, reliability_buckets, simulate_company_mc
from ii.rnpv import load_config, program_value, ptrs
from ii.valuation import compute_valuation

CFG = load_config()
MC_CFG = biotech_mc.load_mc_config()


def _prog(**overrides):
    prog = {
        "intervention": "DrugX",
        "nct_id": "NCT1",
        "area": "oncology",
        "ptrs": 0.44,
        "rnpv_usd": 400_000_000.0,
        "unrisked_npv_usd": 1_000_000_000.0,
        "launch_offset_years": 4.0,
    }
    prog.update(overrides)
    return prog


def _company(**overrides):
    company = {
        "cash": 5_000_000_000.0,
        "total_debt": 0.0,
        "shares": 100_000_000.0,
        "archetype": "late_clinical_biotech",
        "price": 50.0,
        "annual_burn_usd": 100_000_000.0,
        "cash_runway_years": 50.0,
    }
    company.update(overrides)
    return company


# ---------------------------------------------------------------- PoS areas


def test_therapeutic_area_ptrs_ordering() -> None:
    # BIO 2011-2020 sourced sets: hematology (LOA 23.9%) towers over
    # oncology (5.3%); neurology (5.9%) below overall (7.9%).
    def p1(area):
        return ptrs(1, CFG["transition_probabilities"][area])

    assert p1("hematology") == pytest.approx(0.239, abs=0.002)
    assert p1("metabolic") == pytest.approx(0.155, abs=0.002)
    assert p1("infectious_disease") == pytest.approx(0.132, abs=0.002)
    assert p1("neurology") == pytest.approx(0.059, abs=0.002)
    assert p1("hematology") > p1("overall") > p1("oncology")


# ---------------------------------------------------------------- coverage


def test_coverage_haircut_scales_commercial_value() -> None:
    base = program_value(
        peak_sales_usd=1_000_000_000,
        stage=3,
        area="oncology",
        modality="small_molecule",
        cfg=CFG,
        as_of=date(2026, 12, 10),
        coverage_fraction=1.0,
    )
    restricted = program_value(
        peak_sales_usd=1_000_000_000,
        stage=3,
        area="oncology",
        modality="small_molecule",
        cfg=CFG,
        as_of=date(2026, 12, 10),
        coverage_fraction=0.3,
    )
    assert restricted["coverage_fraction"] == 0.3
    assert restricted["unrisked_npv_usd"] < base["unrisked_npv_usd"] * 0.5
    assert restricted["rnpv_usd"] < base["rnpv_usd"]


def test_default_coverage_is_neutral_unless_overridden() -> None:
    # 2026-12-28 decision: no universal haircut (peaks already net/realised);
    # coverage bites only via an explicit per-program override.
    out = program_value(
        peak_sales_usd=1_000_000_000,
        stage=3,
        area="oncology",
        modality="small_molecule",
        cfg=CFG,
        as_of=date(2026, 12, 10),
    )
    assert out["coverage_fraction"] == pytest.approx(1.0)


def test_aduhelm_like_low_coverage_collapses_value() -> None:
    # Case fixture: FDA-approved but payer-restricted (marginal efficacy,
    # high price) — realised value is a fraction of the approved peak.
    full = program_value(
        peak_sales_usd=3_000_000_000,
        stage=3,
        area="neurology",
        modality="biologic",
        cfg=CFG,
        as_of=date(2021, 6, 1),
        primary_completion_date=date(2021, 6, 1),
        coverage_fraction=0.9,
    )
    restricted = program_value(
        peak_sales_usd=3_000_000_000,
        stage=3,
        area="neurology",
        modality="biologic",
        cfg=CFG,
        as_of=date(2021, 6, 1),
        primary_completion_date=date(2021, 6, 1),
        coverage_fraction=0.3,
    )
    assert restricted["rnpv_usd"] < full["rnpv_usd"] * 0.45


def test_humira_like_early_cliff_cuts_value() -> None:
    # Case fixture: long exclusivity vs imminent LOE at the same peak.
    long_excl = program_value(
        peak_sales_usd=10_000_000_000,
        stage=3,
        area="overall",
        modality="biologic",
        cfg=CFG,
        as_of=date(2020, 1, 1),
        exclusivity_years=12,
        coverage_fraction=1.0,
    )
    cliffed = program_value(
        peak_sales_usd=10_000_000_000,
        stage=3,
        area="overall",
        modality="biologic",
        cfg=CFG,
        as_of=date(2020, 1, 1),
        exclusivity_years=1,
        coverage_fraction=1.0,
    )
    assert cliffed["unrisked_npv_usd"] < long_excl["unrisked_npv_usd"] * 0.6


# ------------------------------------------------------------------ MC core


def test_mc_deterministic_given_seed() -> None:
    a = simulate_company_mc(_company(), [_prog()], MC_CFG, n_paths=500, seed=7)
    b = simulate_company_mc(_company(), [_prog()], MC_CFG, n_paths=500, seed=7)
    assert a == b
    assert a["per_share_p10"] <= a["per_share_p50"] <= a["per_share_p90"]


def test_mc_approval_rate_tracks_input_ptrs() -> None:
    out = simulate_company_mc(_company(), [_prog(ptrs=0.44)], MC_CFG, n_paths=4000, seed=3)
    assert out["programs"][0]["approval_rate_sim"] == pytest.approx(0.44, abs=0.04)


def test_mc_correlation_raises_platform_variance() -> None:
    progs = [_prog(intervention=f"D{i}", ptrs=0.5) for i in range(10)]
    indep_cfg = {**MC_CFG, "correlation": {"platform_biotech": 0.0, "default": 0.0}}
    corr_cfg = {**MC_CFG, "correlation": {"platform_biotech": 0.9, "default": 0.9}}
    company = _company(archetype="platform_biotech")
    indep = simulate_company_mc(company, progs, indep_cfg, n_paths=3000, seed=11)
    corr = simulate_company_mc(company, progs, corr_cfg, n_paths=3000, seed=11)
    spread_indep = indep["per_share_p90"] - indep["per_share_p10"]
    spread_corr = corr["per_share_p90"] - corr["per_share_p10"]
    assert spread_corr > spread_indep * 1.3


def test_mc_financing_failure_collapses_to_cash_floor() -> None:
    cfg = {
        **MC_CFG,
        "financing": {**MC_CFG["financing"], "failure_prob_runway_lt_1y": 1.0},
    }
    company = _company(cash=50_000_000.0, cash_runway_years=0.5)
    out = simulate_company_mc(company, [_prog()], cfg, n_paths=500, seed=5)
    assert out["financing_failure_rate"] == 1.0
    # Net-cash floor per (diluted) share caps every path.
    assert out["per_share_p90"] <= 0.5 + 1e-9


def test_mc_dilution_reduces_per_share() -> None:
    funded = simulate_company_mc(_company(), [_prog()], MC_CFG, n_paths=1000, seed=9)
    short = simulate_company_mc(
        _company(cash=100_000_000.0, annual_burn_usd=200_000_000.0, cash_runway_years=5.0),
        [_prog()],
        MC_CFG,
        n_paths=1000,
        seed=9,
    )
    assert short["expected_dilution_fraction"] > 0
    assert short["per_share_p50"] < funded["per_share_p50"]


def test_mc_cure_pool_damping_lowers_value() -> None:
    # Majority-success program so the median path is a success path and the
    # damping (prevalence burns off) is visible in p50, not only in the mean.
    plain = simulate_company_mc(_company(), [_prog(ptrs=0.65)], MC_CFG, n_paths=1500, seed=13)
    cure = simulate_company_mc(
        _company(), [_prog(ptrs=0.65, cure=True)], MC_CFG, n_paths=1500, seed=13
    )
    assert cure["programs"][0]["cure"] is True
    assert cure["per_share_p50"] < plain["per_share_p50"]
    assert cure["per_share_mean"] < plain["per_share_mean"]


def test_mc_per_share_floors_at_zero() -> None:
    out = simulate_company_mc(
        _company(cash=0.0, total_debt=0.0),
        [_prog()],
        MC_CFG,
        corp_pv_usd=50_000_000_000.0,
        n_paths=200,
        seed=2,
    )
    assert out["per_share_p90"] == 0.0


def test_mc_returns_none_without_shares_or_programs() -> None:
    assert simulate_company_mc(_company(shares=0), [_prog()], MC_CFG) is None
    assert simulate_company_mc(_company(), [], MC_CFG) is None


# -------------------------------------------------------------- calibration


def test_brier_and_reliability_helpers() -> None:
    assert brier_score([1.0, 0.0], [True, False]) == 0.0
    assert brier_score([1.0, 0.0], [False, True]) == 1.0
    predicted = [0.1] * 10 + [0.9] * 10
    realised = [True] + [False] * 9 + [True] * 9 + [False]
    buckets = reliability_buckets(predicted, realised, n_buckets=5)
    low, high = buckets[0], buckets[-1]
    assert low["n"] == 10 and low["realised_rate"] == pytest.approx(0.1)
    assert high["n"] == 10 and high["realised_rate"] == pytest.approx(0.9)
    with pytest.raises(ValueError):
        brier_score([0.5], [])


# --------------------------------------------------------- valuation wiring


def _valuation_company():
    return {
        "ticker": "AAA",
        "archetype": "late_clinical_biotech",
        "price": 100.0,
        "price_date": date(2026, 12, 10),
        "shares": 100_000_000.0,
        "market_cap": 10_000_000_000.0,
        "enterprise_value": 9_500_000_000.0,
        "total_debt": 0.0,
        "cash": 500_000_000.0,
        "rnd": 300_000_000.0,
        "sga": 50_000_000.0,
        "revenue": 0.0,
        "net_income": -400_000_000.0,
        "fcf": -350_000_000.0,
        "operating_cash_flow": -350_000_000.0,
    }


def _valuation_kwargs():
    return {
        "history": {},
        "pipeline_programs": [
            {
                "nct_id": "NCT1",
                "intervention_name": "DrugX",
                "other_names": [],
                "phases": ["PHASE3"],
                "primary_completion_date": date(2028, 1, 1),
            }
        ],
        "peak_registry": [
            {
                "ticker": "AAA",
                "nct": "NCT1",
                "match": "drugx",
                "patients_us": 10000,
                "peak_penetration": 0.5,
                "net_price_usd": 100000,
                "modality": "small_molecule",
                "area": "oncology",
            }
        ],
        "rnpv_cfg": CFG,
        "promise_cfg": None,
    }


def test_approved_program_is_certain_and_launching_now() -> None:
    base = program_value(
        peak_sales_usd=1_000_000_000,
        stage=3,
        area="oncology",
        modality="small_molecule",
        cfg=CFG,
        as_of=date(2026, 12, 10),
        primary_completion_date=date(2028, 6, 1),
    )
    approved = program_value(
        peak_sales_usd=1_000_000_000,
        stage=3,
        area="oncology",
        modality="small_molecule",
        cfg=CFG,
        as_of=date(2026, 12, 10),
        primary_completion_date=date(2028, 6, 1),
        approved=True,
    )
    assert approved["ptrs"] == 1.0
    assert approved["approved"] is True
    assert approved["launch_offset_years"] == 0.0
    assert approved["expected_dev_cost_pv_usd"] == 0
    # No approval weighting and no development drag remains.
    assert approved["rnpv_usd"] == approved["unrisked_npv_usd"]
    assert approved["rnpv_usd"] > base["rnpv_usd"] * 2


def test_mc_peak_range_draw_widens_upside() -> None:
    ranged = _prog(
        ptrs=0.9,
        peak_global_usd=1_000_000_000,
        peak_low_usd=600_000_000,
        peak_high_usd=2_400_000_000,
    )
    plain = _prog(ptrs=0.9)
    cfg = {**MC_CFG, "peak_logsigma": 0.05}  # near-fixed peaks: range must drive spread
    no_cash = _company(cash=0.0, annual_burn_usd=0.0)
    a = simulate_company_mc(no_cash, [plain], cfg, n_paths=4000, seed=21)
    b = simulate_company_mc(no_cash, [ranged], cfg, n_paths=4000, seed=21)
    assert b["per_share_p90"] > a["per_share_p90"] * 1.25


def test_mc_wired_as_metrics_without_changing_fair_value() -> None:
    config = {
        "valuation": {
            "peer_min": 5,
            "methods": ["ev_sales", "pe", "fcf_yield"],
            "archetype_methods": {"late_clinical_biotech": []},
            "max_pe": 100,
            "min_fcf_yield": 0.01,
            "max_multiple_of_price": 10.0,
        }
    }
    plain = compute_valuation(_valuation_company(), [], None, config, **_valuation_kwargs())
    with_mc = compute_valuation(
        _valuation_company(), [], None, config, mc_cfg=MC_CFG, **_valuation_kwargs()
    )
    assert "biotech_mc" in with_mc["diagnostics"]
    assert "biotech_mc" not in plain["diagnostics"]
    mc = with_mc["diagnostics"]["biotech_mc"]
    assert mc["anchor"] == "rnpv_sotp_conservative"
    assert mc["per_share_p10"] <= mc["per_share_p50"] <= mc["per_share_p90"]
    # The MC is a distribution around rNPV: headline fair values unchanged.
    assert with_mc["fair_mid"] == plain["fair_mid"]
    assert with_mc["fair_low"] == plain["fair_low"]
    assert with_mc["fair_high"] == plain["fair_high"]


def test_mc_reanchors_to_promise_base_when_registered() -> None:
    # 2026-12-28 decision: promise-registered names simulate around the
    # conditional promise base (conditional PoS, global peaks), so MC
    # percentiles are comparable to the promise panel — not the US floor.
    config = {
        "valuation": {
            "peer_min": 5,
            "methods": ["ev_sales", "pe", "fcf_yield"],
            "archetype_methods": {"late_clinical_biotech": []},
            "max_pe": 100,
            "min_fcf_yield": 0.01,
            "max_multiple_of_price": 10.0,
        }
    }
    promise_cfg = {
        "signal_multipliers": {"none": 1.0, "positive_pivotal": 1.9},
        "pos_cap": 0.95,
        "platform_uplift": 1.25,
        "deal_multiple_ev_to_peak": {"1": 0.5, "2": 1.5, "3": 2.5, "4": 4.5},
        "financing_haircut_runway_lt_1y": 0.15,
        "companies": {
            "AAA": {
                "lead": {
                    "match": "drugx",
                    "signal": "positive_pivotal",
                    "global_peak_usd": {
                        "low": 1_000_000_000,
                        "base": 2_000_000_000,
                        "high": 4_000_000_000,
                    },
                },
                "followers": [],
            }
        },
    }
    kwargs = _valuation_kwargs()
    kwargs["promise_cfg"] = promise_cfg
    mc_cfg = {**MC_CFG, "paths_default": 8000}
    result = compute_valuation(_valuation_company(), [], None, config, mc_cfg=mc_cfg, **kwargs)
    mc = result["diagnostics"]["biotech_mc"]
    assert mc["anchor"] == "promise_base_conditional"
    # Stage-3 oncology base 0.4416 x positive-pivotal 1.9 = 0.839 conditional.
    assert mc["programs"][0]["ptrs_input"] == pytest.approx(0.839, abs=0.01)
    # Mean sits in the promise neighbourhood (dilution/floor may pull it
    # below the promise base, which carries no financing-dilution state).
    promise_base = result["diagnostics"]["promise"]["promise_base_per_share"]
    assert 0.4 * promise_base <= mc["per_share_mean"] <= 1.15 * promise_base


def test_commercial_pharma_phase3_without_recipe_is_flagged() -> None:
    # Coverage audit (docs/11 §9): binary pipeline risk must not be silent
    # when a commercial-pharma name has Phase-3 programs but no recipe.
    config = {
        "valuation": {
            "peer_min": 5,
            "methods": ["ev_sales", "pe", "fcf_yield"],
            "archetype_methods": {"commercial_pharma": ["pe"]},
            "max_pe": 100,
            "min_fcf_yield": 0.01,
            "max_multiple_of_price": 10.0,
            "discount": {
                "years": 10,
                "risk_free": 0.04,
                "equity_risk_premium": 0.05,
                "tax_rate": 0.21,
                "beta": {"default": 1.0},
            },
        }
    }
    company = _valuation_company()
    company["archetype"] = "commercial_pharma"
    company["ticker"] = "ZZZ"
    result = compute_valuation(
        company,
        [],
        None,
        config,
        pipeline_programs=[{"nct_id": "NCT9", "intervention_name": "DrugZ", "phases": ["PHASE3"]}],
        peak_registry=[],
        rnpv_cfg=CFG,
        promise_cfg=None,
    )
    flag = result["diagnostics"].get("pipeline_not_in_value")
    assert flag is not None
    assert flag["phase3_program_count"] == 1
