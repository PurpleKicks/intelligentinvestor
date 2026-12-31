"""Deterministic filing-text signals (D3/D4 builds, 2026-12-30).

Harvests economics that XBRL facts do not carry — order backlog dollars and
book-to-bill (industrials/telecom), allowed/authorized return on equity
(regulated utilities), the SEC standardized measure (PV-10 proxy, energy),
and total NOI where stated (REITs) — from the MD&A/notes text of the latest
10-K already indexed in the ``filing`` table. Extraction is regex-only
(deterministic; the healthcare pass tested and rejected unattended LLM
extraction), every value keeps its source sentence, and the output registry
(config/filing_signals.yaml) is dated so valuation can apply a staleness
guard: stale or absent entries keep the honest ``*_not_in_value`` flags.

Storage bound: one latest-10-K raw text per harvested ticker per harvest
run, content-hash deduped in the raw store (re-harvesting an unchanged
filing costs zero new bytes); growth is bounded by annual filing turnover
of the harvested watchlist.
"""

from __future__ import annotations

import contextlib
import logging
import re
import statistics
from datetime import date
from pathlib import Path
from typing import Any

from .. import db
from ..config import get_settings
from ..http import HttpClient

log = logging.getLogger(__name__)

REGISTRY_NAME = "filing_signals.yaml"

# Default harvest watchlist: backlog-driven industrials/telecom, regulated
# utilities, energy reserve filers, miners, REITs. Bounded growth: one
# latest-10-K raw text per ticker per run (content-deduped).
DEFAULT_WATCHLIST = [
    # industrials / backlog
    "CAT", "DE", "ETN", "ITW", "PH", "GEV", "BWXT", "RTX", "MMM", "TT", "JCI",
    "WM", "PWR", "UPS", "CSX", "UNP", "APH", "LRCX", "AMAT",
    # utilities (allowed ROE)
    "DUK", "SO", "AEP", "D", "ETR", "EXC", "ED", "WEC", "XEL", "PEG", "AEE",
    "SRE", "PCG", "NEE", "CEG", "VST", "ATO",
    # energy (PV-10)
    "XOM", "CVX", "COP", "MPC", "PSX", "VLO", "PBF", "APA", "DVN", "EOG",
    "FANG", "OXY", "EQT", "AR", "OVV", "PR", "RRC", "SM", "EXE", "DINO",
    "EPD", "WMB", "OKE", "TRGP", "CQP",
    # materials / telecom / REIT (NOI)
    "FCX", "NEM", "SCCO", "ALB", "APD", "LIN", "NUE", "STLD", "ATI", "MLM",
    "VMC", "T", "VZ", "TMUS", "CMCSA",
    "PLD", "EQIX", "AMT", "DLR", "SPG", "O", "PSA", "ESS",
    "UDR", "BXP", "DOC", "FRT", "HST", "KIM", "REG", "VTR", "WELL",
]

_AMOUNT_RE = re.compile(
    r"\$\s*([\d,]+(?:\.\d+)?)\s*(billion|million|trillion|B|M|MM)?\b", re.IGNORECASE
)
_SCALE = {"billion": 1e9, "b": 1e9, "million": 1e6, "m": 1e6, "mm": 1e6, "trillion": 1e12,
          "": 1.0}


def _sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text or "")
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", flat)
    return [p.strip() for p in parts if p.strip()]


def _amounts(sentence: str) -> list[float]:
    out: list[float] = []
    for num, scale in _AMOUNT_RE.findall(sentence):
        try:
            value = float(num.replace(",", "")) * _SCALE[(scale or "").lower()]
        except ValueError:
            continue
        if value >= 1_000_000:  # sub-million mentions are not signal dollars
            out.append(value)
    return out


def parse_backlog(text: str) -> dict[str, Any]:
    """Backlog dollars + book-to-bill from sentences that name backlog."""
    sentences = [s for s in _sentences(text) if "backlog" in s.lower()]
    best: tuple[float, str] | None = None
    # Prefer a sentence that states the (firm/total) backlog level; partial-fill
    # sentences ("$19.3B was not expected to be filled in 2026") are excluded.
    for sentence in sentences:
        amounts = _amounts(sentence)
        if not amounts:
            continue
        low = sentence.lower()
        if "not expected" in low or "expected to be filled" in low:
            continue
        stated = any(
            w in low
            for w in (
                "backlog was", "backlog totaled", "total backlog",
                "backlog of", "firm was", "amount of backlog",
            )
        )
        if stated:
            best = (max(amounts), sentence)
            break
        if best is None or max(amounts) > best[0]:
            best = (max(amounts), sentence)
    book_to_bill = None
    m = re.search(r"book[\s\-]*to[\s\-]*bill[^0-9]{0,20}(\d+(?:\.\d+)?)", text, re.I)
    if m:
        try:
            book_to_bill = float(m.group(1))
        except ValueError:
            book_to_bill = None
    return {
        "backlog_usd": best[0] if best else None,
        "backlog_evidence": best[1][:300] if best else None,
        "book_to_bill": book_to_bill,
    }


