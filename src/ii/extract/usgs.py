"""USGS Mineral Commodity Summaries extractor.

Given a material node, this fetches the matching USGS commodity PDF and parses:

* world mine production and reserves by country,
* producing-country shares (geographic concentration),
* the "Substitutes" paragraph, which discovers *alternative* materials by name.

It does not decide which minerals exist: commodities are resolved against the USGS
index page for the year, and substitutes are lifted verbatim from the document.
"""

from __future__ import annotations

import io
import logging
import re
from typing import Any

from ..http import HttpClient
from ..rawstore import record_raw, write_raw
from .models import ExtractedEdge, ExtractedNode, ExtractionResult
from .util import clean_phrase, slugify
from .util import node_id as make_node_id

log = logging.getLogger(__name__)

INDEX_URL = "https://pubs.usgs.gov/periodicals/mcs{year}/"
PDF_URL = "https://pubs.usgs.gov/periodicals/mcs{year}/mcs{year}-{commodity}.pdf"
DEFAULT_YEAR = 2026
_INDEX_CACHE: dict[int, dict[str, str]] = {}

_VALUE = r"(?:[eErRpP]?[\d,]+|W|NA|\u2014|\u2013|\u2212|-|>[\d,]+)"
_ROW_RE = re.compile(
    rf"^(?P<country>[A-Za-z][A-Za-z .(),'\-]*?)\s+(?P<values>{_VALUE}(?:\s+{_VALUE})*)\s*$"
)
_AGGREGATES = ("world total", "other countries", "total")
_GENERIC_HEADER = re.compile(
    r"\b(?:production|reserves?|capacity|mine|metal|sponge|pigment|imports?|"
    r"exports?|consumption|prices?|stocks?|trade|world|total)\b",
    re.I,
)


# ---------------------------------------------------------------- pure parsers


def parse_commodity_index(html: str, year: int) -> dict[str, str]:
    """Map commodity slug -> PDF URL from the MCS index page."""
    pattern = re.compile(rf"mcs{year}-([a-z0-9-]+)\.pdf")
    found = sorted(set(pattern.findall(html)))
    base = f"https://pubs.usgs.gov/periodicals/mcs{year}/"
    return {slug: f"{base}mcs{year}-{slug}.pdf" for slug in found}


def resolve_commodity(node_id: str, properties: dict[str, Any], available: dict[str, str]) -> str | None:
    """Resolve a node to a USGS commodity slug without a hand-maintained list."""
    explicit = properties.get("usgs_commodity")
    if explicit:
        return slugify(str(explicit)).replace("_", "-")
    suffix = node_id.split(":", 1)[-1].replace("_", "-")
    if suffix in available:
        return suffix
    matches = [slug for slug in available if slug.startswith(suffix) or suffix.startswith(slug)]
    return matches[0] if len(matches) == 1 else None


def commodity_index(client: HttpClient, year: int) -> dict[str, str]:
    """Fetch and cache the USGS commodity index for one run."""
    if year not in _INDEX_CACHE:
        html = client.get_text(INDEX_URL.format(year=year))
        _INDEX_CACHE[year] = parse_commodity_index(html, year)
    return _INDEX_CACHE[year]


def match_component(node: dict[str, Any], available: dict[str, str]) -> str | None:
    """Return the USGS commodity for a component node, if one exists.

    SEC text frequently discovers a raw material as a generic ``component:``.
    Promotion is evidence-driven: it happens only when USGS publishes a commodity
    page for that exact name. No hand-maintained allowlist is used.
    """
    if node.get("node_type") != "component":
        return None
    return resolve_commodity(
        node["node_id"], dict(node.get("properties") or {}), available
    )


_YEAR_LINE = re.compile(r"^(?P<years>(?:20\d{2}e?\s*)+)(?P<rest>.*)$")
_YEAR = re.compile(r"20\d{2}")


