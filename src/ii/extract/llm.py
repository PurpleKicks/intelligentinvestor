"""Optional LLM-assisted extraction.

The LLM is a *candidate generator*, never a publisher. It receives one node and a
text window from a public filing, and must return edges with a verbatim quote and
a locator. Every accepted candidate is written as ``hypothesis``; a reviewer must
publish it before it can affect a chokepoint score.

Provider policy (docs/09): Gemini first, then OpenRouter, Groq, local Ollama. The
extractor is only registered for runs that ask for it, and it skips cleanly when
no provider is configured. No paid provider is required for the pipeline to run.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from ..config import Settings, get_settings
from ..graph import NODE_TYPES, RELATIONS
from ..http import HttpClient
from . import sec_text
from .models import ExtractedEdge, ExtractedNode, ExtractionResult

log = logging.getLogger(__name__)

PROMPT_VERSION = "llm-extract-v1"
MAX_WINDOW_CHARS = 12_000
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    api_key: str | None = None
    host: str | None = None


def select_provider(
    settings: Settings | None = None,
    *,
    client: HttpClient | None = None,
    probe_ollama: bool = True,
) -> Provider | None:
    """Return the first configured provider in policy order, or None.

    II_LLM_PROVIDER env var forces one provider (used by the unattended
    refresh chain to pin local Ollama: no API keys, no per-run cost).
    """
    settings = settings or get_settings()
    forced = (__import__("os").environ.get("II_LLM_PROVIDER") or "").strip().lower()
    if forced == "ollama" and settings.ollama_host:
        if not probe_ollama or client is None or _ollama_available(client, settings.ollama_host):
            return Provider("ollama", settings.ollama_model, host=settings.ollama_host)
        return None
    for name in settings.llm_providers:
        if name == "gemini" and settings.gemini_api_key:
            return Provider("gemini", settings.gemini_model, settings.gemini_api_key)
        if name == "openrouter" and settings.openrouter_api_key:
            return Provider("openrouter", settings.openrouter_model, settings.openrouter_api_key)
        if name == "groq" and settings.groq_api_key:
            return Provider("groq", settings.groq_model, settings.groq_api_key)
        if name == "ollama" and settings.ollama_host:
            if not probe_ollama:
                return Provider("ollama", settings.ollama_model, host=settings.ollama_host)
            if client is not None and _ollama_available(client, settings.ollama_host):
                return Provider("ollama", settings.ollama_model, host=settings.ollama_host)
    return None


def _ollama_available(client: HttpClient, host: str) -> bool:
    try:
        client.get_json(f"{host.rstrip('/')}/api/tags")
        return True
    except Exception:  # a local daemon that is not running is a normal, quiet skip
        return False


def build_prompt(node_id: str, text: str) -> str:
    relations = ", ".join(RELATIONS)
    return f"""You extract supply-chain dependencies from a public SEC annual report.

The node being expanded is: {node_id}

Return a JSON array. Each item must have exactly these fields:
  src, dst, relation, criticality, confidence, quote, locator,
  src_node_type, dst_node_type, src_label, dst_label

Rules:
- At least one of src/dst must be {node_id}. The other endpoint is the required input,
  supplier, manufacturer or service.
- relation must be one of: {relations}.
- criticality and confidence are numbers from 0 to 1.
- quote must be copied verbatim from SOURCE TEXT. Do not paraphrase or shorten.
- locator must name the filing section, e.g. "20-F Item 4.B".
- Never guess. If the text does not support an edge, return [].
- Do not use outside knowledge.

