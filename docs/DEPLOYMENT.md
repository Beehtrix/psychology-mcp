# Deploying the gateway (AGE-586)

> **PRODUCTION — LIVE and VERIFIED 2026-08-16**
>
> ```
> https://psychology-mcp.fastmcp.app/mcp
> ```
>
> Unauthenticated. Verified over the MCP wire protocol, not in-process: `initialize`,
> `tools/list`, both tools, and the strict-tool guard. **Semantic Scholar is configured and
> working in production** — see "Verified in production" below. This is the URL AGE-587
> binds into `psychology-research/.mcp.json`.

The platform is **Prefect Horizon** (`horizon.prefect.io`) — what the ticket calls "FastMCP
Cloud". Built by the FastMCP team at Prefect; free personal tier. Deployed servers land at
`https://<server-name>.fastmcp.app/mcp`, which is why the old name persists in URLs.

**Setup is a one-time web step; after that it is automatic.** Horizon monitors the repo and
**redeploys on every push to `main`**. There is no `fastmcp deploy` CLI command — the CLI
ships `dev`, `inspect`, `install`, `project prepare`, `run`, `tasks`, `version`.

## The one-time setup

1. Sign in at [horizon.prefect.io](https://horizon.prefect.io) with GitHub and grant access
   to the `open-biosciences` org. **Private repos are supported** — no extra step.
2. Select `open-biosciences/psychology-mcp`.
3. Fill four fields:

   | Field | Value |
   |---|---|
   | **Server name** | `psychology-mcp` — this determines the URL |
   | **Description** | Scholarly literature retrieval for psychology, behavioural and social science |
   | **Entrypoint** | `src/psychology_mcp/servers/gateway.py:mcp` |
   | **Authentication** | OAuth toggle — **currently OFF**. See "The authentication decision" below; this is no longer the free choice it was when the gateway was keyless |

4. Set **both** `PSYCHOLOGY_MCP_CONTACT_EMAIL` and `S2_API_KEY` — see Environment variables
   below. Both are set in the live deployment as of 2026-08-16.
5. Deploy. Typically under 60 seconds. Record the URL for AGE-587.

Dependencies are auto-detected from `pyproject.toml` — nothing to configure there.

## Dependencies: `pyproject.toml`, and no `requirements.txt`

Horizon auto-detects dependencies from **either** `requirements.txt` **or**
`pyproject.toml`. This repo needs no `requirements.txt`, and the evidence is a working
deployment rather than a reading of the docs:

| Server | `pyproject.toml` | `requirements.txt` | Layout | Deployed |
|---|---|---|---|---|
| `biosciences-mcp` | ✅ hatchling, `packages = ["src/biosciences_mcp"]` | **none** | src-layout package, **absolute imports** | ✅ |
| `biosciences-mcp-edge` | ✅ | **none** | same | ✅ |
| **`psychology-mcp`** | ✅ hatchling, `packages = ["src/psychology_mcp"]` | none | src-layout package, absolute imports | pending |

**This settles the one real packaging risk.** `servers/gateway.py` does
`from psychology_mcp.servers.literature import ...` — an absolute import that only resolves
if the *package itself* is installed, not merely its dependencies. `biosciences-mcp` has
exactly that shape and deploys, so `environment.project = "."` plus a hatchling
`[project]` is sufficient.

## Environment variables — the complete inventory

`.env.example` is the canonical list. **Two variables exist, and both are now set
locally** — `.env` is present and gitignored. Neither is set in Horizon yet; that is the
one-time UI step above.

*(Superseded 2026-08-16, AGE-590. An earlier revision said "neither is set anywhere today —
there is no `.env` in this repo". That was true when written and false by the time it
merged.)*

| Variable | Needed for this deployment? | Current state | Notes |
|---|---|---|---|
| `PSYCHOLOGY_MCP_CONTACT_EMAIL` | **Yes — set it in the Horizon UI** | **unset**; no `.env` exists | Puts requests in the Crossref and OpenAlex **polite pools**. Not a secret: it is transmitted in the `User-Agent` on every request |
| `S2_API_KEY` | **Yes — set it in the Horizon UI** | set locally in `.env` | Semantic Scholar is **committed Tier 1**, not optional: `DECISION.md` §1 records it as *"wrap — condition discharged"*, key issued 2026-08-15, frozen benchmark re-run **authenticated**, **5 hit / 4 partial / 1 miss — second only to Crossref**. `SemanticScholarClient` shipped in AGE-588 and is live-verified as of 2026-08-16, so the gateway reads this variable now. **It is a real secret** — unlike the contact address, it must never be committed |

**Tier 0 — Crossref and OpenAlex — is entirely keyless**, which is why the gateway serves
correctly with nothing configured, and why `search_works` degrades rather than fails when
Semantic Scholar is unconfigured. That is a graceful-degradation property, **not** an
argument for deploying without the key: Semantic Scholar is the only credentialed connector
on the roster, it is committed, and it shipped. **This server holds a real secret today.**

### Semantic Scholar — what the record already establishes

The validation is done; only the client is missing. Three constraints carry into the build
and the deployment:

- **Rate: 1 req/s CUMULATIVE across all endpoints.** MEASURED tighter than nominal — 1.3s
  spacing still drew a 429, so **2.5s is the observed-safe interval** for sustained
  sequential use. This is far tighter than Crossref's or OpenAlex's and needs its own
  starting posture.
- **Attribution is a hard licence obligation**, not a courtesy: published material using S2
  results must credit Semantic Scholar or cite "The Semantic Scholar Open Data Platform".
  It is already in the constitution's Required Patterns, and it **propagates to every
  downstream consumer of a grounded claim**.
- **The unauthenticated tier is unusable** — zero of twelve benchmark queries completed
  across three observation windows spanning ~1.5h. There is no keyless fallback; without
  the key the connector simply does not function.

It is also the connector that makes constitution II's multi-prefix carve-out real —
`CorpusId:`, `PMID:`, `ARXIV:` — and the only route to the DOI-less records the envelope's
`index-asserted` basis exists for.

### Local setup, before running the live suite

```bash
cp .env.example .env          # gitignored
# set PSYCHOLOGY_MCP_CONTACT_EMAIL to a real contact address
export PSYCHOLOGY_MCP_CONTACT_EMAIL="you@example.com"
uv run pytest -m integration --run-integration -q
```

The integration suite **skips with an explicit message** when the variable is unset. That
guard exists because of a real failure: the live suite previously ran green while the
variable was unset, which meant the gateway-path tests measured the **anonymous** pool
while being reported as the deployment's behaviour. A keyless API makes that failure
silent — both pools work, so nothing errors.

### Why the address is not in `fastmcp.json`

An earlier revision of this file put it in `deployment.env`. It has been removed, for three
reasons:

1. **Not the house pattern.** `biosciences-mcp` is deployed and needs four variables
   (`BIOGRID_API_KEY`, `NCBI_API_KEY`, `BIOSCIENCES_API_KEY`, `FASTMCP_CLOUD_ENDPOINT`);
   its `fastmcp.json` declares **zero** `env` entries, as does `biosciences-mcp-edge`'s.
   The platform, not the repo, is where variables live.
2. **Not confirmed to be read by Horizon.** It works for `fastmcp run` locally; Horizon's
   deployment page documents four UI fields and does not mention `fastmcp.json`.
3. **It is a personal address in a repo that may go public.** Committing it buys nothing
   the UI step doesn't already cover.

`fastmcp.json` is committed, so **no secret ever belongs in it.**

### Failure mode if the variable is missed

Graceful, not fatal. The gateway still serves; it drops to the anonymous pool, where
Crossref documents a lower, unspecified limit. Reduced throughput, not an outage — so this
is not a launch blocker, but it *is* a silent one, which is why the local guard exists.

## The authentication decision

**The gateway was first deployed with OAuth ON**, which returned `401 Bearer token required`
on every call with a full RFC 9728 / OAuth 2.0 discovery surface (PKCE `S256`, dynamic client
registration). It was turned off, and the tool surface verified immediately afterwards.

Recorded because the tradeoff CHANGED and the earlier guidance in this file is now stale:

- **When first written, the gateway was keyless.** "Off is fine — Tier 0 serves public
  bibliographic metadata" was correct: there was nothing to protect and no cost to abuse.
- **It is not keyless now.** The server holds `S2_API_KEY`, and Semantic Scholar is
  **1 req/s CUMULATIVE with no keyless fallback**. An unauthenticated gateway lets any
  caller exhaust that budget, and the Crossref/OpenAlex polite-pool standing is attached to
  the contact address in `PSYCHOLOGY_MCP_CONTACT_EMAIL`.

So the exposure is **quota and reputation, not data**. Nothing served here is sensitive; the
risk is that a third party spends a rate budget the deployment depends on. Auth is off today
by explicit decision. If S2-sourced results start degrading in production, throttling by
strangers is the first thing to check — turning the toggle on is the mitigation, and it costs
AGE-587 an authenticated binding.

## Verified in production — 2026-08-16

Against `https://psychology-mcp.fastmcp.app/mcp` over the **MCP wire protocol**, with OAuth
off. This supersedes the earlier local-only run: every prior verification in this repo was
either in-process or against a locally-served gateway.

| Check | Result |
|---|---|
| `initialize` | `serverInfo.name: psychology-mcp`, FastMCP `2.14.7`, 666-char instructions delivered |
| `tools/list` | `['get_work', 'search_works']` |
| `get_work("10.1111/famp.12229")` | `peer-reviewed-article` / `registered` / `not-retracted` |
| — its crosswalk | `{doi, pmid: 27273169, openalex_id: W2409023364, issn: 0014-7370}` |
| `get_work("not a doi")` | `UNRESOLVED_ENTITY` — the strict guard holds over the wire |
| `search_works("AEDP transformance", limit=10)` | 10 items |
| `pagination.total_count` | `null` — constitution III holds in production |
| **Semantic Scholar** | **2 DOI-less records, 4 carrying `semantic_scholar_id`** |

The last row is the load-bearing one. `semantic_scholar_id` and DOI-less records can ONLY
come from the S2 connector, so it confirms two things no local test can: `S2_API_KEY` is set
correctly in Horizon, and **AGE-589's reserved page slots deliver the unique reach in
production**, not just on a developer machine.

Transport is **stateless** — no `mcp-session-id` is issued, which is normal for FastMCP HTTP
and means a client must not expect to carry one.

Response shape note for AGE-587: a tool result nests as
`result.structuredContent.result` (an extra `result` level under `structuredContent`), with
the same payload mirrored as JSON text in `result.content[0].text`.

## Superseded — local wire check, 2026-08-16

Exercised through the **MCP protocol over HTTP**, not in-process. Every prior test in this
repo ran in-process; this is the wire protocol a deployed gateway actually serves.

| Check | Result |
|---|---|
| Server binds and serves | `Uvicorn running`, endpoint at `/mcp` |
| MCP `initialize` handshake | `serverInfo.name: psychology-mcp`, instructions delivered |
| `tools/list` | At the 2026-08-16 check: `['search_works', 'get_work']` (current deployments also expose `get_work_content`) |
| `get_work("10.1111/famp.12229")` | `peer-reviewed-article` / `registered` / `not-retracted` |
| `search_works(slim=True)` | the `doi`/`title`/`venue_class` triple |
| `pagination.total_count` | `null` — constitution III holds over the wire |
| `get_work("not a doi")` | `UNRESOLVED_ENTITY` — strict-tool guard holds over the wire |

`POST /mcp/` with a trailing slash returns **307**; the endpoint is `/mcp`. Confirmed
against the production host as well.

## House pattern

`fastmcp.json` matches the two already-deployed sibling servers structurally — same
`$schema`, `source.path`/`entrypoint`, `environment.python`/`project`,
`deployment.transport`/`log_level`:

- `biosciences-mcp/fastmcp.json`
- `biosciences-mcp-edge/fastmcp.json`

Neither declares `deployment.env` — and `biosciences-mcp` demonstrably needs four
variables, so the platform, not the file, is where they live. **This repo's `fastmcp.json`
declares none either**, so it matches the house pattern with no divergence.

*(Superseded 2026-08-16, AGE-590. An earlier revision called the `env` block "this repo's
one deliberate divergence"; that block was removed further up this same document, and the
sentence survived the edit.)*

## AGE-587 — a correction to the ticket text

The ticket says `psychology-research/.mcp.json` holds `{"mcpServers": {}}`. **It does not.**
As of 2026-08-16 it holds the interim third-party binding from `DECISION.md` §4:

```json
{"mcpServers": {"pubmed": {"type": "http", "url": "https://pubmed.mcp.claude.com/mcp"}}}
```

So AGE-587 is an **add-or-replace against a live binding**. Two constraints from
`DECISION.md` §7.4 will bite:

- **Every entry needs `"type": "http"`.** An entry with a `url` and no `type` is read as
  stdio, skipped, and warned about.
- `psychology-research/` is mirrored downstream into `psychology-research-plugins` by
  `rsync --delete`. Author the change **upstream**; never hand-edit the mirror.

Whether the gateway replaces the PubMed binding or joins it is a roster decision.
`DECISION.md` §2 records the pattern as "the plugin declares the platform's first-party
gateway, and public third-party servers where they exist" — which suggests alongside.
