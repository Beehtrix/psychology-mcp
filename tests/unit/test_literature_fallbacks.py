"""Unit contracts for PubMed and Europe PMC content fallback."""

from __future__ import annotations

import json

import httpx
import pytest

from psychology_mcp.clients.europepmc import EuropePMCClient, EuropePMCContent
from psychology_mcp.clients.pubmed import PubMedClient, parse_abstract_xml
from psychology_mcp.models import (
    ContentAvailability,
    ContentSource,
    CrossReferences,
    FullTextFormat,
    Work,
)
from psychology_mcp.servers import literature

pytestmark = pytest.mark.unit


def test_pubmed_parser_preserves_labelled_abstract_sections():
    abstract = parse_abstract_xml(
        """<PubmedArticleSet><Abstract>
        <AbstractText Label="BACKGROUND">Background text.</AbstractText>
        <AbstractText Label="RESULTS">Results text.</AbstractText>
        </Abstract></PubmedArticleSet>"""
    )

    assert abstract == "BACKGROUND: Background text. RESULTS: Results text."


def test_pubmed_parser_does_not_reinterpret_plain_xml_text_as_markup():
    abstract = parse_abstract_xml(
        """<PubmedArticleSet><Abstract><AbstractText>
        Children with IQ &lt;median and adults with IQ &gt;110 both improved.
        </AbstractText></Abstract></PubmedArticleSet>"""
    )

    assert abstract == "Children with IQ <median and adults with IQ >110 both improved."


async def test_pubmed_client_fetches_one_pmid():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(
            200,
            text=(
                "<PubmedArticleSet><Abstract><AbstractText>"
                "Claim-bearing PubMed abstract."
                "</AbstractText></Abstract></PubmedArticleSet>"
            ),
        )

    client = PubMedClient(min_interval=0.0)
    client._client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )

    assert await client.get_abstract("15386956") == "Claim-bearing PubMed abstract."
    assert seen == {"db": "pubmed", "id": "15386956", "retmode": "xml"}
    await client.close()


async def test_europe_pmc_maps_abstract_and_oa_location():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "resultList": {
                    "result": [
                        {
                            "pmcid": "PMC123",
                            "abstractText": "<p>Europe PMC abstract.</p>",
                            "isOpenAccess": "Y",
                            "license": "cc-by",
                        }
                    ]
                }
            },
        )

    client = EuropePMCClient(min_interval=0.0)
    client._client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )

    content = await client.get_content(pmcid="PMC123")

    assert content.abstract == "Europe PMC abstract."
    assert content.full_text_url and content.full_text_url.endswith("/PMC123/fullTextXML")
    assert content.license == "cc-by"
    assert seen["query"] == "PMCID:PMC123"
    await client.close()


async def test_europe_pmc_pmid_query_is_source_scoped_and_identity_checked():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "resultList": {
                    "result": [
                        {
                            "pmid": "999",
                            "source": "MED",
                            "abstractText": "Wrong record.",
                        }
                    ]
                }
            },
        )

    client = EuropePMCClient(min_interval=0.0)
    client._client = httpx.AsyncClient(
        base_url=client.base_url, transport=httpx.MockTransport(handler)
    )

    content = await client.get_content(pmid="15386956")

    assert seen["query"] == "EXT_ID:15386956 AND SRC:MED"
    assert content.abstract is None
    await client.close()


@pytest.mark.parametrize(
    "error",
    [
        json.JSONDecodeError("maintenance page", "<html>", 0),
        AttributeError("payload is not an object"),
        TypeError("result list is malformed"),
    ],
)
async def test_gateway_europe_pmc_parse_failures_are_nonfatal(monkeypatch, error):
    class EmptyPubMed:
        async def get_abstract(self, pmid):
            return None

    class BrokenEuropePMC:
        async def get_content(self, *, pmid, pmcid):
            raise error

    work = Work(cross_references=CrossReferences(doi="10.1/pmid", pmid="15386956"))
    monkeypatch.setattr(literature, "get_pubmed", lambda: EmptyPubMed())
    monkeypatch.setattr(literature, "get_europepmc", lambda: BrokenEuropePMC())

    enriched = await literature._enrich_content(work)

    assert enriched.abstract is None
    assert enriched.content_availability is ContentAvailability.METADATA_ONLY