def parse_allowed_roe(text: str) -> dict[str, Any]:
    """Allowed/authorized ROE percentages (utilities rate cases in 10-K text)."""
    values: list[float] = []
    evidence: str | None = None
    for sentence in _sentences(text):
        low = sentence.lower()
        if "return on equity" not in low and "allowed roe" not in low:
            continue
        if not any(w in low for w in ("allowed", "authorized", "authorised", "approved")):
            continue
        for num in re.findall(r"(\d+(?:\.\d+)?)\s*%", sentence):
            try:
                v = float(num)
            except ValueError:
                continue
            if 3.0 <= v <= 20.0:
                values.append(v)
                evidence = evidence or sentence[:300]
    return {
        "allowed_roe_pct": round(statistics.median(values), 2) if values else None,
        "allowed_roe_values": sorted(set(values)),
        "allowed_roe_evidence": evidence,
    }


def parse_pv10_html(html: str) -> dict[str, Any]:
    """SEC standardized measure from the supplemental reserve table (HTML).

    Table VI rows label the total row "standardized measure of discounted
    future net cash flows..."; geographic columns precede the total column,
    so the last numeric cell in that row is the consolidated measure.
    Scale follows the supplemental heading ("in millions" in SEC practice).
    """
    candidates: list[tuple[int, float, str]] = []  # (caption year, total, label)
    for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", html or "", flags=re.I | re.S):
        row_html = m.group(1)
        cells = [
            re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, flags=re.I | re.S)
        ]
        if not cells or "standardized measure" not in cells[0].lower():
            continue
        if "change in" in cells[0].lower():  # changes-in-measure rows are not the level
            continue
        numbers: list[float] = []
        for cell in cells[1:]:
            cleaned = cell.replace("$", "").replace(",", "").replace("(", "-").replace(")", "")
            nm = re.search(r"-?\d+(?:\.\d+)?", cleaned)
            if nm:
                with contextlib.suppress(ValueError):
                    numbers.append(float(nm.group(0)))
        if len(numbers) < 2:
            continue
        # Caption year: nearest year-end mention before this row (supplemental
        # tables are presented per year-end; pick the latest year present).
        window = re.sub(r"<[^>]+>", " ", html[max(0, m.start() - 80000): m.start()])
        years = [
            int(y)
            for y in re.findall(r"(?:December 31|Year Ended December 31|At December 31)[^0-9]{0,12}(20\d\d)", window)
        ]
        if not years:
            years = [int(y) for y in re.findall(r"\b(20\d\d)\b", window[-15000:])]
        caption_year = years[-1] if years else 0
        candidates.append((caption_year, numbers[-1], cells[0]))
    if not candidates:
        return {"pv10_standardized_measure_usd": None, "pv10_evidence": None}
    # Prefer explicit "total ... standardized measure" rows; latest caption year.
    totals = [c for c in candidates if "total" in c[2].lower()]
    pool = totals or candidates
    year, total, label = max(pool, key=lambda c: c[0])
    scale = 1e6  # SEC supplemental oil & gas tables are presented in millions
    return {
        "pv10_standardized_measure_usd": total * scale,
        "pv10_evidence": f"Table row ({year or 'year n/a'}): {label[:140]} | total cell {total:,.0f} (x{scale:,.0f})",
    }


