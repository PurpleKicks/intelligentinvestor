"""SEC 10-K text extractor (deterministic signals only).

Fetches the latest 10-K, isolates Item 1 (Business) and Item 1A (Risk Factors),
and finds sentences that describe required inputs, sole sources and supplier
dependence. Candidate input nodes and ``depends_on`` edges are written as
``hypothesis`` so they never move a chokepoint score until reviewed.

This deliberately does not invent inputs: every candidate keeps the verbatim
sentence and locator, and ambiguous prose is left for the LLM extractor.
"""

from __future__ import annotations

import logging
import re
from html.parser import HTMLParser
from typing import Any

from .. import db
from ..http import HttpClient
from ..rawstore import record_raw, write_raw
from .models import ExtractedEdge, ExtractedNode, ExtractionResult
from .util import clean_phrase, split_list
from .util import node_id as make_node_id

log = logging.getLogger(__name__)

_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_ITEM1 = re.compile(r"item\s+1\.?\s*business", re.I)
_ITEM1A = re.compile(r"item\s+1a\.?\s*risk\s+factors", re.I)
_ITEM2 = re.compile(r"item\s+2\.?\s*properties", re.I)
# Foreign private issuers (20-F) use a different annual-report structure.
_ITEM3D = re.compile(r"item\s+3\.?\s*d\.?\s*risk\s+factors", re.I)
_ITEM3D_HEADING = re.compile(r"item\s+3\.?\s*d\b", re.I)
_ITEM4 = re.compile(r"item\s+4\.?\s*(?:information\s+on\s+the\s+company|business)", re.I)
_ITEM5 = re.compile(r"item\s+5\.?\s*operating\s+and\s+financial\s+review", re.I)

ANNUAL_FORMS = ("10-K", "20-F", "40-F")
QUARTERLY_FORMS = ("10-Q",)
PERIODIC_FORMS = ANNUAL_FORMS + QUARTERLY_FORMS
_Q_MDA = re.compile(r"item\s+2\.?\s*management['\u2019]?s\s+discussion", re.I)
_Q_ITEM6 = re.compile(r"item\s+6\.?\s*exhibits", re.I)
_Q_SIGNATURES = re.compile(r"\bsignatures?\b", re.I)
_Q_PART_III = re.compile(r"part\s+iii", re.I)

_DEPENDENCY = re.compile(
    r"(sole source|single source|only supplier|only source|raw materials?"
    r"|suppliers?|supply of|depend(?:s|ing)? on|rely(?:ies|ing)? on|obtain(?:ed)? from"
    r"|shortage)",
    re.I,
)

_INPUT_PATTERNS = [
    re.compile(
        r"(?:raw materials?|components?|supplies|inputs?)\s*,?\s*"
        r"(?:include|includes|including|consist(?:s)? of|such as|comprise(?:s)?|"
        r"primarily include|are)\s*:?\s*([^.;]+)",
        re.I,
    ),
    re.compile(r"(?:depend|rely)(?:s|ing|ies)?\s+(?:on|upon)\s+([^.;]+)", re.I),
    re.compile(r"(?:sole|single|only)\s+(?:source|supplier)\s+(?:for|of)\s+([^.;]+)", re.I),
]

_STOP_PHRASES = (
    "we ",
    "our ",
    "the company",
    "third part",
    "certain ",
    "key ",
    "various ",
    "other ",
    "such ",
    "these ",
    "those ",
    "its ",
    "their ",
)

_GENERIC_INPUTS = {
    "market",
    "markets",
    "goods",
    "waste",
    "energy",
    "cost",
    "costs",
    "profitability",
    "revenue",
    "revenues",
    "sales",
    "products",
    "product",
    "services",
    "service",
    "business",
    "operations",
    "customers",
    "suppliers",
    "materials",
    "supplies",
    "components",
    "inputs",
    "raw materials",
    "chemicals",
}

_VERB_LIKE = re.compile(
    r"\b(?:is|are|was|were|be|been|being|has|have|had|could|may|might|will|would|"
    r"should|can|result(?:s|ed)?|lead(?:s|ing)?|increase(?:s|d)?|decrease(?:s|d)?|"
    r"purchas(?:e|es|ed|ing)|source(?:s|d)?|obtain(?:s|ed|ing)?|sell(?:s|ing)?|"
    r"operat(?:e|es|ed|ing)|manufactur(?:e|es|ed|ing)|distribut(?:e|es|ed|ing)|"
    r"disrupt(?:s|ed|ion)?)\b",
    re.I,
)

