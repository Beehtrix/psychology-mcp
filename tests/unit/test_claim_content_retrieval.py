"""Diagnostic coverage for claim-bearing literature content.

The captured APIs already return abstracts and, for some records, full-text URLs.
These strict xfails document where the current MCP envelope drops that content.
"""

import json
from pathlib import Path

import pytest

from psychology_mcp.clients import crossref as cr
from psychology_mcp.clients import openalex as oa
from psychology_mcp.merge import merge_works
from psychology_mcp.models.work import Work

pytestmark = pytest.mark.unit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _field(work: Work, name: str):
    return getattr(work, name)


def test_openalex_fixture_contains_claim_bearing_content():
    """A passing source-shape guard: the defect is not absence in the upstream fixture."""
    records = _load("openalex-C1.json")["results"]
    assert any(record.get("abstract_inverted_index") for record in records)
    assert any((record.get("content_urls") or {}).get("pdf") for record in records)


def test_crossref_jats_abstract_is_returned_as_plain_text():
    record = {
        "DOI": "10.1/abstract",
        "type": "journal-article",
        "abstract": (
            "<jats:p>First &amp; second sentences.<jats:italic>Emphasis</jats:italic></jats:p>"
        ),
    }

    assert _field(cr.to_work(record), "abstract") == "First & second sentences. Emphasis"


@pytest.mark.parametrize(
    "abstract",
    [
        "No abstract available.",
        "No abstract is available.",
        "No abstract is currently available.",
        "Abstract unavailable",
        "Abstract is not available.",
        "Abstract not provided.",
        "not available",
    ],
)
def test_crossref_boilerplate_abstract_is_not_claim_bearing_content(abstract):
    work = cr.to_work(
        {
            "DOI": "10.1/no-abstract",
            "type": "journal-article",
            "abstract": abstract,
        }
    )

    assert _field(work, "abstract") is None
    assert _field(work, "abstract_source") is None
    assert _field(work, "content_availability") == "metadata_only"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("cc by", "cc-by"),
        ("CC BY-SA", "cc-by-sa"),
        ("CC BY 4.0", "cc-by"),
        ("cc0", "cc0"),
        ("https://creativecommons.org/licenses/by", "cc-by"),
        ("https://creativecommons.org/licenses/by/", "cc-by"),
        ("https://creativecommons.org/licenses/by-sa/4.0", "cc-by-sa"),
        ("cc by-nc-nd", None),
        ("public-domain", None),
    ],
)
def test_retrievable_license_normalization(raw, expected):
    from psychology_mcp.servers.literature import _normalise_retrievable_license

    assert _normalise_retrievable_license(raw) == expected


def test_markup_preserves_escaped_angle_bracket_text():
    assert (
        _field(
            cr.to_work(
                {
                    "DOI": "10.1/angle",
                    "type": "journal-article",
                    "abstract": "<jats:p>IQ &lt;median score&gt; was 75.</jats:p>",
                }
            ),
            "abstract",
        )
        == "IQ <median score> was 75."
    )


def test_markup_unescapes_fully_escaped_jats_markup_only():
    work = cr.to_work(
        {
            "DOI": "10.1/escaped-jats",
            "type": "journal-article",
            "abstract": "&lt;jats:p&gt;Escaped JATS abstract.&lt;/jats:p&gt;",
        }
    )

    assert _field(work, "abstract") == "Escaped JATS abstract."


def test_openalex_inverted_abstract_and_full_text_url_are_returned():
    record = next(
        record
        for record in _load("openalex-C1.json")["results"]
        if record.get("abstract_inverted_index") and (record.get("content_urls") or {}).get("pdf")
    )

    work = oa.to_work(record)

    abstract = _field(work, "abstract")
    assert abstract
    assert "emotionally focused" in abstract.lower()
    assert _field(work, "full_text_url") == record["content_urls"]["grobid_xml"]
    assert _field(work, "full_text_format") == "xml"


def test_openalex_inverted_abstract_allows_sparse_positions():
    """A missing slot is spacing, not permission to reorder the supplied tokens."""
    work = oa.to_work(
        {
            "id": "https://openalex.org/W1",
            "ids": {"openalex": "https://openalex.org/W1", "doi": "https://doi.org/10.1/gap"},
            "doi": "https://doi.org/10.1/gap",
            "type": "article",
            "abstract_inverted_index": {"Sparse": [0], "text": [2], "survives": [3]},
            "primary_location": {"source": {"type": "journal"}},
        }
    )

    assert _field(work, "abstract") == "Sparse text survives"


def test_openalex_rejects_conflicting_inverted_index_positions():
    work = oa.to_work(
        {
            "type": "article",
            "abstract_inverted_index": {"alpha": [0], "beta": [0]},
            "primary_location": {"source": {"type": "journal"}},
        }
    )

    assert _field(work, "abstract") is None
    assert _field(work, "content_availability") == "metadata_only"


def test_openalex_does_not_treat_closed_content_as_an_oa_location():
    work = oa.to_work(
        {
            "type": "article",
            "primary_location": {"source": {"type": "journal"}},
            "open_access": {"is_oa": False, "oa_status": "closed"},
            "content_urls": {"grobid_xml": "https://content.openalex.org/closed.xml"},
        }
    )

    assert _field(work, "full_text_url") is None
    assert _field(work, "content_availability") == "metadata_only"


def test_missing_openalex_content_is_explicitly_absent():
    record = {
        "id": "https://openalex.org/W1",
        "ids": {"openalex": "https://openalex.org/W1", "doi": "https://doi.org/10.1/no-content"},
        "doi": "https://doi.org/10.1/no-content",
        "type": "article",
        "abstract_inverted_index": None,
        "content_urls": None,
        "primary_location": {"source": {"type": "journal"}},
    }

    work = oa.to_work(record)

    assert _field(work, "abstract") is None
    assert _field(work, "full_text_url") is None
    assert _field(work, "content_availability") == "metadata_only"


def test_merge_preserves_claim_bearing_content_from_either_source():
    crossref = Work.model_validate(
        {
            "cross_references": cr.CrossReferences(doi="10.1/content"),
            "abstract": "Crossref's claim-bearing abstract.",
        }
    )
    openalex = Work.model_validate(
        {
            "cross_references": oa.CrossReferences(doi="10.1/content", openalex_id="W1"),
            "abstract": "OpenAlex's duplicate abstract.",
            "full_text_url": "https://example.test/open-access.pdf",
        }
    )

    merged = merge_works(crossref, openalex).work

    assert _field(merged, "abstract") == "Crossref's claim-bearing abstract."
    assert _field(merged, "full_text_url") == "https://example.test/open-access.pdf"