def parse_pv10(text: str) -> dict[str, Any]:
    """SEC standardized measure (PV-10 proxy) from proved-reserve disclosures.

    Filings present it in a table (often "in millions", sometimes without $);
    conservative rule: require a $ amount or an explicit millions/billions scale
    within the window after the phrase.
    """
    flat = re.sub(r"\s+", " ", text or "")
    evidence: str | None = None
    best: float | None = None
    for m in re.finditer(r"standardized measure", flat, re.I):
        window = flat[m.start(): m.start() + 900]
        amounts = _amounts(window[:600])
        if amounts:
            best = max(amounts)
            evidence = window[:300]
            break
        # Bare table number with a stated scale nearby ("in millions").
        scale_match = re.search(r"in millions", window[:300], re.I)
        num_match = re.search(r"(?<![\d.])(\d{4,}(?:\.\d+)?)(?![\d])", window)
        if scale_match and num_match:
            try:
                best = float(num_match.group(1).replace(",", "")) * 1e6
                evidence = window[:300]
                break
            except ValueError:
                continue
    return {"pv10_standardized_measure_usd": best, "pv10_evidence": evidence}


def parse_noi(text: str) -> dict[str, Any]:
    """Total net operating income where a sentence states the total (REITs).

    Only explicit-scale amounts ("$5.2 billion", "$780 million") are accepted:
    segment tables frequently present NOI in thousands, and a scale-blind
    parse is wrong by 1000x (PLD first harvest: $7.8M for a ~$7.8B figure).
    """
    for sentence in _sentences(text):
        low = sentence.lower()
        if "total" in low and "net operating income" in low:
            amounts = [
                float(num.replace(",", "")) * _SCALE[(scale or "").lower()]
                for num, scale in _AMOUNT_RE.findall(sentence)
                if (scale or "").lower() in ("billion", "million", "b", "m", "mm")
            ]
            amounts = [a for a in amounts if a >= 1_000_000]
            if amounts:
                return {"noi_usd": max(amounts), "noi_evidence": sentence[:300]}
    return {"noi_usd": None, "noi_evidence": None}


def parse_cover_shares(text: str) -> dict[str, Any]:
    """Shares outstanding stated on the filing cover (filers like Visa and
    Constellation Brands tag no share-count facts in companyfacts XBRL;
    the cover page states the count in words). Conservative patterns only."""
    flat = re.sub(r"\s+", " ", text or "")
    patterns = [
        r"([\d,]{7,})\s+shares of (?:[A-Za-z ]{0,30})?common stock outstanding",
        r"([\d,]{7,})\s+shares of (?:[A-Za-z ]{0,30})?common stock issued and outstanding",
        r"there were ([\d,]{7,})\s+shares[^.]{0,60}outstanding",
        # Table-format covers (Visa, Constellation): "Class A common stock 1,724,473,215"
        r"class a common stock(?:, par value \$?[\d.]+ per share)?[^0-9]{0,120}?([\d,]{7,})",
    ]
    for pat in patterns:
        for hit in re.findall(pat, flat, flags=re.I):
            try:
                value = float(hit.replace(",", ""))
            except ValueError:
                continue
            if value >= 10_000_000:
                return {
                    "cover_shares_outstanding": value,
                    "cover_shares_evidence": (
                        flat[max(0, flat.lower().find(hit.lower()) - 80):
                             flat.lower().find(hit.lower()) + 160].strip()[:300]
                    ),
                }
    return {"cover_shares_outstanding": None, "cover_shares_evidence": None}


