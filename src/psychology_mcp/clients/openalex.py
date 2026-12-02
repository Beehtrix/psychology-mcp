"""OpenAlex connector — the retraction source (AGE-577).

`DECISION.md` §1 names OpenAlex the **sole source of standing `retraction_status`**, and
that is its load-bearing role here. `02-openalex.md` §3 measured `is_retracted` present as
an explicit boolean on 12/12 records — never absent, never null — which is what makes
`NOT_RETRACTED` sayable at all under constitution VII(d).

Three payload details below came from reading the raw fixture, not from the dossier's
field table, and each breaks a plausible implementation:

1. `ids.pmid` is a URL (`https://pubmed.ncbi.nlm.nih.gov/27273169`), not a bare number.
2. `ids.openalex` is a URL (`https://openalex.org/W2409023364`), not a bare `W…` id.
3. `primary_location.source.issn` is a LIST; `issn_l` is the single canonical value.

OpenAlex is an INDEX, not a registration authority, so every classification it yields is
`INDEX_ASSERTED` and never `REGISTERED` — the precedence rule recorded in AGE-575.
"""

import os
import re
from typing import Any

import httpx

from ..models.cross_references import CrossReferences
from ..models.work import (
    ClassificationBasis,
    ContentAvailability,
    ContentSource,
    FullTextFormat,
    RetractionStatus,
    VenueClass,
    Work,
)
from .base import LiteratureClient, encode_doi_path_segment

BASE_URL = "https://api.openalex.org"
CONTENT_ORIGINS = frozenset({"content.openalex.org"})

# MEASURED 2026-08-16 against the live API: a `filter=doi:A|B|...` accepts up to 100 values.
# 101 returns HTTP 400 with an explicit body - "Maximum number of values exceeded for doi."
# Treated as a chunk size rather than a guarantee; a 400 on this route is still handled as
# an upstream error rather than silently swallowed, per 03-crossref.md 8's warning that
# observed limits are runtime state.
MAX_FILTER_VALUES = 100

_OPENALEX_ID = re.compile(r"(W\d+)")
_TRAILING_DIGITS = re.compile(r"(\d+)\s*$")

# OpenAlex's `type` vocabulary is COARSER than Crossref's. `article` in particular does not
# distinguish a peer-reviewed journal article from an institutional-repository copy —
# 02-openalex.md §3 records Q3 as a repository record typed `article` with no DOI. Mapping
# `article` straight to peer-reviewed-article would assert peer review OpenAlex never
# claimed, which is the laundering constitution VII(a) exists to prevent. So `article` is
# resolved against the SOURCE type instead; see `classify`.
_TYPE_TO_VENUE: dict[str, VenueClass] = {
    "book": VenueClass.BOOK,
    "book-chapter": VenueClass.BOOK_CHAPTER,
    "preprint": VenueClass.PREPRINT,
    "posted-content": VenueClass.PREPRINT,
    "dissertation": VenueClass.GREY,
    "report": VenueClass.GREY,
    "dataset": VenueClass.GREY,
}


def _source(record: dict[str, Any]) -> dict[str, Any]:
    return ((record.get("primary_location") or {}).get("source") or {}) or {}


def classify(record: dict[str, Any]) -> tuple[VenueClass, ClassificationBasis]:
    """Resolve venue class from OpenAlex's type, corroborated by the source type.

    `type: article` + `primary_location.source.type: journal` is treated as a
    peer-reviewed article. That corroboration is what makes the call honest: the work type
    alone is ambiguous, but a work OpenAlex places in a journal is a journal article by
    OpenAlex's own account.

    MEASURED: all five records in the C1 fixture are `article` in a `journal` source, so
    the positive branch is fixture-verified. The negative branch — `article` in a
    non-journal source resolving to `UNVERIFIED` — is DEFENSIVE and has not been exercised
    against a captured repository payload. Recorded rather than overstated.

    Basis is always `INDEX_ASSERTED`: OpenAlex is an index, not a registration authority.
    """
    raw_type = record.get("type")
    if not raw_type:
        return VenueClass.UNVERIFIED, ClassificationBasis.NONE

    if raw_type == "article":
        if _source(record).get("type") == "journal":
            return VenueClass.PEER_REVIEWED_ARTICLE, ClassificationBasis.INDEX_ASSERTED
        # An article-shaped record that OpenAlex does not place in a journal. The raw type
        # survives on Work.source_type; we simply decline to call it peer-reviewed.
        return VenueClass.UNVERIFIED, ClassificationBasis.NONE

    venue = _TYPE_TO_VENUE.get(raw_type)
    if venue is None:
        return VenueClass.UNVERIFIED, ClassificationBasis.NONE
    return venue, ClassificationBasis.INDEX_ASSERTED


