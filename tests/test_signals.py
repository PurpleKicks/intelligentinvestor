"""Automated signal derivation tests (Phase 4F tightening, docs/11 §9):
classifier phrases, derivation precedence, overlay merge semantics."""

from __future__ import annotations

from datetime import date

from ii.signals import (
    classify_text,
    derive_entry,
    merge_overlay,
    overlay_due,
)


def test_classify_approval_crl_positive_negative() -> None:
    approved = classify_text("FDA approves daraxonrasib for pancreatic cancer", 3)
    assert approved["approved_us"] is True
    assert approved["tier"] == "positive_pivotal"

    crl = classify_text("FDA issues Complete Response Letter for ivonescimab BLA", 3)
    assert crl["tier"] == "negative" and crl["approved_us"] is False

    pivotal = classify_text("Study met its primary endpoint in Phase 3", 3)
    assert pivotal["tier"] == "positive_pivotal"

    early = classify_text("Positive topline results from Phase 2 study", 2)
    assert early["tier"] == "positive_early"

    missed = classify_text("Trial did not meet the primary endpoint", 3)
    assert missed["tier"] == "negative"

    # Stage from nearby text beats the company-level hint: Phase 1/2 data
    # must not inherit "pivotal" from an unrelated Phase-3 program.
    early_text = (
        "Results from the Phase 1/2 Part A study: positive topline results "
        "showed a 77% reduction in seizures"
    )
    assert classify_text(early_text, 3)["tier"] == "positive_early"

    assert classify_text("Quarterly earnings summary with routine updates", 2) is None


def test_classify_attribution_and_negation_guards() -> None:
    # Approval of a *different* drug in boilerplate must not attribute to ours.
    boilerplate = (
        "LISRAYA (brepocitinib) is FDA-approved for dermatomyositis. "
        + "pipeline includes IMVT-1402 in Phase 2 development. " * 3
    )
    assert classify_text(boilerplate, 2, ["IMVT-1402"]) is None
    # Negated approval is not an approval.
    negated = "IMVT-1402 has not been approved by the FDA for this indication."
    assert classify_text(negated, 2, ["IMVT-1402"]) is None
    # Substring trap: olpasiran must not match plozasiran approval text.
    other = "FDA approval of REDEMPLO (plozasiran) for triglycerides announced."
    assert classify_text(other, 3, ["olpasiran"]) is None
    # Genuine near-drug approval still classifies.
    genuine = "The FDA approved daraxonrasib for metastatic pancreatic cancer."
    hit = classify_text(genuine, 3, ["daraxonrasib"])
    assert hit["approved_us"] is True
    # Directionality: approval of a *different* product in the same sentence
    # must not attribute to our drug; the positive-data clause still counts.
    mixed = (
        "Highlights positive Phase 3 data for intismeran and U.S. FDA "
        "approval of mFLUSIVA, the Company's fifth approved product."
    )
    mhit = classify_text(mixed, 3, ["intismeran"])
    assert mhit["approved_us"] is False
    assert mhit["tier"] == "positive_pivotal"


def test_derive_approved_beats_negative_headline() -> None:
    entry = derive_entry(
        ct_rows=[],
        label_hit=True,
        headlines=[
            (date(2026, 11, 15), "FDA issues Complete Response Letter for the drug", 3),
        ],
        as_of=date(2026, 12, 28),
    )
    assert entry["approved_us"] is True
    assert entry["signal"] == "positive_pivotal"
    assert entry["checked_as_of"] == "2026-12-28"


def test_derive_latest_decisive_headline_wins() -> None:
    entry = derive_entry(
        ct_rows=[],
        label_hit=False,
        headlines=[
            (date(2026, 1, 10), "Positive topline results from Phase 3 study", 3),
            (date(2026, 11, 15), "Complete Response Letter issued by FDA", 3),
        ],
        as_of=date(2026, 12, 28),
    )
    assert entry["signal"] == "negative"
    assert entry["approved_us"] is False


