"""PubMed abstract retrieval through NCBI E-utilities."""

from __future__ import annotations

import re
from typing import Any
from xml.etree import ElementTree

from ..content import normalise_markup
from .base import LiteratureClient

BASE_URL = "https://eutils.ncbi.nlm.nih.gov"
_PMID = re.compile(r"^\d+$")


def parse_abstract_xml(raw: str) -> str | None:
    """Extract one or more labelled PubMed abstract sections."""
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        return None
    sections: list[str] = []
    for node in root.findall(".//{*}AbstractText"):
        body = " ".join(part.strip() for part in node.itertext() if part.strip())
        body = normalise_markup(body)
        if not body:
            continue
        label = (node.attrib.get("Label") or node.attrib.get("NlmCategory") or "").strip()
        sections.append(f"{label}: {body}" if label else body)
    return " ".join(sections) or None


class PubMedClient(LiteratureClient):
    """Async PubMed abstract client."""

    async def get_abstract(self, pmid: str) -> str | None:
        if not _PMID.fullmatch(pmid):
            raise ValueError("pmid must contain digits only")
        raw = await self.get_text(
            "/entrez/eutils/efetch.fcgi",
            params={"db": "pubmed", "id": pmid, "retmode": "xml"},
            accept="application/xml, text/xml",
        )
        return parse_abstract_xml(raw)

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("min_interval", 0.34)
        kwargs.setdefault("concurrency", 3)
        super().__init__(base_url=BASE_URL, **kwargs)