def retraction_status(record: dict[str, Any]) -> RetractionStatus:
    """Read `is_retracted`, which OpenAlex reports as an explicit boolean.

    This is the only connector in the roster that answers "is this retracted?" in BOTH
    directions, which is what permits `NOT_RETRACTED` under constitution VII(d). A missing
    key still yields `UNKNOWN` — the measurement was 12/12 present, not a guarantee.
    """
    value = record.get("is_retracted")
    if value is True:
        return RetractionStatus.RETRACTED
    if value is False:
        return RetractionStatus.NOT_RETRACTED
    return RetractionStatus.UNKNOWN


def _cross_references(record: dict[str, Any]) -> CrossReferences:
    ids = record.get("ids") or {}
    source = _source(record)

    openalex_raw = ids.get("openalex") or record.get("id") or ""
    openalex_match = _OPENALEX_ID.search(str(openalex_raw))

    pmid_match = _TRAILING_DIGITS.search(str(ids.get("pmid") or ""))

    issn_list = source.get("issn") or []
    issn = source.get("issn_l") or (issn_list[0] if issn_list else None)

    return CrossReferences(
        doi=ids.get("doi") or record.get("doi"),
        pmid=pmid_match.group(1) if pmid_match else None,
        pmcid=(str(ids["pmcid"]).rstrip("/").rsplit("/", 1)[-1] if ids.get("pmcid") else None),
        openalex_id=openalex_match.group(1) if openalex_match else None,
        issn=issn,
    )


def abstract_text(record: dict[str, Any]) -> str | None:
    """Reconstruct OpenAlex's inverted abstract index.

    Sparse positions are tolerated because only occupied positions carry tokens, but
    conflicting tokens at the same position or malformed token positions fail closed.
    """
    inverted = record.get("abstract_inverted_index")
    if not isinstance(inverted, dict) or not inverted:
        return None

    positioned: dict[int, str] = {}
    for token, raw_positions in inverted.items():
        if not isinstance(token, str) or not isinstance(raw_positions, list):
            return None
        for raw_position in raw_positions:
            if type(raw_position) is not int or raw_position < 0:
                return None
            other = positioned.get(raw_position)
            if other is not None and other != token:
                return None
            positioned[raw_position] = token
    if not positioned:
        return None
    return " ".join(positioned[position] for position in sorted(positioned))


def _full_text_location(
    record: dict[str, Any],
) -> tuple[str | None, FullTextFormat | None, str | None]:
    """Select one explicitly OA full-text location and its declared metadata."""
    content_urls = record.get("content_urls") or {}
    best = record.get("best_oa_location") or {}
    primary = record.get("primary_location") or {}
    open_access = record.get("open_access") or {}
    has_oa_location = (
        any(location.get("is_oa") is True for location in (best, primary))
        or open_access.get("is_oa") is True
    )
    if not has_oa_location:
        return None, None, None

    if content_urls.get("grobid_xml"):
        return (
            str(content_urls["grobid_xml"]),
            FullTextFormat.XML,
            best.get("license"),
        )
    pdf = content_urls.get("pdf") or best.get("pdf_url") or open_access.get("oa_url")
    if pdf:
        raw = str(pdf).lower()
        fmt = FullTextFormat.PDF if raw.endswith(".pdf") or "/pdf" in raw else FullTextFormat.HTML
        return str(pdf), fmt, best.get("license") or primary.get("license")
    if best.get("landing_page_url") and best.get("is_oa") is True:
        return (
            str(best["landing_page_url"]),
            FullTextFormat.HTML,
            best.get("license"),
        )
    return None, None, None


def to_work(record: dict[str, Any]) -> Work:
    """Map one OpenAlex work record into the literature envelope."""
    venue_class, basis = classify(record)
    source = _source(record)
    abstract = abstract_text(record)
    full_text_url, full_text_format, full_text_license = _full_text_location(record)
    return Work(
        cross_references=_cross_references(record),
        title=record.get("display_name") or record.get("title"),
        authors=tuple(
            a["author"]["display_name"]
            for a in record.get("authorships") or []
            if (a.get("author") or {}).get("display_name")
        ),
        year=record.get("publication_year"),
        venue_class=venue_class,
        classification_basis=basis,
        source_type=record.get("type"),
        venue=source.get("display_name"),
        publisher=source.get("host_organization_name"),
        retraction_status=retraction_status(record),
        oa_status=(record.get("open_access") or {}).get("oa_status"),
        abstract=abstract,
        abstract_source=ContentSource.OPENALEX if abstract else None,
        content_availability=ContentAvailability.from_presence(
            has_abstract=abstract is not None,
            has_oa_location=full_text_url is not None,
        ),
        full_text_url=full_text_url,
        full_text_format=full_text_format,
        full_text_license=full_text_license,
        full_text_source=ContentSource.OPENALEX if full_text_url else None,
        discovery_route="openalex",
    )


