"""ClinicalTrials.gov pipeline ingest (keyless API v2).

Fetches sponsor studies for covered tickers, stores raw payloads in the raw
zone, and upserts one `pipeline_program` row per NCT study. Sponsor matching
is by sponsor-term query plus a normalized-name check against the company's
legal name, so fuzzy term hits from other sponsors are dropped.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from typing import Any
from urllib.parse import quote_plus

from psycopg.types.json import Jsonb

from .. import db
from ..http import HttpClient
from ..rawstore import record_raw, write_raw
from ..run import record_run

log = logging.getLogger(__name__)

API_BASE = "https://clinicaltrials.gov/api/v2/studies"

# Sponsor search terms per ticker (v1: late-clinical set). Extend as coverage grows.
SPONSOR_TERMS: dict[str, str] = {
    "RVMD": "Revolution Medicines",
    "CYTK": "Cytokinetics",
    "KYMR": "Kymera Therapeutics",
    "PCVX": "Vaxcyte",
    "PRAX": "Praxis Precision Medicines",
    "PTGX": "Protagonist Therapeutics",
    "ROIV": "Immunovant",
    "SYRE": "Spyre Therapeutics",
    "SMMT": "Summit Therapeutics",
    "ARWR": "Arrowhead Pharmaceuticals",
    "INSM": "Insmed",
}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", name.lower()).strip()


_SUFFIXES = {"inc", "corp", "corporation", "company", "ltd", "limited", "plc", "llc", "and"}


def _sponsor_term(company_name: str) -> str:
    """Derive a CT.gov sponsor search term from a legal company name."""
    words = [w for w in _norm(company_name).split() if w not in _SUFFIXES]
    return " ".join(words[:4]) if words else company_name


def _sponsor_matches(sponsor_full_name: str, company_name: str, term: str) -> bool:
    sponsor = _norm(sponsor_full_name)
    term_norm = _norm(term)
    if term_norm and term_norm in sponsor:
        return True
    tokens = [t for t in _norm(company_name).split() if t not in {"inc", "corp", "ltd", "plc", "llc", "the"}]
    if len(tokens) >= 2:
        return tokens[0] in sponsor and tokens[1] in sponsor
    return bool(tokens) and tokens[0] in sponsor


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        parts = value.split("-")
        if len(parts) == 1:
            return date(int(parts[0]), 1, 1)
        if len(parts) == 2:
            return date(int(parts[0]), int(parts[1]), 1)
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except (ValueError, IndexError):
        return None


def parse_study(study: dict[str, Any]) -> dict[str, Any] | None:
    """Pure parser: CT.gov study JSON -> pipeline_program row (no company_id yet)."""
    protocol = study.get("protocolSection") or {}
    ident = protocol.get("identificationModule") or {}
    nct_id = ident.get("nctId")
    if not nct_id:
        return None
    sponsor = ((protocol.get("sponsorCollaboratorsModule") or {}).get("leadSponsor") or {})
    org = ident.get("organization") or {}
    design = protocol.get("designModule") or {}
    status = protocol.get("statusModule") or {}
    interventions = (protocol.get("armsInterventionsModule") or {}).get("interventions") or []
    drug_names = [
        iv.get("name") for iv in interventions
        if iv.get("type") in ("DRUG", "BIOLOGICAL", "COMBINATION_PRODUCT") and iv.get("name")
    ]
    conditions = (protocol.get("conditionsModule") or {}).get("conditions") or []
    enrollment = (design.get("enrollmentInfo") or {}).get("count")
    upd = status.get("lastUpdatePostDateStruct") or {}
    return {
        "nct_id": nct_id,
        "sponsor_name": sponsor.get("name") or org.get("fullName"),
        "intervention_name": drug_names[0] if drug_names else (ident.get("briefTitle") or "")[:200],
        "other_names": [n for iv in interventions for n in (iv.get("otherNames") or [])] + drug_names[1:],
        "conditions": conditions,
        "phases": design.get("phases") or [],
        "overall_status": status.get("overallStatus"),
        "start_date": _parse_date((status.get("startDateStruct") or {}).get("date")),
        "primary_completion_date": _parse_date((status.get("primaryCompletionDateStruct") or {}).get("date")),
        "completion_date": _parse_date((status.get("completionDateStruct") or {}).get("date")),
        "enrollment": int(enrollment) if isinstance(enrollment, int) else None,
        "lead_sponsor_class": sponsor.get("class") or org.get("class"),
        "source_update_date": _parse_date(upd.get("date") if isinstance(upd, dict) else None),
    }


def _study_unchanged(existing: dict[str, Any] | None, parsed: dict[str, Any]) -> bool:
    """True when CT.gov payload fields match the stored row — caller can
    skip the raw write + upsert entirely. Weekly re-ingest of sponsor
    study lists otherwise rewrites every unchanged study each run."""

    def _d(value: Any) -> str | None:
        return str(value)[:10] if value else None

    if not existing:
        return False
    return (
        str(existing.get("overall_status") or "") == str(parsed.get("overall_status") or "")
        and _d(existing.get("source_update_date")) == _d(parsed.get("source_update_date"))
        and _d(existing.get("primary_completion_date"))
        == _d(parsed.get("primary_completion_date"))
        and _d(existing.get("completion_date")) == _d(parsed.get("completion_date"))
        and list(existing.get("phases") or []) == list(parsed.get("phases") or [])
        and (existing.get("enrollment") or None) == (parsed.get("enrollment") or None)
        and str(existing.get("intervention_name") or "")
        == str(parsed.get("intervention_name") or "")
    )


def fetch_sponsor_studies(client: HttpClient, sponsor_term: str, *, page_size: int = 200) -> list[dict[str, Any]]:
    """All studies for a sponsor term, following API pagination."""
    studies: list[dict[str, Any]] = []
    token: str | None = None
    while True:
        url = (
            f"{API_BASE}?query.term={quote_plus(sponsor_term)}"
            f"&pageSize={page_size}&format=json"
        )
        if token:
            url += f"&pageToken={quote_plus(token)}"
        payload = client.get_json(url)
        if not isinstance(payload, dict):
            break
        studies.extend(payload.get("studies") or [])
        token = payload.get("nextPageToken")
        if not token:
            break
    return studies


def ingest_tickers(conn, tickers: list[str], *, client: HttpClient | None = None) -> dict[str, Any]:
    """Ingest pipeline programs for the given tickers (upsert by NCT id)."""
    own_client = client is None
    client = client or HttpClient()
    stats: dict[str, Any] = {
        "tickers": {}, "studies_seen": 0, "studies_matched": 0, "studies_skipped_unchanged": 0,
    }
    try:
        for ticker in tickers:
            ticker = ticker.upper()
            company = db.fetch_one(
                conn,
                "select company_id, ticker, name from company where ticker = %s",
                (ticker,),
            )
            if not company:
                stats["tickers"][ticker] = {"error": "company not found"}
                continue
            term = SPONSOR_TERMS.get(ticker) or _sponsor_term(company["name"])
            with record_run(
                conn, source="clinicaltrials.gov", dataset=f"pipeline_{ticker.lower()}",
                params={"ticker": ticker, "sponsor_term": term},
            ) as handle:
                studies = fetch_sponsor_studies(client, term)
                matched = 0
                for study in studies:
                    parsed = parse_study(study)
                    if not parsed:
                        continue
                    if not _sponsor_matches(parsed["sponsor_name"] or "", company["name"], term):
                        continue
                    matched += 1
                    existing = db.fetch_one(
                        conn,
                        """
                        select overall_status, phases, enrollment,
                               primary_completion_date, completion_date, source_update_date,
                               intervention_name
                          from pipeline_program where nct_id = %s
                        """,
                        (parsed["nct_id"],),
                    )
                    if _study_unchanged(dict(existing) if existing else None, parsed):
                        stats["studies_skipped_unchanged"] += 1
                        continue
                    content = json.dumps(study, sort_keys=True).encode()
                    ref = write_raw(
                        source="clinicaltrials.gov", dataset=f"studies_{ticker.lower()}",
                        as_of=date.today(), content=content,
                        url=f"{API_BASE}?query.id={parsed['nct_id']}", ext="json",
                    )
                    record_raw(conn, ref, handle.run_id if handle else None)
                    conn.execute(
                        """
                        insert into pipeline_program
                          (nct_id, company_id, ticker, sponsor_name, intervention_name,
                           other_names, conditions, phases, overall_status, start_date,
                           primary_completion_date, completion_date, enrollment,
                           lead_sponsor_class, source_update_date, raw, updated_at)
                        values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())
                        on conflict (nct_id) do update set
                          company_id = excluded.company_id,
                          ticker = excluded.ticker,
                          sponsor_name = excluded.sponsor_name,
                          intervention_name = excluded.intervention_name,
                          other_names = excluded.other_names,
                          conditions = excluded.conditions,
                          phases = excluded.phases,
                          overall_status = excluded.overall_status,
                          start_date = excluded.start_date,
                          primary_completion_date = excluded.primary_completion_date,
                          completion_date = excluded.completion_date,
                          enrollment = excluded.enrollment,
                          lead_sponsor_class = excluded.lead_sponsor_class,
                          source_update_date = excluded.source_update_date,
                          raw = excluded.raw,
                          updated_at = now()
                        """,
                        (
                            parsed["nct_id"], company["company_id"], ticker,
                            parsed["sponsor_name"], parsed["intervention_name"],
                            Jsonb(parsed["other_names"]), Jsonb(parsed["conditions"]),
                            Jsonb(parsed["phases"]), parsed["overall_status"],
                            parsed["start_date"], parsed["primary_completion_date"],
                            parsed["completion_date"], parsed["enrollment"],
                            parsed["lead_sponsor_class"], parsed["source_update_date"],
                            Jsonb({}),  # full payload lives in raw zone (docs/22)
                        ),
                    )
                stats["studies_seen"] += len(studies)
                stats["studies_matched"] += matched
                stats["tickers"][ticker] = {"seen": len(studies), "matched": matched}
    finally:
        if own_client:
            client.close()
    return stats
