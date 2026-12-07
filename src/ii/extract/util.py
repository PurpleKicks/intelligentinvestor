"""Small, dependency-free helpers shared by extractors."""

from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")
_NON_SLUG = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    text = text.lower().replace("&", " and ")
    text = _NON_SLUG.sub("_", text).strip("_")
    return _WS.sub("_", text)


def node_id(node_type: str, label: str) -> str:
    return f"{node_type}:{slugify(label)}"


def clean_phrase(value: str) -> str:
    return _WS.sub(" ", value).strip(" .,;:")


def split_list(value: str) -> list[str]:
    """Split a prose list into cleaned phrases, dropping empty fragments."""
    parts = re.split(r"\s*(?:;|,|\band\b|\bor\b)\s*", value)
    return [p for p in (clean_phrase(x) for x in parts) if len(p) >= 2]
