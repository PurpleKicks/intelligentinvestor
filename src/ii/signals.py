"""Automated promise-signal derivation (Phase 4F tightening, docs/11 §9).

Manual signal tiers in ``config/promise.yaml`` go stale silently — the
RVMD audit found an FDA approval (2026-08-26) missing from every registry.
This module derives signals from evidence the app already ingests:

* **CT.gov pipeline rows** (``pipeline_program``, trials ingest): matched
  lead programs with ``APPROVED_FOR_MARKETING`` status, or Phase-3
  terminated/withdrawn after readout.
* **openFDA drug labels**: a marketed US label for the generic name is
  hard evidence of FDA approval.
* **SEC 8-K exhibits** (press releases): conservative phrase classifier
  (approval / complete-response-letter / met-or-missed primary endpoint /
  positive topline), gated on the drug name appearing in the exhibit.

Outputs are written to the generated ``config/signal_overlay.yaml`` with
dated evidence snippets; ``promise.load_registry`` merges it (auto signal
fills manual blanks and confirms manual tiers; a differing auto tier is
flagged ``signal_conflict`` for human override via ``signal_override``;
``approved_us`` is OR-ed; absence of evidence never downgrades). The
overlay is refreshed by the weekly ``trials_signals`` step of the
autonomous refresh chain, or on demand via ``ii signals refresh``.
Pure derivation/classification functions are unit-tested; all network
collectors fail soft per source.
"""

from __future__ import annotations

import copy
import html
import logging
import re
from datetime import date
from typing import Any
from urllib.parse import quote

import yaml

from . import rnpv as rnpv_mod
from .config import get_settings
from .http import HttpClient

log = logging.getLogger(__name__)

LABEL_API = "https://api.fda.gov/drug/label.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
ARCHIVE_INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession}/index.json"
ARCHIVE_FILE_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession}/{name}"

OVERLAY_NAME = "signal_overlay.yaml"
MAX_8K_PER_TICKER = 25
LOOKBACK_DAYS = 400