async def test_gateway_pubmed_fallback_sets_abstract_provenance(monkeypatch):
    class StubPubMed:
        async def get_abstract(self, pmid):
            assert pmid == "15386956"
            return "Fallback abstract from PubMed."

    work = Work(cross_references=CrossReferences(doi="10.1/fallback", pmid="15386956"))
    monkeypatch.setattr(literature, "get_pubmed", lambda: StubPubMed())

    enriched = await literature._enrich_content(work)

    assert enriched.abstract == "Fallback abstract from PubMed."
    assert enriched.abstract_source is ContentSource.PUBMED
    assert enriched.content_availability is ContentAvailability.ABSTRACT_ONLY


async def test_gateway_europe_pmc_fallback_sets_location_provenance(monkeypatch):
    class StubEuropePMC:
        async def get_content(self, *, pmid, pmcid):
            assert pmid is None and pmcid == "PMC123"
            return EuropePMCContent(
                abstract=None,
                full_text_url=(
                    "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC123/fullTextXML"
                ),
                license="cc-by",
            )

    work = Work(cross_references=CrossReferences(doi="10.1/pmc", pmcid="PMC123"))
    monkeypatch.setattr(literature, "get_europepmc", lambda: StubEuropePMC())

    enriched = await literature._enrich_content(work)

    assert enriched.full_text_source is ContentSource.EUROPE_PMC
    assert enriched.full_text_format is FullTextFormat.XML
    assert enriched.content_availability is ContentAvailability.OA_LOCATION_ONLY


async def test_gateway_europe_pmc_replaces_non_xml_openalex_location(monkeypatch):
    class StubEuropePMC:
        async def get_content(self, *, pmid, pmcid):
            return EuropePMCContent(
                abstract=None,
                full_text_url=(
                    "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC123/fullTextXML"
                ),
                license="cc-by",
            )

    work = Work(
        cross_references=CrossReferences(doi="10.1/pmc", pmcid="PMC123"),
        full_text_url="https://example.test/article.pdf",
        full_text_format=FullTextFormat.PDF,
        full_text_license="cc-by",
        full_text_source=ContentSource.OPENALEX,
        content_availability=ContentAvailability.OA_LOCATION_ONLY,
    )
    monkeypatch.setattr(literature, "get_europepmc", lambda: StubEuropePMC())

    enriched = await literature._enrich_content(work)

    assert enriched.full_text_source is ContentSource.EUROPE_PMC
    assert enriched.full_text_format is FullTextFormat.XML


async def test_gateway_europe_pmc_does_not_replace_location_without_license(monkeypatch):
    class StubEuropePMC:
        async def get_content(self, *, pmid, pmcid):
            return EuropePMCContent(
                abstract=None,
                full_text_url=(
                    "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC123/fullTextXML"
                ),
                license=None,
            )

    work = Work(
        cross_references=CrossReferences(doi="10.1/pmc", pmcid="PMC123"),
        full_text_url="https://content.openalex.org/works/W1.grobid-xml",
        full_text_format=FullTextFormat.XML,
        full_text_license="cc-by",
        full_text_source=ContentSource.OPENALEX,
        content_availability=ContentAvailability.OA_LOCATION_ONLY,
    )
    monkeypatch.setattr(
        literature, "get_openalex", lambda: type("OA", (), {"is_content_configured": False})()
    )
    monkeypatch.setattr(literature, "get_europepmc", lambda: StubEuropePMC())

    enriched = await literature._enrich_content(work)

    assert enriched.full_text_source is ContentSource.OPENALEX
    assert enriched.full_text_url == work.full_text_url
    assert enriched.full_text_license == "cc-by"