def test_derive_ct_approved_and_terminated() -> None:
    approved_row = {
        "nct_id": "NCT1",
        "overall_status": "APPROVED_FOR_MARKETING",
        "phases": [],
        "primary_completion_date": None,
    }
    entry = derive_entry(
        ct_rows=[approved_row], label_hit=False, headlines=[], as_of=date(2026, 12, 28)
    )
    assert entry["approved_us"] is True
    assert entry["signal"] == "positive_pivotal"

    terminated = {
        "nct_id": "NCT2",
        "overall_status": "TERMINATED",
        "phases": ["PHASE3"],
        "primary_completion_date": date(2026, 1, 1),
    }
    entry2 = derive_entry(
        ct_rows=[terminated], label_hit=False, headlines=[], as_of=date(2026, 12, 28)
    )
    assert entry2["signal"] == "negative"

    empty = derive_entry(ct_rows=[], label_hit=False, headlines=[], as_of=date(2026, 12, 28))
    assert empty["signal"] is None and empty["approved_us"] is False


def _promise_cfg(lead_extra=None):
    lead = {"match": "drugx", "signal": "none", "global_peak_usd": {"base": 1_000_000_000}}
    lead.update(lead_extra or {})
    return {"companies": {"AAA": {"checked_as_of": "2026-01-01", "lead": lead, "followers": []}}}


def test_merge_overlay_precedence() -> None:
    overlay = {
        "companies": {
            "AAA": {
                "checked_as_of": "2026-12-28",
                "signal": "positive_pivotal",
                "approved_us": True,
                "evidence": [{"source": "openfda_label"}],
            }
        }
    }
    merged = merge_overlay(_promise_cfg(), overlay)
    lead = merged["companies"]["AAA"]["lead"]
    assert lead["signal"] == "positive_pivotal"
    assert lead["signal_source"] == "auto"
    assert lead["approved_us"] is True
    assert lead["auto_evidence"] == [{"source": "openfda_label"}]
    assert merged["companies"]["AAA"]["checked_as_of"] == "2026-12-28"

    manual = merge_overlay(_promise_cfg({"signal_override": "negative"}), overlay)
    lead_m = manual["companies"]["AAA"]["lead"]
    assert lead_m["signal"] == "negative"
    assert lead_m["signal_source"] == "manual_override"
    assert lead_m["signal_conflict"] is True
    assert lead_m["approved_us"] is True  # approval evidence still OR-ed in

    # Differing auto tier vs explicit manual tier: manual kept, conflict set
    # (setting-specific human judgement is never silently overwritten).
    differing = merge_overlay(
        _promise_cfg({"signal": "positive_early"}),
        {
            "companies": {
                "AAA": {
                    "checked_as_of": "2026-12-28",
                    "signal": "positive_pivotal",
                    "approved_us": False,
                    "evidence": [],
                }
            }
        },
    )
    lead_d = differing["companies"]["AAA"]["lead"]
    assert lead_d["signal"] == "positive_early"
    assert lead_d["signal_conflict"] is True

    confirming = merge_overlay(
        _promise_cfg({"signal": "positive_early"}),
        {
            "companies": {
                "AAA": {
                    "checked_as_of": "2026-12-28",
                    "signal": "positive_early",
                    "approved_us": False,
                    "evidence": [],
                }
            }
        },
    )
    lead_c = confirming["companies"]["AAA"]["lead"]
    assert lead_c["signal_source"] == "auto_confirmed"
    assert lead_c["signal_conflict"] is False

    no_evidence = merge_overlay(
        _promise_cfg(),
        {
            "companies": {
                "AAA": {
                    "checked_as_of": "2026-12-28",
                    "signal": None,
                    "approved_us": False,
                    "evidence": [],
                }
            }
        },
    )
    lead_n = no_evidence["companies"]["AAA"]["lead"]
    assert lead_n["signal"] == "none"  # manual fallback untouched
    assert lead_n.get("signal_source", "manual") == "manual"
    assert no_evidence["companies"]["AAA"]["checked_as_of"] == "2026-12-28"


def test_overlay_due_weekly() -> None:
    assert overlay_due(None, date(2026, 12, 28)) is True
    assert overlay_due(date(2026, 12, 27), date(2026, 12, 28)) is False
    assert overlay_due(date(2026, 12, 20), date(2026, 12, 28)) is True