def parse_filing_text(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    out.update(parse_backlog(text))
    out.update(parse_allowed_roe(text))
    out.update(parse_pv10(text))
    out.update(parse_noi(text))
    out.update(parse_cover_shares(text))
    return out


def registry_path() -> Path:
    return get_settings().config_dir / REGISTRY_NAME


def load_registry() -> dict[str, Any] | None:
    path = registry_path()
    if not path.exists():
        return None
    import yaml

    return yaml.safe_load(path.read_text()) or None


def entry_for_ticker(cfg: dict[str, Any] | None, ticker: str) -> dict[str, Any] | None:
    if not cfg:
        return None
    entry = ((cfg.get("companies") or {}).get(str(ticker).upper()) or None)
    return entry


def is_fresh(entry: dict[str, Any] | None, as_of: date | None, max_age_days: int = 540) -> bool:
    """Staleness guard (signal_stale pattern): dated entries decay."""
    if not entry or not as_of:
        return False
    raw = entry.get("as_of")
    if not raw:
        return False
    try:
        filed = date.fromisoformat(str(raw)[:10])
    except ValueError:
        return False
    return 0 <= (as_of - filed).days <= max_age_days


def harvest_tickers(
    conn, client: HttpClient, tickers: list[str]
) -> dict[str, Any]:
    """Harvest latest-10K signals for tickers; merge into the registry file."""
    from .sec_text import _load_filing

    existing = load_registry() or {"version": 1, "companies": {}}
    companies = dict(existing.get("companies") or {})
    results: dict[str, Any] = {}
    for ticker in tickers:
        ticker = ticker.upper()
        row = db.fetch_one(conn, "select cik from company where ticker = %s", (ticker,))
        if not row:
            results[ticker] = {"error": "unknown ticker"}
            continue
        cik = row["cik"]
        filing = db.fetch_one(
            conn,
            """
            select filing_id, form, primary_doc_url, filed_at from filing
             where cik = %s and form like '10-K%%' and primary_doc_url is not null
             order by filed_at desc limit 1
            """,
            (cik,),
        )
        if not filing:
            results[ticker] = {"error": "no 10-K in filing index"}
            continue
        try:
            doc = _load_filing(conn, cik, dict(filing), client=client)
            # Full text: backlog/PV-10 live outside MD&A sections.
            signals = parse_filing_text(doc["text"])
            # HTML table parse is authoritative for PV-10 (flattened-text
            # amounts near MD&A prose are spurious); text result is fallback.
            html = client.get(filing["primary_doc_url"]).content.decode(
                "utf-8", errors="ignore"
            )
            html_pv10 = parse_pv10_html(html)
            if html_pv10.get("pv10_standardized_measure_usd") is not None:
                signals.update(html_pv10)
            # PV-10 plausibility vs stored market cap: a standardized measure
            # outside 0.02x-3x market cap is a mis-parsed table cell (PR parsed
            # at $9.5T, RRC at $160M in the first harvest), so it is dropped
            # rather than stored -- honest None beats a confident wrong number.
            _pv = signals.get("pv10_standardized_measure_usd")
            if _pv:
                _mc = db.fetch_one(
                    conn,
                    "select market_cap from company_valuation where company_id = "
                    "(select company_id from company where ticker = %s)",
                    (ticker,),
                )
                _mcap = (
                    float(_mc["market_cap"])
                    if _mc and _mc.get("market_cap")
                    else None
                )
                if _mcap and not (0.02 * _mcap <= float(_pv) <= 3.0 * _mcap):
                    signals["pv10_evidence"] = (
                        (signals.get("pv10_evidence") or "")
                        + f" [rejected at harvest: {_pv:,.0f} outside 0.02-3x market cap {_mcap:,.0f}]"
                    )[:400]
                    signals["pv10_standardized_measure_usd"] = None
            # NOI plausibility: portfolio NOI yields run ~3-7% of market cap;
            # outside 0.5%-50% the sentence was a segment/single-asset figure.
            _noi = signals.get("noi_usd")
            if _noi:
                _mc2 = db.fetch_one(
                    conn,
                    "select market_cap from company_valuation where company_id = "
                    "(select company_id from company where ticker = %s)",
                    (ticker,),
                )
                _mcap2 = (
                    float(_mc2["market_cap"])
                    if _mc2 and _mc2.get("market_cap")
                    else None
                )
                if _mcap2 and not (0.005 * _mcap2 <= float(_noi) <= 0.5 * _mcap2):
                    signals["noi_evidence"] = (
                        (signals.get("noi_evidence") or "")
                        + f" [rejected at harvest: {_noi:,.0f} outside 0.5%-50% of market cap {_mcap2:,.0f}]"
                    )[:400]
                    signals["noi_usd"] = None
        except Exception as exc:  # network/parse failures stay honest skips
            conn.rollback()
            results[ticker] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
            continue
        entry = {
            "cik": cik,
            "as_of": str(filing["filed_at"])[:10],
            "source_form": filing["form"],
            "source_url": filing["primary_doc_url"],
            **signals,
        }
        companies[ticker] = entry
        results[ticker] = entry
        log.info("harvested %s: backlog=%s roe=%s pv10=%s noi=%s",
                 ticker, signals.get("backlog_usd"), signals.get("allowed_roe_pct"),
                 signals.get("pv10_standardized_measure_usd"), signals.get("noi_usd"))

    registry = {
        "version": 1,
        "as_of": date.today().isoformat(),
        "note": (
            "Deterministic regex harvest of latest 10-K text (D3/D4). Every value "
            "carries its source sentence; valuation applies a 540d staleness guard. "
            "Missing field = not stated/found in that filing, never estimated."
        ),
        "companies": companies,
    }
    import yaml

    registry_path().write_text(yaml.safe_dump(registry, sort_keys=True))
    return {"harvested": results, "companies_total": len(companies)}
