"""DOI path-segment encoding — issue #24.

Crossref / OpenAlex / Semantic Scholar put the DOI into the request path. Left
unencoded, `#` becomes a fragment, `?` becomes a query, and `%` is decoded by the
server into a different DOI. When the truncated form exists upstream, `get_work`
returns another work's record under the requested DOI — a provenance error under
constitution VII.

No network. Each test swaps in an `httpx.MockTransport` that records
`request.url.raw_path` so encoding is asserted on the wire bytes, not a decoded path.
"""

from __future__ import annotations

import httpx
import pytest

from psychology_mcp.clients import crossref as cr
from psychology_mcp.clients import openalex as oa
from psychology_mcp.clients import semanticscholar as s2
from psychology_mcp.clients.base import encode_doi_path_segment

# The three forms that fail unencoded, plus a SICI DOI that must keep producing
# today's path (parentheses, angle brackets, semicolon, colon all stay literal).
_HASH = "10.1000/abc#1"
_QUERY = "10.1000/abc?x"
_PERCENT = "10.1000/abc%2Fdef"
_SICI = "10.1002/(SICI)1097-4571(199806)49:8<693::AID-ASI4>3.0.CO;2-0"

_CASES = (_HASH, _QUERY, _PERCENT)


def test_encode_helper_encodes_fragment_query_and_percent_keeps_slash_and_sici():
    assert encode_doi_path_segment(_HASH) == "10.1000/abc%231"
    assert encode_doi_path_segment(_QUERY) == "10.1000/abc%3Fx"
    assert encode_doi_path_segment(_PERCENT) == "10.1000/abc%252Fdef"
    assert encode_doi_path_segment(_SICI) == _SICI
    assert encode_doi_path_segment("DOI:10.1000/abc#1") == "DOI:10.1000/abc%231"


@pytest.mark.parametrize("doi", _CASES)
async def test_crossref_get_work_percent_encodes_doi_in_path(doi: str):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(404, request=request)

    client = cr.CrossrefClient(min_interval=0.0)
    client._client = httpx.AsyncClient(base_url=cr.BASE_URL, transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(httpx.HTTPStatusError):
            await client.get_work(doi)
    finally:
        await client.close()

    assert len(seen) == 1
    path = seen[0].split("?", 1)[0]
    encoded = encode_doi_path_segment(doi)
    assert path == f"/works/{encoded}"
    assert "#" not in path
    # A bare `?` would have truncated the path; encoded form uses %3F.
    assert path.endswith(encoded)


@pytest.mark.parametrize("doi", _CASES)
async def test_openalex_get_work_percent_encodes_doi_in_path(doi: str):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(404, request=request)

    client = oa.OpenAlexClient(min_interval=0.0)
    client._client = httpx.AsyncClient(base_url=oa.BASE_URL, transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(httpx.HTTPStatusError):
            await client.get_work(doi)
    finally:
        await client.close()

    assert len(seen) == 1
    path = seen[0].split("?", 1)[0]
    encoded = encode_doi_path_segment(doi)
    assert path == f"/works/https://doi.org/{encoded}"
    assert "#" not in path


@pytest.mark.parametrize("doi", _CASES)
async def test_semanticscholar_get_work_percent_encodes_doi_keeps_prefix(doi: str):
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(404, request=request)

    client = s2.SemanticScholarClient(api_key="k", min_interval=0.0)
    client._client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )
    try:
        with pytest.raises(httpx.HTTPStatusError):
            await client.get_work(doi)
    finally:
        await client.close()

    assert len(seen) == 1
    path = seen[0].split("?", 1)[0]
    # Bare DOI is normalised to DOI:… before the path is built; the prefix must survive.
    # base_url already includes /graph/v1, and raw_path reports the absolute path.
    encoded = encode_doi_path_segment(f"DOI:{doi}")
    assert path == f"/graph/v1/paper/{encoded}"
    assert "/paper/DOI:" in path
    assert "#" not in path


async def test_crossref_sici_doi_path_matches_preexisting_httpx_encoding():
    """Acceptance: SICI DOIs still produce the paths they do today.

    httpx already percent-encodes `<` and `>` in path segments (issue #24 Frequency
    table). Our helper leaves those characters literal so the wire form is unchanged.
    """
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(404, request=request)

    # Baseline: the path httpx produced before this fix (literal DOI in the template).
    baseline_client = httpx.AsyncClient(
        base_url=cr.BASE_URL, transport=httpx.MockTransport(handler)
    )
    try:
        await baseline_client.get(f"/works/{_SICI}")
    except httpx.HTTPStatusError:
        pass
    finally:
        await baseline_client.aclose()
    baseline = seen[0].split("?", 1)[0]
    seen.clear()

    client = cr.CrossrefClient(min_interval=0.0)
    client._client = httpx.AsyncClient(base_url=cr.BASE_URL, transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(httpx.HTTPStatusError):
            await client.get_work(_SICI)
    finally:
        await client.close()

    path = seen[0].split("?", 1)[0]
    assert path == baseline
    assert "(SICI)" in path
    assert "%3C" in path and "%3E" in path  # httpx still encodes the angle brackets