class OpenAlexClient(LiteratureClient):
    """Async OpenAlex client.

    Metadata is keyless-compatible. A free `OPENALEX_API_KEY` raises the metadata
    allowance and is required by OpenAlex's content-download endpoint. The polite pool
    contact still travels separately as `mailto`.
    """

    def __init__(
        self,
        contact_email: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> None:
        kwargs.setdefault("min_interval", 0.2)
        kwargs.setdefault("concurrency", 4)
        super().__init__(base_url=BASE_URL, **kwargs)
        self._contact = (contact_email or "").strip()
        self._api_key = (
            api_key if api_key is not None else os.environ.get("OPENALEX_API_KEY", "")
        ).strip()
        self._credits_limit: int | None = None
        self._credits_remaining: int | None = None

    def _params(self, extra: dict[str, Any]) -> dict[str, Any]:
        params = dict(extra)
        if self._contact:
            params["mailto"] = self._contact
        if self._api_key:
            params["api_key"] = self._api_key
        return params

    async def _content_params(self) -> dict[str, str]:
        return {"api_key": self._api_key} if self._api_key else {}

    @property
    def is_content_configured(self) -> bool:
        """Whether authenticated OpenAlex content retrieval is available."""
        return bool(self._api_key)

    async def get_content_text(self, url: str, *, max_bytes: int = 2_000_000) -> str:
        parsed = httpx.URL(url)
        if parsed.scheme != "https" or parsed.host not in CONTENT_ORIGINS:
            raise ValueError("OpenAlex content URL must use an allowlisted HTTPS host")
        return await self.get_text(
            str(parsed),
            params=await self._content_params(),
            accept="application/xml, text/xml",
            max_bytes=max_bytes,
        )

    def _on_response(self, response: httpx.Response) -> None:
        """Record OpenAlex's daily CREDIT budget.

        MEASURED 2026-08-16: OpenAlex publishes `x-ratelimit-limit: 1000`,
        `x-ratelimit-remaining`, and `x-ratelimit-reset` — note the spelling differs from
        the `x-rate-limit-*` scheme the gate reads, and the QUANTITY differs too. This is a
        budget of calls per period, not a permitted rate, so it deliberately does NOT feed
        request spacing: exhausting a daily budget is not something a shorter interval
        fixes. Exposed for observability and for a caller that wants to back off before the
        budget runs out.
        """
        for header, attr in (
            ("x-ratelimit-limit", "_credits_limit"),
            ("x-ratelimit-remaining", "_credits_remaining"),
        ):
            raw = response.headers.get(header)
            if raw is not None:
                try:
                    setattr(self, attr, int(raw))
                except ValueError:
                    pass

    @property
    def credits_limit(self) -> int | None:
        """Daily call budget OpenAlex last reported, or None if never seen."""
        return self._credits_limit

    @property
    def credits_remaining(self) -> int | None:
        """Calls remaining in the current budget window, or None if never seen."""
        return self._credits_remaining

    async def search_works(self, query: str, per_page: int = 50) -> tuple[list[Work], int | None]:
        """Phase 1, fuzzy (ADR-001 §3).

        The returned count is `meta.count` — a WITHIN-CONNECTOR signal only. Constitution
        III: never compare or sum it across connectors, which measured three orders of
        magnitude apart for identical queries.
        """
        payload = await self.get_json(
            "/works", params=self._params({"search": query, "per-page": per_page})
        )
        works = [to_work(record) for record in payload.get("results") or []]
        return works, (payload.get("meta") or {}).get("count")

    async def get_work(self, doi: str) -> Work:
        """Phase 2, strict. OpenAlex resolves a DOI directly via the `https://doi.org/` form."""
        return to_work(
            await self.get_json(
                f"/works/https://doi.org/{encode_doi_path_segment(doi)}",
                params=self._params({}),
            )
        )

    async def get_works_by_doi(self, dois: list[str]) -> dict[str, Work]:
        """Resolve many DOIs in as few calls as possible.

        MEASURED 2026-08-16: `filter=doi:A|B|...` accepts bare DOIs, pipe-separated, up to
        `MAX_FILTER_VALUES` per request. This is what makes retraction clearing affordable
        on a search result — N single lookups would cost N calls against a shared rate
        budget, which is the Forbidden Pattern "unbounded concurrency → 429 loops, IP bans"
        wearing a different hat.

        Returns a mapping of LOWERCASED doi → Work. A DOI the index does not know is simply
        absent from the mapping; a missing key is not an error, and must not be read as a
        negative signal about the work.
        """
        wanted = [d for d in dict.fromkeys(d.strip() for d in dois) if d]
        found: dict[str, Work] = {}
        for start in range(0, len(wanted), MAX_FILTER_VALUES):
            chunk = wanted[start : start + MAX_FILTER_VALUES]
            payload = await self.get_json(
                "/works",
                params=self._params({"filter": "doi:" + "|".join(chunk), "per-page": len(chunk)}),
            )
            for record in payload.get("results") or []:
                work = to_work(record)
                if work.cross_references.doi:
                    found[work.cross_references.doi.lower()] = work
        return found
