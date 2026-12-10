"""openFDA drug-label extractor.

A drug label states the product's active ingredients and manufacturer. Both are
direct supply-chain facts: the active ingredient is an input the product cannot be
made without, and the manufacturer is the upstream producer.
"""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import quote

from ..http import HttpClient
from ..rawstore import record_raw, write_raw
from .models import ExtractedEdge, ExtractedNode, ExtractionResult
from .util import clean_phrase, slugify
from .util import node_id as make_node_id

log = logging.getLogger(__name__)

LABEL_API = "https://api.fda.gov/drug/label.json"
_DOSE = re.compile(r"\s+\d")


def _search_target(node: dict[str, Any]) -> tuple[str, str | None]:
    """Return the openFDA field and query for a product or ingredient node."""
    props = dict(node["properties"])
    is_component = node["node_type"] == "component"
    default_field = "openfda.substance_name" if is_component else "openfda.generic_name"
    if props.get("openfda_query"):
        return str(props.get("openfda_field") or default_field), str(props["openfda_query"])
    ingredient = props.get("active_ingredient")
    if isinstance(ingredient, str) and ingredient.strip():
        return "openfda.substance_name", ingredient
    if props.get("generic_name"):
        return str(props.get("openfda_field") or default_field), str(props["generic_name"])
    suffix = node["node_id"].split(":", 1)[-1].replace("_", " ")
    return default_field, suffix or None


def _ingredient_name(raw: str) -> str | None:
    text = clean_phrase(raw)
    match = _DOSE.search(text)
    if match:
        text = text[: match.start()]
    text = re.sub(r"\([^)]*\)", "", text).strip()
    return clean_phrase(text) or None


def parse_label(label: dict[str, Any]) -> dict[str, Any]:
    """Extract the fields we use, tolerating openFDA's inconsistent shapes."""
    openfda = label.get("openfda") or {}
    ingredients = [
        name
        for raw in label.get("active_ingredient") or []
        if (name := _ingredient_name(str(raw)))
    ]
    if not ingredients:
        ingredients = [
            clean_phrase(str(name))
            for name in openfda.get("substance_name") or []
            if clean_phrase(str(name))
        ]
    return {
        "ingredients": list(dict.fromkeys(ingredients)),
        "manufacturers": list(
            dict.fromkeys(
                clean_phrase(str(m)) for m in openfda.get("manufacturer_name") or [] if str(m).strip()
            )
        ),
        "generic_names": list(openfda.get("generic_name") or []),
        "brand_names": list(openfda.get("brand_name") or []),
        "product_type": (openfda.get("product_type") or [None])[0],
    }


def _preferred_manufacturers(node: dict[str, Any]) -> list[str]:
    """Declared manufacturer names from the chain template, split into tokens."""
    props = dict(node["properties"])
    raw = props.get("manufacturer") or props.get("manufacturers") or ""
    if isinstance(raw, list):
        raw = ", ".join(str(item) for item in raw)
    return [
        part.strip()
        for part in re.split(r"[,/;]|\band\b", str(raw), flags=re.I)
        if part.strip()
    ]


def _label_manufacturers(label: dict[str, Any]) -> list[str]:
    return parse_label(label)["manufacturers"]


def _select_label(results: list[dict[str, Any]], node: dict[str, Any]) -> dict[str, Any]:
    """Prefer a label from the declared manufacturer over a repackager label.

    openFDA often returns repackagers first (for example A-S Medication Solutions
    for Mounjaro). A repackager does not make the drug substance, so its name must
    not become a ``manufactures`` edge for the product.
    """
    preferred = _preferred_manufacturers(node)
    if preferred:
        for label in results:
            names = " | ".join(_label_manufacturers(label)).lower()
            if any(token.lower() in names for token in preferred):
                return label
    return results[0]


