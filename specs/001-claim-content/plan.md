# Claim-Content Implementation Plan

1. Add failing connector, merge, and FastMCP wire tests.
2. Introduce the content domain model and null-free entity serializer.
3. Parse Crossref and OpenAlex content, then merge deterministically.
4. Add PubMed/Europe PMC fallback according to measured Phase-0 evidence.
5. Add `get_work_content(doi, format="text")`; evaluate an optional resource alias.
6. Add opt-in upstream and deployed contract tests.
7. Update tool documentation and validate unit, contract, integration, lint, typing,
   and FastMCP inspection locally.