# Conservative phrase tiers, checked in precedence order per text.
_APPROVAL_RE = re.compile(
    r"(fda|european commission|ema|mhra|pmda|health canada)[^.]{0,60}\bapprov\w+"
    r"|\bapprov\w+\s+(by|from)\s+(the\s+)?(fda|european commission|ema)\b"
    r"|\bmarketing authorization (granted|approved)\b",
    re.I,
)
_CRL_RE = re.compile(r"complete response letter", re.I)
_NEGATIVE_RE = re.compile(
    r"(did not meet|failed to meet|missed|did not achieve)[^.]{0,80}primary (endpoint|outcome)"
    r"|\bprimary endpoint (was )?not (met|achieved)\b",
    re.I,
)
_POSITIVE_RE = re.compile(
    r"positive (topl[i1]ne|results?|data)"
    r"|\bpositive phase\s*[123]\b"
    r"|\b(met|achieved|hit)\b[^.]{0,60}\bprimary (endpoint|outcome)\b",
    re.I,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def overlay_path():
    return get_settings().config_dir / OVERLAY_NAME


def overlay_due(checked: date | None, today: date, max_age_days: int = 7) -> bool:
    """Weekly cadence, mirroring prices_due/pipeline_due in refresh.py."""
    if checked is None:
        return True
    return (today - checked).days >= max_age_days


def strip_text(raw: str) -> str:
    text = _TAG_RE.sub(" ", raw)
    return _WS_RE.sub(" ", html.unescape(text)).strip()


def _snippet(text: str, start: int, width: int = 180) -> str:
    lo = max(0, start - 60)
    return text[lo : lo + width].strip()


def _near_drug(low: str, start: int, end: int, drug_names: list[str] | None) -> bool:
    """Attribution gate: a decisive phrase counts only in the same sentence
    as the drug name (boilerplate approval/pipeline mentions of *other*
    drugs in neighbouring sentences are the main false-positive source).
    Word-boundary match: "olpasiran" must not match "plozasiran"."""
    if not drug_names:
        return True
    lo = low.rfind(". ", max(0, start - 400), start)
    sent_start = lo + 2 if lo >= 0 else max(0, start - 400)
    hi = low.find(". ", end, min(len(low), end + 400))
    sent_end = hi + 1 if hi >= 0 else min(len(low), end + 400)
    sentence = low[sent_start:sent_end]
    # Same sentence AND close: run-on boilerplate sentences can run for
    # hundreds of characters with other drugs' approvals inside them.
    for n in drug_names:
        if not n:
            continue
        for dm in re.finditer(rf"\b{re.escape(n.lower())}\b", sentence):
            d_start, d_end = sent_start + dm.start(), sent_start + dm.end()
            distance = max(start - d_end, d_start - end, 0)
            if distance <= 120:
                return True
    return False


def _find_near(
    pattern: re.Pattern, low: str, drug_names: list[str] | None, *, approval: bool = False
):
    for m in pattern.finditer(low):
        if approval and re.search(
            r"\b(not|no|never)\s+(been\s+)?$", low[max(0, m.start() - 30) : m.start()]
        ):
            continue  # "not been approved by the FDA" is not an approval
        if _near_drug(low, m.start(), m.end(), drug_names):
            return m
    return None


def classify_text(
    text: str, stage: int | None, drug_names: list[str] | None = None
) -> dict[str, Any] | None:
    """Classify one press-release/filing text. Pure; approval > CRL >
    missed-primary > positive. Returns tier + snippet or None."""
    clean = strip_text(text)
    low = clean.lower()
    if drug_names:
        # Directional approval attribution: the drug must be the object of
        # the approval ("FDA approval of <drug>", "<drug> is FDA-approved"),
        # not merely in the same sentence as another product's approval
        # ("positive data for intismeran and FDA approval of mFLUSIVA").
        for _name in drug_names:
            if not _name:
                continue
            _esc = re.escape(_name.lower())
            for _pat in (
                rf"(fda|european commission|ema|mhra)[^.]{{0,40}}approv\w+[^.]{{0,60}}\b{_esc}\b",
                rf"\b{_esc}\b[^.]{{0,60}}(fda-approved|approved by (the )?(fda|ema|european commission))",
            ):
                _m = re.search(_pat, low)
                _negated = bool(
                    _m
                    and (
                        re.search(
                            r"\b(not|never)\b[^.]{0,40}approv",
                            low[_m.start() : _m.end()],
                        )
                        or re.search(
                            r"\b(not|no|never)\s+(been\s+)?$",
                            low[max(0, _m.start() - 30) : _m.start()],
                        )
                    )
                )
                if _m and not _negated:
                    return {
                        "tier": "positive_pivotal",
                        "approved_us": True,
                        "phrase": _m.group(0),
                        "snippet": _snippet(clean, _m.start()),
                    }
    else:
        m = _find_near(_APPROVAL_RE, low, drug_names, approval=True)
        if m:
            return {
                "tier": "positive_pivotal",
                "approved_us": True,
                "phrase": m.group(0),
                "snippet": _snippet(clean, m.start()),
            }
    m = _find_near(_CRL_RE, low, drug_names)
    if m:
        return {
            "tier": "negative",
            "approved_us": False,
            "phrase": m.group(0),
            "snippet": _snippet(clean, m.start()),
        }
    m = _find_near(_NEGATIVE_RE, low, drug_names)
    if m:
        return {
            "tier": "negative",
            "approved_us": False,
            "phrase": m.group(0),
            "snippet": _snippet(clean, m.start()),
        }
    m = _find_near(_POSITIVE_RE, low, drug_names)
    if m:
        # Stage from the text near the phrase beats the company-level hint:
        # a Phase 1/2 readout must not inherit "pivotal" from an unrelated
        # Phase-3 program elsewhere in the pipeline.
        window = low[max(0, m.start() - 400) : m.start() + 200]
        phases = re.findall(r"phase\s*([123])\b", window)
        eff_stage = int(phases[-1]) if phases else (stage or 0)
        tier = "positive_pivotal" if eff_stage >= 3 else "positive_early"
        return {
            "tier": tier,
            "approved_us": False,
            "phrase": m.group(0),
            "snippet": _snippet(clean, m.start()),
        }
    return None


def derive_entry(
    *,
    ct_rows: list[dict[str, Any]],
    label_hit: bool,
    headlines: list[tuple[date, str, int | None]],
    as_of: date,
    drug_names: list[str] | None = None,
) -> dict[str, Any]:
    """Combine evidence into one overlay entry. Pure.

    ``headlines`` items are (filed_date, exhibit_text, stage_hint).
    Approved (label / CT approved-for-marketing / approval headline)
    always wins; otherwise the latest dated decisive headline wins;
    a terminated Phase-3 CT program with past completion is negative
    evidence only when no headline evidence exists (termination alone
    is ambiguous, so it never overrides a positive headline).
    """
    evidence: list[dict[str, Any]] = []
    approved = False
    if label_hit:
        approved = True
        evidence.append(
            {
                "source": "openfda_label",
                "date": None,
                "detail": "marketed US drug label found for generic name",
            }
        )
    for row in ct_rows:
        if str(row.get("overall_status") or "").upper() == "APPROVED_FOR_MARKETING":
            approved = True
            evidence.append(
                {
                    "source": "ctgov",
                    "date": None,
                    "detail": f"{row.get('nct_id')} status APPROVED_FOR_MARKETING",
                }
            )
    decisive: list[tuple[date, dict[str, Any]]] = []
    for filed, text, stage in headlines:
        hit = classify_text(text, stage, drug_names)
        if hit:
            decisive.append((filed, hit))
            evidence.append(
                {
                    "source": "sec_8k",
                    "date": filed.isoformat(),
                    "tier": hit["tier"],
                    "approved_us": hit["approved_us"],
                    "phrase": hit["phrase"],
                    "snippet": hit["snippet"],
                }
            )
            if hit["approved_us"]:
                approved = True
    signal: str | None = None
    if approved:
        signal = "positive_pivotal"
    elif decisive:
        decisive.sort(key=lambda item: item[0])
        signal = decisive[-1][1]["tier"]
    else:
        for row in ct_rows:
            stage = rnpv_mod.stage_of(row.get("phases") or [])
            pcd = row.get("primary_completion_date")
            if isinstance(pcd, str):
                try:
                    pcd = date.fromisoformat(pcd[:10])
                except ValueError:
                    pcd = None
            if (
                stage is not None
                and stage >= 3
                and str(row.get("overall_status") or "").upper() in {"TERMINATED", "WITHDRAWN"}
                and isinstance(pcd, date)
                and pcd < as_of
            ):
                signal = "negative"
                evidence.append(
                    {
                        "source": "ctgov",
                        "date": pcd.isoformat(),
                        "tier": "negative",
                        "detail": f"{row.get('nct_id')} Phase 3 {row.get('overall_status')}",
                    }
                )
                break
    return {
        "checked_as_of": as_of.isoformat(),
        "signal": signal,
        "approved_us": approved,
        "evidence": evidence,
    }


def merge_overlay(promise_cfg: dict[str, Any], overlay: dict[str, Any] | None) -> dict[str, Any]:
    """Merge generated overlay into a promise registry copy. Pure.

    Precedence: ``signal_override`` (manual) always wins. Otherwise the
    auto-derived signal applies only when the manual tier is unset/none
    (fills blanks) or confirms it; a *differing* auto tier against an
    explicit manual tier is kept manual and flagged ``signal_conflict``
    for a human one-line override — setting-specific judgement (e.g. an
    FDA CRL for one indication vs positive data in another) is not
    something a headline classifier may silently overwrite.
    ``approved_us`` is OR-ed. ``checked_as_of`` is the newer of
    manual/overlay dates (staleness guard definition).
    """
    cfg = copy.deepcopy(promise_cfg)
    if not overlay:
        return cfg
    companies = cfg.get("companies") or {}
    for ticker, entry in (overlay.get("companies") or {}).items():
        comp = companies.get(str(ticker).upper())
        if not comp or not isinstance(entry, dict):
            continue
        lead = comp.get("lead") or {}
        manual = lead.get("signal_override") or lead.get("signal")
        auto = entry.get("signal")
        lead["signal_conflict"] = bool(auto and manual and auto != manual)
        if lead.get("signal_override"):
            lead["signal"] = lead["signal_override"]
            lead["signal_source"] = "manual_override"
        elif auto and manual in (None, "none"):
            lead["signal"] = auto
            lead["signal_source"] = "auto"
        elif auto and auto == manual:
            lead["signal_source"] = "auto_confirmed"
        else:
            lead.setdefault("signal_source", "manual")
        if entry.get("approved_us"):
            lead["approved_us"] = True
        lead["auto_evidence"] = entry.get("evidence") or []
        dates = [str(d)[:10] for d in (comp.get("checked_as_of"), entry.get("checked_as_of")) if d]
        if dates:
            comp["checked_as_of"] = max(dates)
    return cfg


def load_overlay() -> dict[str, Any] | None:
    path = overlay_path()
    if not path.exists():
        return None
    try:
        return yaml.safe_load(path.read_text())
    except Exception:  # generated file must never break valuation
        log.warning("signal overlay unreadable; ignoring", exc_info=True)
        return None


# ---------------------------------------------------------------- collectors


def _matched_ct_rows(
    rows: list[dict[str, Any]], names: list[str], nct: str | None
) -> list[dict[str, Any]]:
    needles = [n.lower() for n in names if n]
    out = []
    for row in rows:
        if nct and str(row.get("nct_id") or "").upper() == str(nct).upper():
            out.append(row)
            continue
        hay = " ".join(
            [str(row.get("intervention_name") or "")]
            + [str(x) for x in (row.get("other_names") or [])]
        ).lower()
        if any(re.search(rf"\b{re.escape(nd)}\b", hay) for nd in needles):
            out.append(row)
    return out


def _label_hit(client: HttpClient, generic_name: str) -> bool:
    if not generic_name or not generic_name.isalpha():
        return False
    url = f"{LABEL_API}?search=openfda.generic_name:%22{quote(generic_name.lower())}%22&limit=1"
    try:
        payload = client.get_json(url)
    except Exception:
        return False
    results = payload.get("results") if isinstance(payload, dict) else None
    return bool(results)


def _exhibit_texts(client: HttpClient, cik: str, as_of: date) -> list[tuple[date, str]]:
    """Recent 8-K exhibit (press release) texts for one CIK, fail-soft."""
    cik_int = str(int(str(cik).zfill(10)))
    try:
        payload = client.get_json(SUBMISSIONS_URL.format(cik=str(cik).zfill(10)))
    except Exception:
        return []
    recent = ((payload or {}).get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    dates = recent.get("filingDate") or []
    accessions = recent.get("accessionNumber") or []
    primaries = recent.get("primaryDocument") or []
    out: list[tuple[date, str]] = []
    picked = 0
    for form, filed, accession, primary in zip(forms, dates, accessions, primaries, strict=False):
        # Foreign private issuers (BNTX, ASND) furnish releases on 6-K.
        if form not in ("8-K", "6-K") or picked >= MAX_8K_PER_TICKER:
            continue
        try:
            filed_date = date.fromisoformat(str(filed)[:10])
        except ValueError:
            continue
        if (as_of - filed_date).days > LOOKBACK_DAYS:
            continue
        picked += 1
        nodash = str(accession).replace("-", "")
        try:
            index = client.get_json(ARCHIVE_INDEX_URL.format(cik_int=cik_int, accession=nodash))
            items = ((index or {}).get("directory") or {}).get("item") or []

            def _is_exhibit99(name: str) -> bool:
                n = name.lower()
                return ("ex99" in n or "exhibit99" in n or "ex-99" in n) and n.endswith(
                    (".htm", ".html")
                )

            exhibit = next(
                (it["name"] for it in items if _is_exhibit99(str(it.get("name", "")))),
                None,
            )
            if not exhibit:
                # Some filers put the release text in the primary document
                # itself (e.g. Summit 8-Ks have no ex-99 exhibit).
                exhibit = str(primary or "") or None
            if not exhibit:
                continue
            text = client.get_text(
                ARCHIVE_FILE_URL.format(cik_int=cik_int, accession=nodash, name=exhibit)
            )
        except Exception:
            continue
        out.append((filed_date, strip_text(text)))
    return out


def refresh_overlay(
    conn,
    *,
    client: HttpClient | None = None,
    tickers: list[str] | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Collect evidence for promise-registered tickers; write overlay.

    Returns a summary dict. Per-ticker failures are recorded, never raised.
    """
    from . import db
    from .run import record_run

    as_of = as_of or date.today()
    client = client or HttpClient()
    raw_cfg = yaml.safe_load((get_settings().config_dir / "promise.yaml").read_text()) or {}
    companies = raw_cfg.get("companies") or {}
    wanted = [t.upper() for t in tickers] if tickers else sorted(companies)
    summary: dict[str, Any] = {"tickers": {}, "as_of": as_of.isoformat()}
    overlay_companies: dict[str, Any] = {}

    with record_run(
        conn, source="signals", dataset="overlay_refresh", params={"tickers": wanted}
    ) as handle:
        for ticker in wanted:
            entry_cfg = companies.get(ticker) or {}
            lead_cfg = entry_cfg.get("lead") or {}
            # signal_names: extra aliases for headline attribution when
            # press releases use the brand/generic name instead of the
            # pipeline code name (e.g. intismeran vs mRNA-4157).
            names = [str(x) for x in (lead_cfg.get("signal_names") or [])]
            names.append(str(lead_cfg.get("match") or ""))
            names += [str(f.get("match") or "") for f in (entry_cfg.get("followers") or [])]
            try:
                rows = [
                    dict(r)
                    for r in db.fetch_all(
                        conn,
                        """
                        select p.nct_id, p.intervention_name, p.other_names, p.phases,
                               p.overall_status, p.primary_completion_date
                          from pipeline_program p join company c using(company_id)
                         where c.ticker = %s
                        """,
                        (ticker,),
                    )
                ]
                matched = _matched_ct_rows(rows, names, lead_cfg.get("nct"))
                stage = (
                    max(
                        ((rnpv_mod.stage_of(r.get("phases") or []) or 0) for r in matched),
                        default=0,
                    )
                    or None
                )
                cik_row = db.fetch_one(conn, "select cik from company where ticker = %s", (ticker,))
                headlines = []
                if cik_row and cik_row.get("cik"):
                    for filed, text in _exhibit_texts(client, str(cik_row["cik"]), as_of):
                        # relevance gate: word-boundary drug mention
                        low = text.lower()
                        if any(re.search(rf"\b{re.escape(n.lower())}\b", low) for n in names if n):
                            headlines.append((filed, text, stage))
                derived = derive_entry(
                    ct_rows=matched,
                    label_hit=_label_hit(client, names[0]),
                    headlines=headlines,
                    as_of=as_of,
                    drug_names=names,
                )
                overlay_companies[ticker] = derived
                summary["tickers"][ticker] = {
                    "signal": derived["signal"],
                    "approved_us": derived["approved_us"],
                    "evidence": len(derived["evidence"]),
                }
            except Exception as exc:  # one ticker must not abort the refresh
                conn.rollback()
                summary["tickers"][ticker] = {"error": f"{type(exc).__name__}: {exc}"}
                log.warning("signal refresh failed for %s: %s", ticker, exc)
        header = (
            "# GENERATED by `ii signals refresh` (src/ii/signals.py) — DO NOT HAND-EDIT.\n"
            "# Manual wins via signal_override / approved_us in config/promise.yaml.\n"
            "# Evidence snippets are stored per ticker for audit.\n"
        )
        body = yaml.safe_dump(
            {"version": "1.0.0", "companies": overlay_companies},
            sort_keys=True,
            default_flow_style=False,
            width=120,
        )
        # Atomic replace: a crash mid-write must never leave a truncated
        # overlay that valuation would silently fall back from.
        _path = overlay_path()
        _tmp = _path.with_name(f".{_path.name}.tmp")
        _tmp.write_text(header + body)
        _tmp.replace(_path)
        handle.note(**{k: str(v) for k, v in summary["tickers"].items()})
    return summary


def overlay_checked_date() -> date | None:
    overlay = load_overlay() or {}
    dates = [
        str(e.get("checked_as_of"))[:10]
        for e in ((overlay.get("companies") or {}).values())
        if isinstance(e, dict) and e.get("checked_as_of")
    ]
    if not dates:
        return None
    try:
        return date.fromisoformat(max(dates))
    except ValueError:
        return None
