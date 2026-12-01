# Claim-Content Retrieval Research Ledger

## 1. Which upstream responses already carry claim-bearing text?

- **Decision:** Crossref, OpenAlex, and PubMed are sufficient evidence of an
  ingestion defect; psychology-mcp currently drops content supplied upstream.
- **Status:** implemented; verified by live measurement.
- **Evidence:** Crossref DOI `10.1111/j.1545-5300.2004.00024.x` returned a JATS
  abstract; OpenAlex returned `abstract_inverted_index` for the same DOI and
  `content_urls` for OA records; PubMed PMID `15386956` returned an abstract.
- **Rationale:** The defect is not initially an upstream availability problem, so
  tests must begin at the connector mapping boundary.
- **Alternatives rejected:** Declaring the service metadata-only without first
  preserving already-present upstream fields; web-scraping publisher pages.
- **Acceptance test:** connector mapping tests require non-empty normalized text.

The initial crossref mapping was the defect: the upstream text already existed and was
discarded before the merger.

## 2. What is the search/full-record boundary?

- **Decision:** `search_works()` stays abstract-free in slim and full modes.
  `get_work()` is the abstract-bearing factual lookup.
- **Status:** implemented.
- **Evidence:** maintainer plan review; multi-hit context-cost requirement.
- **Rationale:** Search is triage. Returning many abstracts would erase the token
  benefit of the bounded search envelope and duplicate `get_work()`.
- **Alternatives rejected:** Abstracts on `slim=False`; an implicit content flag
  that changes payload size based on connector response.
- **Acceptance test:** FastMCP wire test asserts no `abstract` key on any search item.

## 3. How should callers distinguish text from an OA location?

- **Decision:** Use orthogonal values: `metadata_only`, `abstract_only`,
  `oa_location_only`, and `abstract_and_oa_location`.
- **Status:** implemented.
- **Evidence:** maintainer contract decision; OA status does not prove retrieved text.
- **Rationale:** An OA URL and an abstract are independent facts. A caller must not
  infer claim-bearing text from a location alone.
- **Alternatives rejected:** A single `"full_text"` state or using `oa_status` as a
  content proxy.
- **Acceptance test:** fixtures cover each state independently.

## 4. What is the primary full-text surface?

- **Decision:** `get_work_content(doi, format="text")` is primary; an MCP resource
  alias is optional after the tool works.
- **Status:** implemented.
- **Evidence:** maintainer plan review; downstream contract auditors rely on tool-call
  traces, and parameterized resource support varies by runtime.
- **Rationale:** A tool is easier to test, audit, version, and invoke consistently.
- **Alternatives rejected:** Parameterized resource as the only path; embedding full
  text into `get_work()`.
- **Acceptance test:** FastMCP tool registry and bounded content result tests.

## 5. Does FastMCP serialize optional fields as expected?

- **Decision:** Port biosciences-mcp's wrap-mode `OmitNoneModel`; ordinary model
  dumping is insufficient.
- **Status:** implemented.
- **Evidence:** An in-process `fastmcp.Client` call emitted optional entity fields as
  `null` despite the model documentation requiring omission.
- **Rationale:** FastMCP uses Pydantic-core serialization paths that can bypass
  `model_dump()`/`exclude_none` assumptions.
- **Alternatives rejected:** Relying on `model_dump(exclude_none=True)`; recursively
  deleting nulls in the gateway after serialization.
- **Acceptance test:** text and structured content wire tests contain no unexpected
  nulls.

## 6. How is full text authenticated and fetched safely?

- **Decision:** Load `OPENALEX_API_KEY` separately from the polite-pool contact email.
  Send it to OpenAlex metadata and `content.openalex.org`; use Europe PMC XML as the
  keyless PMCID fallback.
- **Status:** implemented and live-verified.
- **Evidence:** OpenAlex content returned 401 without a key and retrieved successfully
  with the configured key. PMCID `PMC1817752` retrieved from Europe PMC without an
  OpenAlex key.
- **Rationale:** `mailto` identifies the polite-pool client but does not authorize
  content downloads. A PMCID provides an independent OA XML route.
- **Alternatives rejected:** Treating a GROBID URL as keyless; forcing all consumers to
  configure an OpenAlex key; scraping publisher landing pages.
- **Acceptance test:** live authenticated OpenAlex content plus live keyless Europe PMC
  fallback; unit test for OpenAlex 401 → Europe PMC fallback.

## 7. What license and transport policy governs retrieval?

- **Decision:** Retrieve XML only for normalized permissive licenses `cc0`, `cc-by`,
  and `cc-by-sa`. Normalize source variations such as `cc by` to `cc-by`, but do not
  reinterpret NC/ND or unknown licenses as permissive.
- **Status:** implemented.
- **Evidence:** Europe PMC returned the live spelling `cc by`; the server must normalize
  representation without widening permission.
- **Rationale:** OA status and a downloadable URL are not a license. License and format
  must both be explicit before the server transfers content.
- **Alternatives rejected:** Trusting `oa_status`; accepting any URL returned by an index;
  granting `public-domain` without a recognized license.
- **Acceptance test:** live PMC retrieval, unit license matrix, and non-allowlisted
  license refusal.

## 8. Which bounded-content and URL controls are durable?

- **Decision:** Stream at most 2,000,000 response bytes, then cap normalized text at
  50,000 characters with a truncation receipt. Accept only allowlisted HTTPS hosts and
  expected paths, and explicitly disable redirects.
- **Status:** implemented.
- **Evidence:** FastMCP contract tests cover truncation; URL tests reject relative,
  non-HTTPS, and non-allowlisted hosts; the client sets
  `follow_redirects=False, max_redirects=3`.
- **Rationale:** A character cap after materialization does not bound transfer or memory;
  URL metadata from indexes is upstream-controlled input.
- **Alternatives rejected:** Post-hoc truncation only; unrestricted redirects; generic
  URL fetching.
- **Acceptance test:** streaming byte-limit, URL allowlist, and wire-contract tests.

## 9. Measured parser boundaries

- **Status:** implemented with bounded assumptions.
- Crossref boilerplate/empty abstract variants are rejected and allow fallback.
- Captured OpenAlex C1 records had four abstract indices and zero missing positions.
  Sparse-position tolerance remains a synthetic robustness contract because no real
  sparse upstream fixture was captured.
- Europe PMC PMCID queries use `PMCID:PMC…`, and live OA XML is covered by
  `10.1371/journal.pone.0000308` / `PMC1817752`.
- Markup normalization preserves spacing between inline/block text nodes.
- Markup normalization decodes entities exactly once so escaped comparison text is not
  reinterpreted as HTML/JATS.
- Optional Europe PMC metadata/JSON failures are nonfatal and never replace a valid
  OpenAlex location with an unlicensed location.