SOURCE TEXT:
{text[:MAX_WINDOW_CHARS]}
"""


def complete(provider: Provider, client: HttpClient, prompt: str) -> str:
    """Call one provider and return its raw text response."""
    if provider.name == "gemini":
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{provider.model}:generateContent?key={provider.api_key}"
        )
        payload: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
        }
        data = client.post_json(url, payload)
        return str(data["candidates"][0]["content"]["parts"][0]["text"])

    if provider.name in {"openrouter", "groq"}:
        url = (
            "https://openrouter.ai/api/v1/chat/completions"
            if provider.name == "openrouter"
            else "https://api.groq.com/openai/v1/chat/completions"
        )
        headers = {"Authorization": f"Bearer {provider.api_key}"}
        if provider.name == "openrouter":
            headers["X-Title"] = "Intelligent Investor graph extraction"
        payload = {
            "model": provider.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
        }
        data = client.post_json(url, payload, headers=headers)
        return str(data["choices"][0]["message"]["content"])

    if provider.name == "ollama":
        host = (provider.host or "http://localhost:11434").rstrip("/")
        payload = {
            "model": provider.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }
        data = client.post_json(f"{host}/api/chat", payload)
        return str(data["message"]["content"])

    raise ValueError(f"unknown LLM provider {provider.name!r}")


def _load_json(raw: str) -> Any:
    text = _FENCE.sub("", raw.strip())
    start = min((index for index in (text.find("["), text.find("{")) if index >= 0), default=-1)
    if start < 0:
        raise ValueError("LLM response contained no JSON")
    return json.loads(text[start:])


def _node_for(
    node_id: str,
    *,
    node_type: str | None,
    label: str | None,
    properties: dict[str, Any] | None,
) -> ExtractedNode:
    prefix, _, slug = node_id.partition(":")
    resolved_type = node_type or prefix or "component"
    if resolved_type not in NODE_TYPES:
        resolved_type = "component"
    resolved_label = label or slug.replace("_", " ").title() or node_id
    return ExtractedNode(
        node_id=node_id,
        node_type=resolved_type,
        label=resolved_label,
        properties={**(properties or {}), "extraction": "llm", "prompt_version": PROMPT_VERSION},
    )


def parse_candidates(
    raw: str,
    *,
    node_id: str,
    text: str,
    source_url: str,
    default_locator: str = "LLM extraction",
) -> tuple[list[ExtractedNode], list[ExtractedEdge], list[str]]:
    """Validate an LLM response into typed candidates.

    Invalid items are rejected with a reason; they are never silently repaired.
    Every returned edge has status ``hypothesis``.
    """
    payload = _load_json(raw)
    items = payload.get("edges") if isinstance(payload, dict) else payload
    if isinstance(payload, dict) and "src" in payload and "dst" in payload:
        # Small local models (Ollama format=json) return one edge object
        # instead of an array; wrap it — per-item validation below still
        # applies (verbatim quote, relation, node touch).
        items = [payload]
    if not isinstance(items, list):
        raise ValueError("LLM response must be a JSON array or an object with an 'edges' array")

    nodes: dict[str, ExtractedNode] = {}
    edges: list[ExtractedEdge] = []
    rejected: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            rejected.append(f"item {index}: not an object")
            continue
        try:
            src = str(item["src"]).strip()
            dst = str(item["dst"]).strip()
            relation = str(item["relation"]).strip()
            quote = str(item["quote"])
            locator = str(item.get("locator") or default_locator)
            criticality = float(item.get("criticality", 0.5))
            confidence = float(item.get("confidence", 0.5))
        except (KeyError, TypeError, ValueError) as exc:
            rejected.append(f"item {index}: {exc}")
            continue

        if node_id not in {src, dst}:
            rejected.append(f"item {index}: edge does not touch {node_id}")
            continue
        if relation not in RELATIONS:
            rejected.append(f"item {index}: unknown relation {relation!r}")
            continue
        if not quote.strip() or quote not in text:
            rejected.append(f"item {index}: quote is not verbatim in the source text")
            continue
        if not 0.0 <= criticality <= 1.0 or not 0.0 <= confidence <= 1.0:
            rejected.append(f"item {index}: criticality/confidence outside 0..1")
            continue

        pairs = (
            (src, item.get("src_node_type"), item.get("src_label"), item.get("src_properties")),
            (dst, item.get("dst_node_type"), item.get("dst_label"), item.get("dst_properties")),
        )
        for endpoint, node_type, label, properties in pairs:
            if endpoint in nodes:
                continue
            nodes[endpoint] = _node_for(
                endpoint,
                node_type=str(node_type) if node_type else None,
                label=str(label) if label else None,
                properties=properties if isinstance(properties, dict) else None,
            )

        edges.append(
            ExtractedEdge(
                src=src,
                dst=dst,
                relation=relation,
                criticality=criticality,
                confidence=confidence,
                source_type="llm",
                source_url=source_url,
                quote=quote,
                locator=locator,
                status="hypothesis",
                properties={
                    "prompt_version": PROMPT_VERSION,
                    **(
                        item["properties"]
                        if isinstance(item.get("properties"), dict)
                        else {}
                    ),
                },
            )
        )
    return list(nodes.values()), edges, rejected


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
        return ExtractionResult("llm", node_id, skipped="not a company node")

    provider = select_provider(client=client)
    if provider is None:
        return ExtractionResult("llm", node_id, skipped="no LLM provider configured")

    document = sec_text.load_annual_filing(conn, node, client=client)
    if document is None:
        return ExtractionResult("llm", node_id, skipped="no annual filing text")

    sentences = document["sentences"]
    if not sentences:
        return ExtractionResult("llm", node_id, skipped="no dependency sentences in filing")
    window = "\n".join(f"[{locator}] {sentence}" for locator, sentence in sentences)
    raw = complete(provider, client, build_prompt(node_id, window))
    nodes, edges, rejected = parse_candidates(
        raw,
        node_id=node_id,
        text=window,
        source_url=document["url"],
        default_locator=f"{document['form']} business/risk section",
    )

    result = ExtractionResult(
        "llm",
        node_id,
        nodes=nodes,
        edges=edges,
        document={"doc_id": document["doc_id"], "url": document["url"]},
    )
    result.notes.append(
        f"{provider.name}/{provider.model}: {len(edges)} accepted, {len(rejected)} rejected"
    )
    for reason in rejected[:5]:
        result.notes.append(f"rejected: {reason}")
    return result
