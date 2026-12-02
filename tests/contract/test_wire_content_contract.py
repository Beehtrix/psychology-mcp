"""FastMCP wire contracts for literature claim-bearing content."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastmcp import Client
from mcp.types import TextContent

from psychology_mcp.clients.europepmc import EuropePMCContent
from psychology_mcp.servers import literature

pytestmark = [pytest.mark.unit, pytest.mark.contract]

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _wire(
    crossref_payload: dict,
    openalex_payload: dict,
    *,
    full_text: str | None = None,
) -> None:
    literature._crossref = None
    literature._openalex = None
    crossref = literature.get_crossref()
    openalex = literature.get_openalex()
    crossref._client = httpx.AsyncClient(
        base_url=crossref.base_url,
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=crossref_payload)),
    )
    openalex._client = httpx.AsyncClient(
        base_url=openalex.base_url,
        transport=httpx.MockTransport(
            lambda request: (
                httpx.Response(200, text=full_text)
                if request.url.host == "content.openalex.org" and full_text is not None
                else httpx.Response(200, json=openalex_payload)
            )
        ),
    )
    crossref.gate._min_interval = 0.0
    openalex.gate._min_interval = 0.0


async def _call(tool: str, arguments: dict) -> dict:
    async with Client(literature.mcp) as client:
        result = await client.call_tool(tool, arguments, raise_on_error=False)
    assert result.content
    block = result.content[0]
    assert isinstance(block, TextContent)
    return json.loads(block.text)


def _find_nulls(value, path: str = "$") -> list[str]:
    found = []
    if isinstance(value, dict):
        for key, nested in value.items():
            here = f"{path}.{key}"
            if nested is None:
                found.append(here)
            else:
                found.extend(_find_nulls(nested, here))
    elif isinstance(value, list):
        for index, nested in enumerate(value):
            found.extend(_find_nulls(nested, f"{path}[{index}]"))
    return found


@pytest.fixture(autouse=True)
async def _reset_singletons():
    yield
    if literature._crossref is not None:
        await literature._crossref.close()
    if literature._openalex is not None:
        await literature._openalex.close()
    literature._crossref = None
    literature._openalex = None


async def test_get_work_exposes_claim_bearing_abstract_on_the_wire():
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    crossref_item = {**crossref_item, "abstract": "<jats:p>Claim-bearing abstract.</jats:p>"}
    openalex_record = _load("openalex-C1.json")["results"][0]
    _wire({"message": crossref_item}, openalex_record)

    payload = await _call("get_work", {"doi": crossref_item["DOI"]})

    assert payload["abstract"] == "Claim-bearing abstract."
    assert payload["abstract_source"] == "crossref"
    assert payload["content_availability"] in {
        "abstract_only",
        "abstract_and_oa_location",
    }


async def test_search_works_never_exposes_abstracts():
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    crossref_item = {
        **crossref_item,
        "abstract": "<jats:p>Abstract must remain off the search surface.</jats:p>",
    }
    openalex_record = _load("openalex-C1.json")["results"][0]
    _wire(
        {"message": {"items": [crossref_item], "total-results": 1}},
        {"meta": {"count": 1}, "results": [openalex_record]},
    )

    for slim in (False, True):
        payload = await _call("search_works", {"query": "eft", "slim": slim})
        assert all("abstract" not in item for item in payload["items"])


async def test_content_tool_is_registered_and_bounded():
    doi = _load("crossref-C1.json")["message"]["items"][0]["DOI"]
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    full_text_url = "https://content.openalex.org/works/W1.grobid-xml"
    openalex_record = {
        "id": "https://openalex.org/W1",
        "ids": {
            "openalex": "https://openalex.org/W1",
            "doi": f"https://doi.org/{doi}",
        },
        "doi": f"https://doi.org/{doi}",
        "type": "article",
        "is_retracted": False,
        "primary_location": {"source": {"type": "journal"}},
        "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {"is_oa": True, "license": "cc-by"},
        "content_urls": {"grobid_xml": full_text_url},
    }
    _wire(
        {"message": crossref_item},
        openalex_record,
        full_text="<TEI><text><body><p>Claim-bearing OA article text.</p></body></text></TEI>",
    )

    async with Client(literature.mcp) as client:
        tools = await client.list_tools()

    assert any(tool.name == "get_work_content" for tool in tools)
    result = await _call("get_work_content", {"doi": doi, "format": "text"})
    assert result["content"]
    assert result["source_url"]
    assert result["format"] == "text"
    assert isinstance(result["truncated"], bool)


@pytest.mark.parametrize("license_value", [None, "all-rights-reserved", "cc-by-nc-nd"])
async def test_content_tool_refuses_unpermitted_licenses(license_value):
    doi = _load("crossref-C1.json")["message"]["items"][0]["DOI"]
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    openalex_record = {
        "id": "https://openalex.org/W1",
        "ids": {
            "openalex": "https://openalex.org/W1",
            "doi": f"https://doi.org/{doi}",
        },
        "doi": f"https://doi.org/{doi}",
        "type": "article",
        "is_retracted": False,
        "primary_location": {"source": {"type": "journal"}},
        "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {"is_oa": True, "license": license_value},
        "content_urls": {"grobid_xml": "https://content.openalex.org/works/W1.grobid-xml"},
    }
    _wire(
        {"message": crossref_item},
        openalex_record,
        full_text="<TEI><text><body><p>Must not be returned.</p></body></text></TEI>",
    )

    payload = await _call("get_work_content", {"doi": doi, "format": "text"})

    assert payload["success"] is False
    assert payload["error"]["code"] == "CONTENT_UNAVAILABLE"
    assert payload["error"]["source"] == "openalex"
    assert payload["error"]["source_url"]


async def test_content_tool_reports_oversized_stream_as_unavailable(monkeypatch):
    doi = _load("crossref-C1.json")["message"]["items"][0]["DOI"]
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    openalex_record = {
        "id": "https://openalex.org/W1",
        "ids": {
            "openalex": "https://openalex.org/W1",
            "doi": f"https://doi.org/{doi}",
        },
        "doi": f"https://doi.org/{doi}",
        "type": "article",
        "is_retracted": False,
        "primary_location": {"source": {"type": "journal"}},
        "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {"is_oa": True, "license": "cc-by"},
        "content_urls": {"grobid_xml": "https://content.openalex.org/works/W1.grobid-xml"},
    }
    _wire({"message": crossref_item}, openalex_record)
    assert literature._openalex is not None
    literature._openalex._api_key = "oa-test"

    async def oversized(_url):
        raise ValueError("response exceeded 2000000 bytes")

    monkeypatch.setattr(literature._openalex, "get_content_text", oversized)

    payload = await _call("get_work_content", {"doi": doi, "format": "text"})

    assert payload["error"]["code"] == "CONTENT_UNAVAILABLE"
    assert payload["error"]["source"] == "openalex"
    assert "ValueError" in payload["error"]["message"]


async def test_content_tool_never_serializes_openalex_api_key(monkeypatch):
    doi = _load("crossref-C1.json")["message"]["items"][0]["DOI"]
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    openalex_record = {
        "id": "https://openalex.org/W1",
        "ids": {
            "openalex": "https://openalex.org/W1",
            "doi": f"https://doi.org/{doi}",
        },
        "doi": f"https://doi.org/{doi}",
        "type": "article",
        "is_retracted": False,
        "primary_location": {"source": {"type": "journal"}},
        "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {"is_oa": True, "license": "cc-by"},
        "content_urls": {"grobid_xml": "https://content.openalex.org/works/W1.grobid-xml"},
    }
    _wire({"message": crossref_item}, openalex_record)
    assert literature._openalex is not None
    literature._openalex._api_key = "SECRET-KEY-123"
    literature._openalex._client = httpx.AsyncClient(
        base_url=literature._openalex.base_url,
        transport=httpx.MockTransport(
            lambda request: (
                httpx.Response(403)
                if request.url.host == "content.openalex.org"
                else httpx.Response(200, json=openalex_record)
            )
        ),
    )

    payload = await _call("get_work_content", {"doi": doi, "format": "text"})

    assert payload["error"]["code"] == "CONTENT_UNAVAILABLE"
    assert "SECRET-KEY-123" not in str(payload)
    assert "403" in payload["error"]["message"]


async def test_content_tool_reports_truncation_without_overflowing():
    doi = _load("crossref-C1.json")["message"]["items"][0]["DOI"]
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    long_text = "x" * (literature.MAX_FULL_TEXT_CHARS + 100)
    openalex_record = {
        "id": "https://openalex.org/W1",
        "ids": {
            "openalex": "https://openalex.org/W1",
            "doi": f"https://doi.org/{doi}",
        },
        "doi": f"https://doi.org/{doi}",
        "type": "article",
        "is_retracted": False,
        "primary_location": {"source": {"type": "journal"}},
        "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {"is_oa": True, "license": "cc-by"},
        "content_urls": {"grobid_xml": "https://content.openalex.org/works/W1.grobid-xml"},
    }
    _wire(
        {"message": crossref_item},
        openalex_record,
        full_text=f"<TEI><text><body><p>{long_text}</p></body></text></TEI>",
    )

    payload = await _call("get_work_content", {"doi": doi, "format": "text"})

    assert payload["truncated"] is True
    assert len(payload["content"]) == literature.MAX_FULL_TEXT_CHARS
    assert payload["original_char_count"] > literature.MAX_FULL_TEXT_CHARS


async def test_entity_models_emit_no_nulls_on_the_mcp_wire():
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    openalex_record = _load("openalex-C1.json")["results"][0]
    _wire({"message": crossref_item}, openalex_record)

    payload = await _call("get_work", {"doi": crossref_item["DOI"]})

    assert not _find_nulls(payload), payload


async def test_openalex_401_falls_back_to_europe_pmc_xml(monkeypatch):
    doi = _load("crossref-C1.json")["message"]["items"][0]["DOI"]
    crossref_item = _load("crossref-C1.json")["message"]["items"][0]
    openalex_url = "https://content.openalex.org/works/W1.grobid-xml"
    openalex_record = {
        "id": "https://openalex.org/W1",
        "ids": {
            "openalex": "https://openalex.org/W1",
            "doi": f"https://doi.org/{doi}",
            "pmcid": "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC123/",
        },
        "doi": f"https://doi.org/{doi}",
        "type": "article",
        "is_retracted": False,
        "primary_location": {"source": {"type": "journal"}},
        "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {"is_oa": True, "license": "cc-by"},
        "content_urls": {"grobid_xml": openalex_url},
    }
    _wire({"message": crossref_item}, openalex_record)
    assert literature._openalex is not None
    literature._openalex._api_key = "oa-test"
    literature._openalex._client = httpx.AsyncClient(
        base_url=literature._openalex.base_url,
        transport=httpx.MockTransport(
            lambda request: (
                httpx.Response(401, json={"error": "key rejected"})
                if request.url.host == "content.openalex.org"
                else httpx.Response(200, json=openalex_record)
            )
        ),
    )

    class StubEuropePMC:
        async def get_content(self, *, pmid, pmcid):
            assert pmcid == "PMC123"
            return EuropePMCContent(
                abstract=None,
                full_text_url=(
                    "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC123/fullTextXML"
                ),
                license="cc-by",
            )

        async def get_full_text_xml(self, url):
            assert url.endswith("/PMC123/fullTextXML")
            return "<article><body>Europe PMC fallback text.</body></article>"

    monkeypatch.setattr(literature, "get_europepmc", lambda: StubEuropePMC())

    payload = await _call("get_work_content", {"doi": doi, "format": "text"})

    assert payload["source"] == "europepmc"
    assert payload["source_url"].endswith("/PMC123/fullTextXML")
    assert payload["content"] == "Europe PMC fallback text."