def extract(
    conn,
    node: dict[str, Any],
    *,
    client: HttpClient,
    year: int = 0,
) -> ExtractionResult:
    del year
    node_id = node["node_id"]
    if node["node_type"] not in {"product", "component"}:
        return ExtractionResult("openfda", node_id, skipped="not a product or component node")
    if node["node_type"] == "component":
        # A drug label names the finished-dose manufacturer, not the producer of
        # the active ingredient. Treating that name as the API maker would put a
        # repackager upstream of the ingredient, which is backwards.
        return ExtractionResult(
            "openfda", node_id, skipped="label does not identify the API manufacturer"
        )

    field, query = _search_target(node)
    if not query:
        return ExtractionResult("openfda", node_id, skipped="no product/ingredient query")

    url = f"{LABEL_API}?search={field}:%22{quote(query)}%22&limit=5"
    try:
        payload = client.get_json(url)
    except Exception as exc:  # HTTP layer already retries; treat as skip
        return ExtractionResult("openfda", node_id, skipped=f"openFDA miss: {exc}")

    results = payload.get("results") if isinstance(payload, dict) else None
    if not results:
        return ExtractionResult("openfda", node_id, skipped="no openFDA label")

    label = _select_label(results, node)
    parsed = parse_label(label)
    if not parsed["ingredients"] and not parsed["manufacturers"]:
        return ExtractionResult("openfda", node_id, skipped="label has no ingredients or manufacturer")

    preferred = _preferred_manufacturers(node)
    manufacturers = parsed["manufacturers"]
    if preferred:
        manufacturers = [
            name
            for name in manufacturers
            if any(token.lower() in name.lower() for token in preferred)
        ]

    import json

    content = json.dumps(label, sort_keys=True).encode()
    ref = write_raw(
        source="openfda",
        dataset="drug_label",
        as_of=__import__("datetime").date.today(),
        content=content,
        url=url,
        http_status=200,
        ext="json",
    )
    record_raw(conn, ref, None)

    doc_id = f"openfda:{slugify(query)}"
    from ..graph import store as graph_store

    graph_store.record_source_document(
        conn,
        doc_id=doc_id,
        source_type="openfda",
        url=url,
        title=f"openFDA label: {query}",
        sha256=ref.sha256,
        relative_path=ref.relative_path,
        metadata={"query": query, "brands": parsed["brand_names"]},
    )

    result = ExtractionResult("openfda", node_id, document={"doc_id": doc_id, "url": url})
    if node["node_type"] == "product":
        for ingredient in parsed["ingredients"]:
            component = ExtractedNode(
                node_id=make_node_id("component", ingredient),
                node_type="component",
                label=ingredient.title(),
                properties={"active_ingredient": True},
            )
            # The API of a single-ingredient product is the product itself; a
            # self-edge adds no supply-chain information.
            if component.node_id == f"component:{node_id.split(':', 1)[-1]}":
                continue
            result.nodes.append(component)
            result.edges.append(
                ExtractedEdge(
                    src=node_id,
                    dst=component.node_id,
                    relation="uses_input",
                    criticality=1.0,
                    confidence=0.95,
                    source_type="openfda",
                    source_url=url,
                    quote=ingredient,
                    locator="openFDA drug label: active_ingredient",
                    status="published",
                    properties={"role": "active_ingredient"},
                )
            )

    for manufacturer in manufacturers:
        company_id = _resolve_company(conn, manufacturer)
        result.nodes.append(
            ExtractedNode(
                node_id=company_id,
                node_type="company",
                label=manufacturer,
                properties={"openfda_manufacturer": manufacturer},
            )
        )
        result.edges.append(
            ExtractedEdge(
                src=company_id,
                dst=node_id,
                relation="manufactures",
                criticality=1.0,
                confidence=0.9,
                source_type="openfda",
                source_url=url,
                quote=manufacturer,
                locator="openFDA drug label: openfda.manufacturer_name",
                status="published",
                properties={"role": "manufacturer"},
            )
        )

    result.notes.append(
        f"{query}: {len(parsed['ingredients'])} active ingredients, "
        f"{len(parsed['manufacturers'])} manufacturers"
    )
    return result


def _resolve_company(conn, manufacturer: str) -> str:
    """Reuse an existing company node when the label name matches it exactly."""
    from .. import db

    row = db.fetch_one(
        conn,
        """
        select node_id from graph_nodes
         where node_type = 'company' and lower(label) = lower(%s)
         limit 1
        """,
        (manufacturer,),
    )
    if row:
        return row["node_id"]
    return make_node_id("company", manufacturer)
