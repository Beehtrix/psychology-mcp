"""Opt-in live contracts for claim-bearing literature retrieval."""

from __future__ import annotations

import json
import os

import pytest
from fastmcp import Client
from mcp.types import TextContent

from psychology_mcp.clients.crossref import CrossrefClient
from psychology_mcp.clients.europepmc import EuropePMCClient
from psychology_mcp.clients.openalex import OpenAlexClient
from psychology_mcp.clients.pubmed import PubMedClient
from psychology_mcp.models import ContentAvailability, ContentSource, FullTextFormat
from psychology_mcp.servers import literature

pytestmark = pytest.mark.integration

DRIVER_DOI = "10.1111/j.1545-5300.2004.00024.x"
DRIVER_PMID = "15386956"
OA_DOI = "10.4102/jan.v1i1.3"
PMCID_OA_DOI = "10.1371/journal.pone.0000308"
CONTACT = os.environ.get("PSYCHOLOGY_MCP_CONTACT_EMAIL", "")


@pytest.mark.crossref
async def test_crossref_live_doi_has_normalized_abstract():
    client = CrossrefClient(contact_email=CONTACT, min_interval=0.0)
    try:
        work = await client.get_work(DRIVER_DOI)
    finally:
        await client.close()

    assert work.abstract and len(work.abstract) > 100
    assert work.abstract_source is ContentSource.CROSSREF
    assert work.content_availability is ContentAvailability.ABSTRACT_ONLY
    assert "<jats:" not in work.abstract


@pytest.mark.openalex
async def test_openalex_live_doi_has_reconstructed_abstract():
    client = OpenAlexClient(contact_email=CONTACT, min_interval=0.0)
    try:
        work = await client.get_work(DRIVER_DOI)
    finally:
        await client.close()

    assert work.abstract and "daily moments" in work.abstract.lower()
    assert work.abstract_source is ContentSource.OPENALEX


@pytest.mark.openalex
async def test_openalex_live_gold_work_exposes_oa_location():
    client = OpenAlexClient(contact_email=CONTACT, min_interval=0.0)
    try:
        work = await client.get_work(OA_DOI)
    finally:
        await client.close()

    assert work.full_text_url
    assert work.full_text_format in {FullTextFormat.XML, FullTextFormat.PDF}
    assert work.content_availability in {
        ContentAvailability.OA_LOCATION_ONLY,
        ContentAvailability.ABSTRACT_AND_OA_LOCATION,
    }


@pytest.mark.pubmed
async def test_pubmed_live_pmid_has_abstract():
    client = PubMedClient(min_interval=0.0)
    try:
        abstract = await client.get_abstract(DRIVER_PMID)
    finally:
        await client.close()

    assert abstract and "newlywed couples" in abstract.lower()


@pytest.mark.europepmc
async def test_europe_pmc_live_pmid_resolves_content_metadata():
    client = EuropePMCClient(min_interval=0.0)
    try:
        content = await client.get_content(pmid=DRIVER_PMID)
    finally:
        await client.close()

    assert content.abstract and "newlywed couples" in content.abstract.lower()


@pytest.mark.openalex
async def test_gateway_live_returns_abstract_and_bounded_full_text(monkeypatch):
    monkeypatch.setattr(literature, "_pubmed", None)
    monkeypatch.setattr(literature, "_europepmc", None)
    try:
        async with Client(literature.mcp) as client:
            work_result = await client.call_tool("get_work", {"doi": DRIVER_DOI})
            content_result = await client.call_tool(
                "get_work_content", {"doi": OA_DOI, "format": "text"}
            )
    finally:
        if literature._crossref is not None:
            await literature._crossref.close()
        if literature._openalex is not None:
            await literature._openalex.close()
        if literature._pubmed is not None:
            await literature._pubmed.close()
        if literature._europepmc is not None:
            await literature._europepmc.close()

    payloads = []
    for result in (work_result, content_result):
        assert result.content
        block = result.content[0]
        assert isinstance(block, TextContent)
        payloads.append(json.loads(block.text))
    assert payloads[0]["abstract"]
    assert payloads[1]["original_char_count"] > 0


@pytest.mark.europepmc
async def test_gateway_live_europe_pmc_space_license_retrieves(monkeypatch):
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    monkeypatch.setattr(literature, "_openalex", None)
    try:
        async with Client(literature.mcp) as client:
            content_result = await client.call_tool(
                "get_work_content", {"doi": PMCID_OA_DOI, "format": "text"}
            )
    finally:
        if literature._crossref is not None:
            await literature._crossref.close()
        if literature._openalex is not None:
            await literature._openalex.close()
        if literature._europepmc is not None:
            await literature._europepmc.close()
    assert content_result.content
    block = content_result.content[0]
    assert isinstance(block, TextContent)
    payload = json.loads(block.text)
    assert payload["source"] == "europepmc"
    assert payload["license"] == "cc-by"
    assert payload["original_char_count"] > 0
