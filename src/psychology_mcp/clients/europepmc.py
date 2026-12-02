"""Europe PMC metadata and OA full-text retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from ..content import normalise_markup
from .base import LiteratureClient

BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest"


@dataclass(frozen=True)
class EuropePMCContent:
    abstract: str | None
    full_text_url: str | None
    license: str | None


class EuropePMCClient(LiteratureClient):
    """Async Europe PMC lookup behind the psychology literature gateway."""

    async def get_content(
        self, *, pmid: str | None = None, pmcid: str | None = None
    ) -> EuropePMCContent:
        identifier = pmcid or pmid
        if not identifier:
            return EuropePMCContent(None, None, None)
        query = f"PMCID:{pmcid}" if pmcid else f"EXT_ID:{pmid} AND SRC:MED"
        payload = await self.get_json(
            "/search",
            params={
                "query": query,
                "format": "json",
                "pageSize": 1,
                "resultType": "core",
            },
        )
        results = (payload.get("resultList") or {}).get("result") or []
        if not results:
            return EuropePMCContent(None, None, None)
        result = results[0]
        if not isinstance(result, dict):
            return EuropePMCContent(None, None, None)
        if pmid and str(result.get("pmid") or "") != str(pmid):
            return EuropePMCContent(None, None, None)
        if pmcid and str(result.get("pmcid") or "") != str(pmcid):
            return EuropePMCContent(None, None, None)
        abstract = normalise_markup(result.get("abstractText"))
        resolved_pmcid = str(result.get("pmcid") or pmcid or "")
        open_value = result.get("isOpenAccess")
        is_open = open_value is True or str(open_value).lower() in {"y", "yes", "1"}
        full_text_url = (
            f"{BASE_URL}/{resolved_pmcid}/fullTextXML" if resolved_pmcid and is_open else None
        )
        return EuropePMCContent(
            abstract=abstract,
            full_text_url=full_text_url,
            license=result.get("license"),
        )

    async def get_full_text_xml(self, url: str) -> str:
        parsed = httpx.URL(url)
        if (
            parsed.scheme != "https"
            or parsed.host != "www.ebi.ac.uk"
            or not parsed.path.startswith("/europepmc/webservices/rest/")
        ):
            raise ValueError("Europe PMC content URL is outside the expected HTTPS surface")
        return await self.get_text(url, accept="application/xml, text/xml")

    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("min_interval", 0.2)
        kwargs.setdefault("concurrency", 3)
        super().__init__(base_url=BASE_URL, **kwargs)