# Business capabilities, risks and verbs are not physical inputs, even when they
# follow "depend on". Keeping them out of the candidate list avoids polluting the
# review queue with fragments like "acquire" or "applicable regulations".
_NON_INPUT = re.compile(
    r"\b(?:abil(?:e|ity)|acquire|acquiring|administration|alliances?|anyone|"
    r"applicable|biotechnology companies|cash flows?|clinical development|"
    r"collaborations?|commercializ\w*|compliance|cost[- ]effective|"
    r"develop(?:s|ed|ing)?|discover(?:s|ed|ing)?|disease|distribut\w*|"
    r"earnings|employees?|fda|financial|further|health|highly qualified|"
    r"intellectual property|local laws|management|marketing|personnel|public|"
    r"regulations?|regulatory|safety|scope|service providers?|skilled|"
    r"strength|synthesis|technical|third[- ]part(?:y|ies)|timing|ultimate|"
    r"forward[- ]looking|trade secrets?|injunction|defendants?|plaintiffs?|"
    r"litigation|vesting|market criteria|performance criteria|projections?|"
    r"statements?|differ materially|court|proceeding)\b",
    re.I,
)


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1
        elif tag in {"p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextParser()
    parser.feed(html)
    text = "".join(parser.parts)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text


def _longest_block(text: str, starts: list, ends: tuple) -> str | None:
    """Pick the longest candidate block.

    Filings repeat headings in the table of contents, in cross-references and in
    the body. The body block is reliably the longest, so scoring candidates by
    length skips the TOC without a brittle "second occurrence" rule.
    """
    best: tuple[int, int, int] | None = None
    for start_match in starts:
        start = start_match.start()
        end = len(text)
        for pattern in ends:
            match = pattern.search(text, start + 1)
            if match:
                end = min(end, match.start())
        length = end - start
        if best is None or length > best[0]:
            best = (length, start, end)
    if best is None:
        return None
    return text[best[1] : best[2]]


def _foreign_sections(text: str) -> str | None:
    """Return the 20-F business/risk block, or None when its headings are absent."""
    starts = [match for pattern in (_ITEM3D, _ITEM4) for match in pattern.finditer(text)]
    if not starts:
        return None
    return _longest_block(text, starts, (_ITEM5,))


def _quarterly_sections(text: str) -> str | None:
    """Return 10-Q MD&A and Part II risk factors, stopping before the exhibits."""
    starts = list(_Q_MDA.finditer(text))
    if not starts:
        starts = list(_ITEM1A.finditer(text))
    if not starts:
        return None
    # Keep MD&A through the Part II risk factors, then stop at the exhibits or
    # signatures. Item 3/4 stay inside the section because Part II follows them.
    return _longest_block(text, starts, (_Q_ITEM6, _Q_SIGNATURES, _Q_PART_III))


def select_sections(text: str, form: str = "10-K") -> str:
    """Return the business/risk (10-K, 20-F, 40-F) or MD&A/risk (10-Q) sections."""
    upper = form.upper()
    if upper.startswith("10-Q"):
        quarterly = _quarterly_sections(text)
        return quarterly if quarterly is not None else text

    is_foreign = upper.startswith(("20-F", "40-F"))
    if is_foreign:
        foreign = _foreign_sections(text)
        if foreign is not None:
            return foreign

    starts = [match for pattern in (_ITEM1, _ITEM1A) for match in pattern.finditer(text)]
    if not starts:
        # 40-F issuers sometimes file a 20-F-shaped report; try its headings too.
        foreign = _foreign_sections(text)
        return foreign if foreign is not None else text
    annual = _longest_block(text, starts, (_ITEM2,))
    return annual if annual is not None else text


def extract_input_phrases(sentence: str) -> list[tuple[str, bool]]:
    """Return (phrase, sole_source) pairs found in one dependency sentence."""
    sole = bool(re.search(r"sole source|single source|only supplier|only source", sentence, re.I))
    found: list[tuple[str, bool]] = []
    for pattern in _INPUT_PATTERNS:
        for match in pattern.finditer(sentence):
            # A comma clause after the list ("..., at prices ...", "..., as byproducts ...")
            # is commentary, not another input.
            raw = re.split(r"\s+(?:at|as|which|that|when|where)\s+", match.group(1), maxsplit=1)[0]
            for phrase in split_list(raw):
                candidate = _clean_candidate(phrase)
                if candidate:
                    found.append((candidate, sole))
    return list(dict.fromkeys(found))


def _clean_candidate(phrase: str) -> str | None:
    text = clean_phrase(phrase)
    text = re.sub(r"\([^)]*\)", "", text)
    # "a sole source supplier for cobalt" -> "cobalt"
    nested = re.search(
        r"\b(?:suppliers?|sources?|vendors?|providers?)\s+(?:for|of)\s+(.+)$", text, re.I
    )
    if nested:
        text = nested.group(1)
    # Drop articles, possessives and supplier qualifiers that precede the input name.
    text = re.sub(
        r"^(?:(?:a|an|the|our|its|their|such|certain|key|various|sole|single|only|"
        r"one|third[- ]party)\s+)+",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(r"^(?:suppliers?|sources?|vendors?|providers?)\s+(?:for|of)\s+", "", text, flags=re.I)
    text = re.sub(r"^(?:the|our|its|their|such|certain|key|various)\s+", "", text, flags=re.I)
    text = re.sub(r"^(?:including|such as|e\.g\.|i\.e\.|namely)\s+", "", text, flags=re.I)
    text = re.sub(r"^(?:and|or)\s+", "", text, flags=re.I)
    if len(text) < 3 or len(text.split()) > 6:
        return None
    if text.lower().startswith(_STOP_PHRASES):
        return None
    if text.lower() in _GENERIC_INPUTS:
        return None
    if _NON_INPUT.search(text):
        return None
    if _VERB_LIKE.search(text):
        return None
    # "distribution of industrial gases" describes a process, not an input.
    if re.search(r"\b(?:of|for|to|with|by)\b", text, re.I):
        return None
    if re.search(r"\b(?:we|our|us|company|business|supplier|vendor|provider)\b", text, re.I):
        return None
    return text


def _foreign_locator(prefix: str, form: str) -> str:
    risk = [match.start() for match in _ITEM3D_HEADING.finditer(prefix)]
    business = [match.start() for match in _ITEM4.finditer(prefix)]
    last_risk = max(risk, default=-1)
    last_business = max(business, default=-1)
    if last_business > last_risk:
        return f"{form} Item 4"
    return f"{form} Item 3.D"


def _quarterly_locator(context: str) -> str:
    risk = [match.start() for match in _ITEM1A.finditer(context)]
    mda = [match.start() for match in _Q_MDA.finditer(context)]
    part_two = [match.start() for match in re.finditer(r"part\s+ii", context, re.I)]
    last_risk = max(risk, default=-1)
    last_mda = max(mda, default=-1)
    last_part_two = max(part_two, default=-1)
    if last_risk > last_mda and last_risk > last_part_two:
        return "10-Q Part II Item 1A"
    if last_mda >= 0:
        return "10-Q Item 2"
    return "10-Q"


def dependency_sentences(text: str, form: str = "10-K") -> list[tuple[str, str]]:
    """Return (locator, sentence) for sentences that describe input dependence."""
    out: list[tuple[str, str]] = []
    upper = form.upper()
    foreign = upper.startswith(("20-F", "40-F"))
    quarterly = upper.startswith("10-Q")
    for sentence in _SENTENCE.split(text):
        sentence = clean_phrase(sentence)
        if len(sentence) < 40 or len(sentence) > 600:
            continue
        if _DEPENDENCY.search(sentence):
            position = text.find(sentence)
            prefix = text[: position if position >= 0 else 0]
            # The sentence itself may begin with the section heading after a split.
            heading_context = f"{prefix} {sentence}"
            if quarterly:
                locator = _quarterly_locator(heading_context)
            elif foreign:
                locator = _foreign_locator(heading_context, form)
            else:
                locator = (
                    "10-K Item 1A" if _ITEM1A.search(heading_context) else "10-K Item 1"
                )
            out.append((locator, sentence))
    return out


def _cik_for(conn, node: dict[str, Any]) -> str | None:
    props = dict(node["properties"])
    if props.get("cik"):
        return str(props["cik"]).zfill(10)
    ticker = props.get("ticker") or node["node_id"].split(":", 1)[-1].upper()
    row = db.fetch_one(conn, "select cik from company where ticker = %s limit 1", (ticker,))
    if row:
        return row["cik"]
    row = db.fetch_one(
        conn,
        """
        select c.cik from security s join company c on c.company_id = s.company_id
         where s.ticker = %s limit 1
        """,
        (ticker,),
    )
    return row["cik"] if row else None


def _load_filing(conn, cik: str, filing: dict[str, Any], *, client: HttpClient) -> dict[str, Any]:
    url = filing["primary_doc_url"]
    response = client.get(url)
    form = str(filing["form"] or "10-K")
    dataset = "10q_text" if form.upper().startswith("10-Q") else "10k_text"
    ref = write_raw(
        source="sec",
        dataset=dataset,
        as_of=filing["filed_at"],
        content=response.content,
        url=url,
        http_status=response.status_code,
        etag=response.headers.get("ETag"),
        ext="html",
    )
    record_raw(conn, ref, None)

    text = html_to_text(response.content.decode("utf-8", errors="ignore"))
    section = select_sections(text, form)
    sentences = dependency_sentences(section, form)

    prefix = "sec10q" if form.upper().startswith("10-Q") else "sec10k"
    doc_id = f"{prefix}:{filing['filing_id']}"
    from ..graph import store as graph_store

    graph_store.record_source_document(
        conn,
        doc_id=doc_id,
        source_type="sec_filing",
        url=url,
        title=f"{form} {filing['filed_at']} ({cik})",
        sha256=ref.sha256,
        relative_path=ref.relative_path,
        metadata={"cik": cik, "filing_id": filing["filing_id"], "form": form},
    )
    return {
        "filing": filing,
        "cik": cik,
        "form": form,
        "url": url,
        "text": text,
        "section": section,
        "sentences": sentences,
        "doc_id": doc_id,
    }


def load_periodic_filings(
    conn,
    node: dict[str, Any],
    *,
    client: HttpClient,
) -> list[dict[str, Any]]:
    """Load the latest annual report and the latest 10-Q.

    Quarterly risk factors and MD&A often describe a new supplier or shortage
    before the next 10-K. Both documents are parsed with the same citation rules;
    the 10-Q is returned first so its fresher claim wins when an input repeats.
    """
    cik = _cik_for(conn, node)
    if not cik:
        return []

    rows = db.fetch_all(
        conn,
        """
        select filing_id, form, primary_doc_url, filed_at from filing
         where cik = %s
           and (form like '10-K%%' or form like '20-F%%' or form like '40-F%%'
                or form like '10-Q%%')
           and primary_doc_url is not null
         order by filed_at desc
        """,
        (cik,),
    )
    annual = next(
        (row for row in rows if str(row["form"] or "").upper().startswith(ANNUAL_FORMS)),
        None,
    )
    quarter = next(
        (row for row in rows if str(row["form"] or "").upper().startswith(QUARTERLY_FORMS)),
        None,
    )
    selected = [row for row in (quarter, annual) if row and row["primary_doc_url"]]
    return [_load_filing(conn, cik, filing, client=client) for filing in selected]


def load_annual_filing(
    conn,
    node: dict[str, Any],
    *,
    client: HttpClient,
) -> dict[str, Any] | None:
    """Load only the latest annual report (used by the optional LLM extractor)."""
    documents = load_periodic_filings(conn, node, client=client)
    for document in documents:
        if str(document["form"]).upper().startswith(ANNUAL_FORMS):
            return document
    return documents[0] if documents else None


def extract(
    conn,
    node: dict[str, Any],
    *,
    client: HttpClient,
    year: int = 0,
) -> ExtractionResult:
    del year
    node_id = node["node_id"]
    if node["node_type"] != "company":
        return ExtractionResult("sec", node_id, skipped="not a company node")

    documents = load_periodic_filings(conn, node, client=client)
    if not documents:
        return ExtractionResult("sec", node_id, skipped="no 10-K/10-Q/20-F/40-F primary document")

    result = ExtractionResult(
        "sec",
        node_id,
        document={
            "doc_id": documents[0]["doc_id"],
            "url": documents[0]["url"],
            "docs": [{"doc_id": doc["doc_id"], "form": doc["form"]} for doc in documents],
        },
    )
    seen: set[str] = set()
    sentence_count = 0
    for document in documents:
        url = document["url"]
        form = document["form"]
        sentences = document["sentences"]
        sentence_count += len(sentences)
        for locator, sentence in sentences:
            for phrase, sole in extract_input_phrases(sentence):
                component_id = make_node_id("component", phrase)
                if component_id in seen:
                    continue
                seen.add(component_id)
                result.nodes.append(
                    ExtractedNode(
                        node_id=component_id,
                        node_type="component",
                        label=phrase.title(),
                        properties={"source_phrase": phrase, "extraction": f"sec_{form}"},
                    )
                )
                result.edges.append(
                    ExtractedEdge(
                        src=node_id,
                        dst=component_id,
                        relation="depends_on",
                        criticality=0.9 if sole else 0.5,
                        confidence=0.4,
                        source_type="sec_filing",
                        source_url=url,
                        quote=sentence,
                        locator=locator,
                        status="hypothesis",
                        properties={"sole_source_language": sole, "form": form},
                    )
                )

    result.notes.append(
        f"{len(documents)} filings, {sentence_count} dependency sentences, "
        f"{len(seen)} candidate inputs"
    )
    return result
