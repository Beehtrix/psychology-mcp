# Claim-Bearing Literature Content

## Outcome

Psychology-mcp must return normalized, provenance-bearing abstracts and provide a
bounded path to lawfully accessible open full text without bloating literature
search results.

## Acceptance criteria

1. `search_works()` never returns an abstract or full article, in slim or full mode.
2. `get_work(doi)` returns a normalized abstract when supported upstream content
   exists, plus its source.
3. `get_work(doi)` uses orthogonal content availability states:
   `metadata_only`, `abstract_only`, `oa_location_only`, or
   `abstract_and_oa_location`.
4. Crossref boilerplate abstracts are treated as absent and allow fallback.
5. OpenAlex inverted abstracts reconstruct deterministically, with a documented
   sparse-position policy.
6. `get_work_content(doi, format="text")` is the primary bounded full-text tool.
7. Full text is retrieved only from an explicitly available OA/source-permitted
   location; absence and access failure are visible.
8. Actual FastMCP client payloads omit absent entity-model fields rather than
   emitting unexpected `null`.
9. No production API, connector, or repository write is required for unit tests.

## Non-goals

- Paywall circumvention or credentialed publisher scraping.
- Full text in search or `get_work` metadata responses.
- Resource templates as the sole runtime full-text route.
- Changes to classification, retraction, ranking, or adaptive rate behavior.