def _column_layout(block: str) -> tuple[list[int], list[str], bool]:
    """Return (production years, commodity group names, has capacity columns).

    USGS tables are not uniform. Most have production years followed by reserves;
    a few print several commodities side by side, and some append capacity columns
    that must not be read as production (e.g. titanium sponge/pigment capacity).
    The year line is the anchor: years first, optional group labels after.
    """
    lines = [line.strip() for line in block.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        match = _YEAR_LINE.match(line)
        if not match:
            continue
        years = [int(year) for year in _YEAR.findall(match.group("years"))]
        trailing = match.group("rest").strip()
        header = lines[i - 1] if i > 0 else ""
        if "capacity" in header.lower() or "capacity" in trailing.lower():
            # Production is the leading year group; capacity/reserves come after it.
            return years, [], True
        names = [
            item.group(0).lower()
            for item in re.finditer(r"\b[A-Z][a-z][A-Za-z\-]*\b", trailing)
        ]
        if not names and header and not _GENERIC_HEADER.search(header):
            names = [
                item.group(0).lower()
                for item in re.finditer(r"\b[A-Z][a-z][A-Za-z\-]*\b", header)
            ]
        return years, (names if len(names) >= 2 else []), False
    fallback = [int(year) for year in _YEAR.findall(block[:200])]
    return fallback, [], False


def parse_world_production(text: str, material: str | None = None) -> dict[str, Any]:
    """Parse the 'World production and reserves' block.

    Returns {"years": [...], "rows": [{country, production, reserves, share}]}.
    Countries with no reported production are kept with production None.

    USGS tables vary: most have two production years plus reserves, while a few
    publish several commodities side by side (e.g. palladium and platinum). The
    layout is read from the header and year line so a multi-column table selects
    the column group for ``material`` instead of blending the commodities.
    """
    match = re.search(
        r"World[^\n:]*Production[^\n:]*:\s*(.*?)(?=World Resources:|Substitutes:|$)",
        text,
        re.S,
    )
    if not match:
        return {"years": [], "rows": [], "world_production": 0.0}
    block = match.group(1)
    years, groups, has_capacity = _column_layout(block)
    n_years = len(years)
    rows: list[dict[str, Any]] = []
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith(_AGGREGATES):
            continue
        row = _ROW_RE.match(line)
        if not row:
            continue
        country = clean_phrase(row.group("country"))
        # pypdf sometimes glues the estimate marker to the country ("Russiae").
        if country.endswith("ae"):
            country = country[:-1]
        values = row.group("values").split()
        if len(values) < n_years:
            continue
        if groups and n_years % len(groups) == 0:
            per_group = n_years // len(groups)
            key = (material or "").lower()
            index = next(
                (i for i, name in enumerate(groups) if key and (name in key or key in name)),
                len(groups) - 1,
            )
            production = _number(values[index * per_group + per_group - 1])
        else:
            production = _number(values[n_years - 1])
        # A reserves column exists only when the row has exactly one extra value.
        # Capacity tables carry extra columns but no reserves.
        if has_capacity:
            reserves = None
        else:
            reserves = _number(values[n_years]) if len(values) == n_years + 1 else None
        rows.append(
            {
                "country": country,
                "production": production,
                "reserves": reserves,
                "row": line,
            }
        )

    producing = [r for r in rows if r["production"] is not None and r["production"] > 0]
    world = sum(r["production"] for r in producing)
    for row in rows:
        value = row["production"]
        row["share"] = (value / world) if value is not None and world else 0.0
    return {"years": years, "rows": rows, "world_production": world}


def parse_substitutes(text: str, material: str | None = None) -> list[str]:
    """Extract named substitute materials from the 'Substitutes' paragraph.

    USGS uses several sentence shapes. Some pages give an explicit colon list
    ("materials can be substituted for niobium: ..."); others write prose
    ("titanium competes with aluminum ...", "aluminum ... may be substituted for
    titanium"). Both are handled, and the incumbent material is filtered out so a
    substitute list never contains the node itself.
    """
    match = re.search(r"Substitutes:\s*(.+?)(?=\neEstimated|\nWorld Resources:|\Z)", text, re.S)
    if not match:
        return []
    paragraph = clean_phrase(match.group(1))
    if re.search(r"nothing substitutes|no known substitute|no substitute", paragraph, re.I):
        return []

    candidates: list[str] = []
    incumbent = _incumbent_terms(material)
    if ":" in paragraph and re.search(r"substitut|alternativ", paragraph, re.I):
        candidates.extend(_list_phrases(paragraph.split(":", 1)[1]))
    sentences = re.split(r"(?<=[.!?;])\s+", paragraph)
    for sentence in sentences:
        for pattern in (
            r"(.+?)\s+(?:may|can|could)\s+be\s+(?:substituted|replaced)\s+(?:for|by)\b",
            r"\bsubstitutes?[^.]*?\binclude\s+(.+?)(?:\.|$)",
            r"\bexamples?\s+(?:are|include)\s+(.+?)(?:\.|$)",
            r"(.+?)\s+as\s+substitutes?\s+for\b",
            r"\bsubstitutes?\s+that\s+use\s+(.+?)(?:\.|$)",
        ):
            for match in re.finditer(pattern, sentence, re.I):
                candidates.extend(_list_phrases(match.group(1)))
        for match in re.finditer(
            r"(.+?)\s+(?:compete|competes|competing)\s+with\s+(.+?)(?:\.|$)", sentence, re.I
        ):
            subject, obj = match.group(1), match.group(2)
            if any(term and term in obj.lower() for term in incumbent):
                candidates.extend(_list_phrases(subject))
            else:
                candidates.extend(_list_phrases(obj))

    incumbent = _incumbent_terms(material)
    seen: set[str] = set()
    out: list[str] = []
    for phrase in candidates:
        cleaned = _clean_substitute(phrase, incumbent)
        if not cleaned or cleaned.lower() in seen:
            continue
        seen.add(cleaned.lower())
        out.append(cleaned)
    return out


def _incumbent_terms(material: str | None) -> set[str]:
    terms = {"titanium", "tio2"} if (material or "").lower().startswith("titanium") else set()
    if material:
        terms.add(material.lower().split("-")[0])
    return terms


def _list_phrases(value: str) -> list[str]:
    """Split a comma/semicolon list into cleaned short phrases."""
    out: list[str] = []
    for part in re.split(r"\s*(?:;|,|\band\b)\s*", value):
        phrase = re.sub(r"\([^)]*\)", "", part)
        # Drop explanatory tails: "tungsten in high-temperature applications".
        phrase = re.split(r"\s+(?:in|as|for|when|with|because|that|which)\s+", phrase, maxsplit=1)[0]
        phrase = clean_phrase(phrase)
        phrase = re.sub(r"^(?:the|these|such|and|or|but)\s+", "", phrase, flags=re.I)
        if phrase:
            out.append(phrase)
    return out


def _clean_substitute(phrase: str, incumbent: set[str]) -> str | None:
    if len(phrase) < 3 or len(phrase.split()) > 4:
        return None
    lowered = phrase.lower()
    if any(term and term in lowered for term in incumbent):
        return None
    if re.search(
        r"\b(?:performance|cost|application|compete|substitut|include|possess|require|"
        r"strength-to-weight)\b",
        phrase,
        re.I,
    ):
        return None
    if re.match(r"^(?:few|some|many|most|other|various|following)\b", lowered):
        return None
    if re.search(r"\b(?:may|can|could|ensue|following|available|effective)\b", lowered):
        return None
    if re.search(r"\b(?:high-strength|low-alloy)\b", lowered):
        return None
    return phrase


def parse_import_sources(text: str, commodity: str | None = None) -> list[dict[str, Any]]:
    """Parse US import-source shares, used when world production is withheld."""
    match = re.search(
        r"Import Sources[^:]*:\s*(.*?)(?=\n(?:Tariff|Depletion Allowance|Government Stockpile):|\Z)",
        text,
        re.S,
    )
    if not match:
        return []
    block = match.group(1)
    segments = re.findall(
        r"([A-Z][A-Za-z0-9 /()'\-]{1,60}):\s*(.*?)(?=\s+[A-Z][A-Za-z0-9 /()'\-]{1,60}:|\Z)",
        block,
        re.S,
    )
    chosen = ""
    if "total imports:" in block.lower():
        chosen = re.split(r"total imports:", block, flags=re.I)[1]
    elif segments:
        if commodity:
            keyword = commodity.split("-")[0].lower()
            match_label = next((body for label, body in segments if keyword in label.lower()), None)
            chosen = match_label or segments[0][1]
        else:
            chosen = segments[0][1]
    else:
        # A product label may contain commas ("Metal, oxide, and salts:") or be absent.
        head, sep, tail = block.strip().partition(":")
        chosen = tail if sep and "%" not in head and len(head) < 60 else block

    # A segment ends at the first sentence; anything after it is commentary.
    chosen = chosen.split(". ")[0].strip().rstrip(".")

    rows: list[dict[str, Any]] = []
    for segment in chosen.split(";"):
        match = re.search(
            r"([A-Z][A-Za-z .()'\-]+?),\s*(?:\d+\s+)?(\d+(?:\.\d+)?)\s*%",
            segment,
        )
        if not match:
            continue
        name = clean_phrase(match.group(1))
        name = re.sub(r"^(?:and|and other|other)\s+", "", name, flags=re.I)
        if not name or name.lower() in {"other", "and other"}:
            continue
        share = float(match.group(2)) / 100.0
        rows.append({"country": name, "share": share, "row": f"{name}, {match.group(2)}%"})
    return rows


def compute_concentration(rows: list[dict[str, Any]]) -> dict[str, float]:
    shares = sorted((r["share"] for r in rows if r.get("share")), reverse=True)
    if not shares:
        return {"top_share": 0.0, "hhi": 0.0, "top3_share": 0.0}
    return {
        "top_share": shares[0],
        "hhi": sum(s * s for s in shares),
        "top3_share": sum(shares[:3]),
    }


def _number(value: str) -> float | None:
    cleaned = value.replace(",", "").strip()
    if cleaned in {"NA", "\u2014", "\u2013", "\u2212", "-", ""}:
        return None
    cleaned = cleaned.removeprefix(">")
    cleaned = re.sub(r"^[eErRpP]", "", cleaned).strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


# ---------------------------------------------------------------- extraction


def extract(
    conn,
    node: dict[str, Any],
    *,
    client: HttpClient,
    year: int = DEFAULT_YEAR,
) -> ExtractionResult:
    node_id = node["node_id"]
    if node["node_type"] != "material":
        return ExtractionResult("usgs", node_id, skipped="not a material node")

    available = commodity_index(client, year)
    commodity = resolve_commodity(node_id, dict(node["properties"]), available)
    if not commodity:
        return ExtractionResult("usgs", node_id, skipped="no matching USGS commodity")

    url = available[commodity]
    response = client.get(url)
    ref = write_raw(
        source="usgs",
        dataset=f"mcs{year}",
        as_of=_fetch_date(),
        content=response.content,
        url=url,
        http_status=response.status_code,
        etag=response.headers.get("ETag"),
        ext="pdf",
    )
    record_raw(conn, ref, None)

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(response.content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    production = parse_world_production(text, commodity)
    substitutes = parse_substitutes(text, commodity)
    years = production["years"]

    producing_rows = [r for r in production["rows"] if r.get("share")]
    if len(producing_rows) >= 2:
        geo_rows = producing_rows
        geo_basis = "mine_production"
        geo_locator = "World production table"
    else:
        geo_rows = parse_import_sources(text, commodity)
        geo_basis = "import_sources"
        geo_locator = "Import Sources"
    concentration = compute_concentration(geo_rows)

    doc_id = f"usgs:mcs{year}:{commodity}"
    from ..graph import store as graph_store

    graph_store.record_source_document(
        conn,
        doc_id=doc_id,
        source_type="usgs",
        url=url,
        title=f"USGS Mineral Commodity Summaries {year}: {commodity}",
        sha256=ref.sha256,
        relative_path=ref.relative_path,
        metadata={"commodity": commodity, "year": year},
    )

    if re.search(r"nothing substitutes|no known substitute|no substitute", text, re.I):
        substitutability = 0.1
    else:
        substitutability = min(0.6, 0.2 + 0.08 * len(substitutes))

    result = ExtractionResult("usgs", node_id, document={"doc_id": doc_id, "url": url})
    result.properties = {
        "geographic_concentration": round(concentration["top_share"], 4),
        "concentration": round(concentration["hhi"], 4),
        "substitutability": round(substitutability, 4),
        "usgs": {
            "year": year,
            "commodity": commodity,
            "geo_basis": geo_basis,
            "top_country": _top_country(geo_rows),
            "top_share": round(concentration["top_share"], 4),
            "hhi": round(concentration["hhi"], 4),
            "substitutes": substitutes,
            "world_production": production.get("world_production", 0.0),
            "production_years": years,
        },
    }

    for row in geo_rows:
        if not row.get("share"):
            continue
        country_node = ExtractedNode(
            node_id=make_node_id("geography", row["country"]),
            node_type="geography",
            label=row["country"],
            properties={"country": row["country"]},
        )
        result.nodes.append(country_node)
        result.edges.append(
            ExtractedEdge(
                src=country_node.node_id,
                dst=node_id,
                relation="supplies",
                criticality=round(row["share"], 4),
                confidence=0.95,
                share_pct=round(row["share"] * 100, 2),
                source_type="usgs",
                source_url=url,
                quote=row["row"],
                locator=geo_locator,
                status="published",
                properties={
                    "metric": geo_basis,
                    "year": years[-1] if years else year,
                },
            )
        )
        if geo_basis == "mine_production":
            _store_fact(conn, node_id, row, years, doc_id, url)

    for substitute in substitutes:
        sub_id = make_node_id("material", substitute)
        result.nodes.append(
            ExtractedNode(
                node_id=sub_id,
                node_type="material",
                label=substitute,
                properties={"usgs_commodity_hint": substitute},
            )
        )
        result.edges.append(
            ExtractedEdge(
                src=sub_id,
                dst=node_id,
                relation="substitutes",
                criticality=0.3,
                confidence=0.8,
                source_type="usgs",
                source_url=url,
                quote=substitute,
                locator="Substitutes",
                status="published",
                properties={"direction": "can_replace"},
            )
        )

    result.notes.append(
        f"{commodity}: {len(geo_rows)} sources ({geo_basis}), "
        f"top share {concentration['top_share']:.0%}, {len(substitutes)} substitutes"
    )
    return result


def _top_country(rows: list[dict[str, Any]]) -> str | None:
    ranked = sorted(rows, key=lambda r: r.get("share") or 0, reverse=True)
    return ranked[0]["country"] if ranked and ranked[0].get("share") else None


def _store_fact(
    conn,
    material_node_id: str,
    row: dict[str, Any],
    years: list[int],
    doc_id: str,
    url: str,
) -> None:
    if not row.get("share"):
        return
    year = years[-1] if years else None
    with conn.cursor() as cur:
        cur.execute(
            """
            insert into graph_mineral_fact
              (material_node_id, country_code, country_name, metric, value, unit, year,
               share_pct, source_doc_id)
            values (%s, %s, %s, 'mine_production', %s, 'metric tons', %s, %s, %s)
            on conflict (material_node_id, country_code, metric, year) do update set
              value = excluded.value,
              share_pct = excluded.share_pct,
              source_doc_id = excluded.source_doc_id
            """,
            (
                material_node_id,
                slugify(row["country"]),
                row["country"],
                row["production"],
                year,
                round(row["share"] * 100, 2),
                doc_id,
            ),
        )
        if row.get("reserves") is not None:
            cur.execute(
                """
                insert into graph_mineral_fact
                  (material_node_id, country_code, country_name, metric, value, unit, year,
                   share_pct, source_doc_id)
                values (%s, %s, %s, 'reserves', %s, 'metric tons', %s, null, %s)
                on conflict (material_node_id, country_code, metric, year) do update set
                  value = excluded.value,
                  source_doc_id = excluded.source_doc_id
                """,
                (
                    material_node_id,
                    slugify(row["country"]),
                    row["country"],
                    row["reserves"],
                    year,
                    doc_id,
                ),
            )
    conn.commit()


def _fetch_date():
    from datetime import date

    return date.today()
