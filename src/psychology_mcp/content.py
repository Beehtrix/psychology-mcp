"""Shared normalization for claim-bearing XML/HTML literature content."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any
from xml.etree import ElementTree

_BOILERPLATE_ABSTRACT = re.compile(
    r"^(?:"
    r"no\s+abstract(?:\s+(?:is\s+)?(?:currently\s+)?(?:available|provided))?"
    r"|abstract\s+(?:is\s+)?(?:not\s+available|unavailable|not\s+provided)"
    r"|not\s+available"
    r")[.\s]*$",
    re.IGNORECASE,
)


class _PlainTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


def normalise_markup(value: Any) -> str | None:
    """Convert one JATS/HTML fragment or list element to normalized plain text."""
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, str):
        return None
    parser = _PlainTextParser()
    try:
        candidate = value
        if re.fullmatch(r"\s*&lt;/?jats:[^>]+&gt;.*", value, flags=re.IGNORECASE | re.DOTALL):
            candidate = html.unescape(value)
        parser.feed(candidate)
        parser.close()
    except (TypeError, ValueError):
        return None
    text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
    if not text or _BOILERPLATE_ABSTRACT.fullmatch(text):
        return None
    return text


def xml_document_text(raw: str) -> str | None:
    """Collapse XML document text without relying on a source-specific schema."""
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        return None
    text = " ".join(part.strip() for part in root.itertext() if part.strip())
    return re.sub(r"\s+", " ", text).strip() or None
