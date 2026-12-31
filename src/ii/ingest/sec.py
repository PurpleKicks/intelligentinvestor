from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from dataclasses import replace as _dc_replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from .. import db
from ..config import get_settings
from ..http import HttpClient, HttpError
from ..identifiers import cik10, company_id_for_cik, normalize_ticker
from ..rawstore import record_raw, write_raw
from ..run import RunHandle

log = logging.getLogger(__name__)

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession}/{document}"

SENTINEL_DATE = date(1, 1, 1)


class UnknownTicker(RuntimeError):
    pass


@dataclass(frozen=True)
class ParsedCompany:
    cik: str
    name: str
    tickers: list[str]
    exchanges: list[str | None]
    sic: str | None
    sic_description: str | None


@dataclass(frozen=True)
class ParsedFiling:
    filing_id: str
    cik: str
    form: str
    filed_at: date
    period_end: date | None
    primary_doc_url: str | None
    is_amendment: bool
    items: str | None


# ---------------------------------------------------------------- pure parsers


def parse_ticker_map(payload: Any) -> dict[str, dict[str, str]]:
    """SEC company_tickers.json -> {normalized ticker: {cik, name}}."""
    if not isinstance(payload, dict):
        raise ValueError("unexpected company_tickers payload")
    items = payload.values()
    mapping: dict[str, dict[str, str]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            ticker = normalize_ticker(item["ticker"])
            cik = cik10(item["cik_str"])
        except (KeyError, ValueError):
            continue
        mapping[ticker] = {"cik": cik, "name": str(item.get("title") or "").strip()}
    return mapping


def parse_submissions(payload: dict[str, Any]) -> tuple[ParsedCompany, list[ParsedFiling]]:
    raw_cik = str(payload.get("cik") or "")
    if not raw_cik:
        raise ValueError("submissions payload has no cik")
    cik = cik10(raw_cik)
    tickers = [normalize_ticker(t) for t in payload.get("tickers") or [] if t]
    exchanges = list(payload.get("exchanges") or [])
    company = ParsedCompany(
        cik=cik,
        name=str(payload.get("name") or "").strip(),
        tickers=tickers,
        exchanges=exchanges + [None] * (len(tickers) - len(exchanges)),
        sic=str(payload.get("sic") or "") or None,
        sic_description=str(payload.get("sicDescription") or "") or None,
    )

    recent = (payload.get("filings") or {}).get("recent") or {}
    accessions = recent.get("accessionNumber") or []
    filings: list[ParsedFiling] = []
    for index, accession in enumerate(accessions):
        filed = _array_get(recent, "filingDate", index)
        if not accession or not filed:
            continue
        form = _array_get(recent, "form", index) or ""
        document = _array_get(recent, "primaryDocument", index)
        period = _array_get(recent, "reportDate", index)
        items = _array_get(recent, "items", index)
        accession_plain = accession.replace("-", "")
        url = (
            ARCHIVE_URL.format(cik_int=int(cik), accession=accession_plain, document=document)
            if document
            else None
        )
        filings.append(
            ParsedFiling(
                filing_id=accession,
                cik=cik,
                form=form,
                filed_at=date.fromisoformat(filed),
                period_end=date.fromisoformat(period) if period else None,
                primary_doc_url=url,
                is_amendment=form.endswith("/A"),
                items=items or None,
            )
        )
    return company, filings


def _array_get(recent: dict[str, Any], key: str, index: int) -> str | None:
    values = recent.get(key)
    if not isinstance(values, list) or index >= len(values):
        return None
    value = values[index]
    return str(value) if value not in (None, "") else None


def iter_facts(payload: dict[str, Any], cik: str) -> Iterator[tuple[Any, ...]]:
    """Yield fact rows as tuples ready for the fact insert.

    A fact without a `filed` date cannot be placed in point-in-time history, so it is
    skipped rather than backfilled with the period end.
    """
    facts = payload.get("facts") or {}
    for taxonomy, tags in facts.items():
        if not isinstance(tags, dict):
            continue
        for tag, description in tags.items():
            if not isinstance(description, dict):
                continue
            units = description.get("units") or {}
            for unit, observations in units.items():
                for observation in observations or []:
                    filed = observation.get("filed")
                    if not filed:
                        continue
                    try:
                        value = Decimal(str(observation.get("val")))
                    except (InvalidOperation, TypeError):
                        continue
                    start = (
                        date.fromisoformat(observation["start"])
                        if observation.get("start")
                        else SENTINEL_DATE
                    )
                    end = (
                        date.fromisoformat(observation["end"])
                        if observation.get("end")
                        else SENTINEL_DATE
                    )
                    accession = str(observation.get("accn") or "")
                    fact_hash = hashlib.sha256(
                        json.dumps(observation, sort_keys=True, default=str).encode()
                    ).hexdigest()
                    filed_at = date.fromisoformat(filed)
                    yield (
                        cik,
                        taxonomy,
                        tag,
                        unit,
                        value,
                        start,
                        end,
                        filed_at,
                        observation.get("form"),
                        observation.get("fy"),
                        observation.get("fp"),
                        observation.get("frame"),
                        accession,
                        fact_hash,
                        end > filed_at,
                    )


# ---------------------------------------------------------------- network + persistence


def fetch_ticker_map(
    conn,
    client: HttpClient,
    *,
    handle: RunHandle | None = None,
    as_of: date | None = None,
) -> dict[str, dict[str, str]]:
    moment = as_of or date.today()
    try:
        response = client.get(TICKER_MAP_URL, accept="application/json")
        content = response.content
        payload = response.json()
        ref = write_raw(
            source="sec",
            dataset="ticker_map",
            as_of=moment,
            content=content,
            url=TICKER_MAP_URL,
            http_status=200,
        )
        record_raw(conn, ref, handle.run_id if handle else None)
        if handle:
            handle.add_bytes(ref.bytes)
        conn.commit()
        return parse_ticker_map(payload)
    except HttpError as exc:
        log.warning("SEC ticker map fetch failed (%s); trying last raw copy", exc)
        cached = _latest_raw(conn, "sec", "ticker_map")
        if cached is None:
            raise
        return parse_ticker_map(json.loads(cached.read_text()))


def _latest_raw(conn, source: str, dataset: str):
    try:
        row = db.fetch_one(
            conn,
            """
            select relative_path from raw_object
             where source = %s and dataset = %s
             order by retrieved_at desc limit 1
            """,
            (source, dataset),
        )
    except Exception:
        return None
    if not row:
        return None
    path = get_settings().data_dir / row["relative_path"]
    return path if path.exists() else None


def resolve_cik(identifier: str, ticker_map: dict[str, dict[str, str]]) -> str:
    text = str(identifier).strip()
    if text.isdigit():
        return cik10(text)
    match = ticker_map.get(normalize_ticker(text))
    if not match:
        raise UnknownTicker(f"ticker {identifier!r} is not in the SEC ticker map")
    return match["cik"]


def _predecessor_cik(cik: str) -> str | None:
    """Predecessor CIK for a successor filer (fundamentals.yaml
    `cik_predecessors`), when the ticker's legal CIK changed and the
    economic history lives under the old CIK (XOM 2026-12-30 case)."""
    try:
        import yaml as _yaml

        doc = _yaml.safe_load((get_settings().config_dir / "fundamentals.yaml").read_text())
    except Exception:
        return None
    return ((doc or {}).get("cik_predecessors") or {}).get(cik)


def facts_needed(stored_max: date | None, payload_max: date | None, *, force: bool = False) -> bool:
    """Fetch companyfacts only when submissions show a newer filing than
    the DB holds (or nothing is stored yet). Facts payloads are large;
    re-fetching them for unchanged filers on every refresh is the main
    raw-zone growth vector."""
    if force or stored_max is None or payload_max is None:
        return True
    return payload_max > stored_max


def ingest_company(
    conn,
    client: HttpClient,
    identifier: str,
    *,
    ticker_map: dict[str, dict[str, str]],
    handle: RunHandle | None = None,
    as_of: date | None = None,
    max_filings: int | None = None,
    force_facts: bool = False,
) -> dict[str, int | str]:
    moment = as_of or date.today()
    cik = resolve_cik(identifier, ticker_map)

    submissions_url = SUBMISSIONS_URL.format(cik=cik)
    facts_url = FACTS_URL.format(cik=cik)

    submissions_response = client.get(submissions_url, accept="application/json")
    submissions_payload = submissions_response.json()
    submissions_ref = write_raw(
        source="sec",
        dataset="submissions",
        as_of=moment,
        content=submissions_response.content,
        url=submissions_url,
        http_status=submissions_response.status_code,
        etag=submissions_response.headers.get("etag"),
    )
    record_raw(conn, submissions_ref, handle.run_id if handle else None)
    if handle:
        handle.add_bytes(submissions_ref.bytes)

    company, filings = parse_submissions(submissions_payload)
    # Decide facts fetch from submissions first (small payload): only
    # re-download the large companyfacts file when filings are newer
    # than what the DB already holds.
    # Gate on stored *facts* freshness, not filings: a filer whose facts
    # were never fetched (e.g. IFRS filers before facts gating existed)
    # must still pull companyfacts even though its filings are stored.
    stored_row = db.fetch_one(
        conn, "select max(filed_at) as m from fact where cik = %s", (cik,)
    )
    stored_max = stored_row["m"] if stored_row else None
    if isinstance(stored_max, str):
        stored_max = date.fromisoformat(stored_max[:10])
    payload_max = max((f.filed_at for f in filings), default=None)
    fetch_facts = facts_needed(stored_max, payload_max, force=force_facts)
    facts_payload = None
    if fetch_facts:
        facts_response = client.get(facts_url, accept="application/json")
        facts_payload = facts_response.json()
        facts_ref = write_raw(
            source="sec",
            dataset="companyfacts",
            as_of=moment,
            content=facts_response.content,
            url=facts_url,
            http_status=facts_response.status_code,
            etag=facts_response.headers.get("etag"),
        )
        record_raw(conn, facts_ref, handle.run_id if handle else None)
        if handle:
            handle.add_bytes(facts_ref.bytes)
    company_id = company_id_for_cik(cik)
    primary_ticker = company.tickers[0] if company.tickers else None
    primary_exchange = company.exchanges[0] if company.exchanges else None

    conn.execute(
        """
        insert into company
          (company_id, cik, name, ticker, exchange, sic, sic_description)
        values (%s, %s, %s, %s, %s, %s, %s)
        on conflict (cik) do update set
          name = excluded.name,
          ticker = coalesce(excluded.ticker, company.ticker),
          exchange = coalesce(excluded.exchange, company.exchange),
          sic = coalesce(excluded.sic, company.sic),
          sic_description = coalesce(excluded.sic_description, company.sic_description),
          last_seen = current_date,
          updated_at = now()
        """,
        (
            company_id,
            cik,
            company.name or cik,
            primary_ticker,
            primary_exchange,
            company.sic,
            company.sic_description,
        ),
    )

    for index, ticker in enumerate(company.tickers):
        exchange = company.exchanges[index] if index < len(company.exchanges) else None
        conn.execute(
            """
            insert into security (security_id, company_id, ticker, exchange)
            values (%s, %s, %s, %s)
            on conflict (ticker) do update set
              company_id = excluded.company_id,
              exchange = coalesce(excluded.exchange, security.exchange)
            """,
            (ticker, company_id, ticker, exchange),
        )

    if max_filings is not None:
        filings = filings[:max_filings]
    if filings:
        with conn.cursor() as cur:
            cur.executemany(
                """
                insert into filing
                  (filing_id, cik, form, filed_at, period_end, primary_doc_url,
                   is_amendment, items)
                values (%s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (filing_id) do nothing
                """,
                [
                    (
                        filing.filing_id,
                        filing.cik,
                        filing.form,
                        filing.filed_at,
                        filing.period_end,
                        filing.primary_doc_url,
                        filing.is_amendment,
                        filing.items,
                    )
                    for filing in filings
                ],
            )

    facts_written = 0
    batch: list[tuple[Any, ...]] = []
    insert_fact = """
        insert into fact
          (cik, taxonomy, tag, unit, value, period_start, period_end, filed_at,
           form, fiscal_year, fiscal_period, frame, accession_no, source_fact_hash,
           is_future_dated)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (cik, taxonomy, tag, unit, period_start, period_end, filed_at, accession_no)
        do nothing
    """
    with conn.cursor() as cur:
        for row in iter_facts(facts_payload or {}, cik):
            batch.append(row)
            if len(batch) >= 2000:
                cur.executemany(insert_fact, batch)
                facts_written += len(batch)
                batch.clear()
        if batch:
            cur.executemany(insert_fact, batch)
            facts_written += len(batch)

    # Predecessor inheritance: when this CIK is the successor in
    # fundamentals.yaml `cik_predecessors`, also pull the predecessor's
    # facts + filings under THIS cik (same conflict keys dedupe overlaps).
    # Bounded by the predecessor payload fetched in this run; raw copies are
    # stored content-deduped like every other SEC payload.
    predecessor_facts = 0
    pred_cik = _predecessor_cik(cik)
    if pred_cik and fetch_facts:
        pred_facts_url = FACTS_URL.format(cik=pred_cik)
        pred_resp = client.get(pred_facts_url, accept="application/json")
        pred_ref = write_raw(
            source="sec", dataset="companyfacts", as_of=moment,
            content=pred_resp.content, url=pred_facts_url,
            http_status=pred_resp.status_code,
            etag=pred_resp.headers.get("etag"),
        )
        record_raw(conn, pred_ref, handle.run_id if handle else None)
        if handle:
            handle.add_bytes(pred_ref.bytes)
        pred_batch: list[tuple[Any, ...]] = []
        with conn.cursor() as cur:
            for row in iter_facts(pred_resp.json(), cik):
                pred_batch.append(row)
                if len(pred_batch) >= 2000:
                    cur.executemany(insert_fact, pred_batch)
                    predecessor_facts += len(pred_batch)
                    pred_batch.clear()
            if pred_batch:
                cur.executemany(insert_fact, pred_batch)
                predecessor_facts += len(pred_batch)
        pred_sub_url = SUBMISSIONS_URL.format(cik=pred_cik)
        pred_sub_resp = client.get(pred_sub_url, accept="application/json")
        _pred_company, pred_filings = parse_submissions(pred_sub_resp.json())
        if pred_filings:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    insert into filing
                      (filing_id, cik, form, filed_at, period_end, primary_doc_url,
                       is_amendment, items)
                    values (%s, %s, %s, %s, %s, %s, %s, %s)
                    on conflict (filing_id) do nothing
                    """,
                    [
                        (
                            _dc_replace(f, cik=cik).filing_id, cik, f.form, f.filed_at,
                            f.period_end, f.primary_doc_url, f.is_amendment, f.items,
                        )
                        for f in pred_filings
                    ],
                )

    conn.commit()
    if handle:
        handle.add_rows(facts_written)

    summary: dict[str, int | str] = {
        "cik": cik,
        "ticker": primary_ticker or "",
        "name": company.name,
        "securities": len(company.tickers),
        "filings": len(filings),
        "facts": facts_written,
        "predecessor_facts": predecessor_facts,
        "facts_skipped": not fetch_facts,
    }
    log.info(
        "sec %s: %d filings, %d facts, %d securities",
        cik,
        summary["filings"],
        summary["facts"],
        summary["securities"],
    )
    return summary
