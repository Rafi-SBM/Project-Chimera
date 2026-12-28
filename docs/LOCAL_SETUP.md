# Local setup and verification

Project Chimera now supports source-grounded chat with persistent conversation IDs,
explicit source-ID citations, one corrective retrieval and analysis pass, real PowerPoint export,
query history, and an interactive publication/entity graph.

## Run locally

Prerequisites: Python 3.12, uv, Node 22, and PostgreSQL/Redis. Existing `.env`
credentials are preserved by setup. Never commit `.env`.

If PostgreSQL and Redis are not already running, start Docker/Colima first, then:

```sh
bash scripts/start_local_stack.sh
```

This uses ports **55432** and **56379**, leaving existing services on 5432/6379 alone.
Copy `.env.example` to `.env` only when no local configuration exists. Set the
model endpoint, API key, and model ID for an OpenAI-compatible provider, or select
`LLM_PROVIDER=ollama` with a running Ollama model. `ENABLE_OLLAMA_FALLBACK=true`
tries Ollama only after the configured primary fails. No credentials are sent to
unconfigured third-party endpoints.

```sh
bash scripts/run_local.sh
```

Open http://localhost:3000. The script creates a Python environment, installs
locked dependencies, generates a persistent signing secret if missing, prepares
data, applies database migrations, builds the frontend, and starts both servers.
Press Ctrl+C to stop. The model health probe runs in the background. If
`LLM_PROVIDER=ollama` and the configured model is not installed, the script prints
the setup command to run. The app still opens, but briefs and chat need the model.

To use the complete container stack after setting up `.env`:

```sh
docker compose --profile app up --build
```

For native Ollama on macOS (recommended for Apple GPU support):

```sh
bash scripts/setup_ollama.sh qwen3:4b-instruct
```

Set `LLM_PROVIDER=ollama`, `OLLAMA_CHAT_MODEL=qwen3:4b-instruct`,
`OLLAMA_TIMEOUT_SECONDS=150`, `OLLAMA_THINK=false`, and
`QUERY_TIMEOUT_SECONDS=600`, `OLLAMA_NUM_CTX=6144`, and
`EVIDENCE_SOURCE_LIMIT=4` in `.env`. The source limit bounds the evidence sent to
each synthesis stage; the retrieval index still covers the entire corpus. On an 8 GB Mac, use one concurrent
research run (`MAX_CONCURRENT_QUERIES=1`). Embeddings and reranking use the CPU
(`EMBEDDING_DEVICE=cpu`) so Ollama can use the GPU without competing model
allocations. Build the frontend before starting research; concurrent builds can
exhaust memory. Thinking is disabled to keep structured
answers within the output budget. The original hosted provider settings can stay
in `.env` for later use. Homebrew runs Ollama as a local background service;
`brew services stop ollama` stops it.

Allow about 3 GB of free disk for the model, 2 GB for Python packages, and room
for swap. On 8 GB, stop other containers and close heavy apps before researching.

For container Ollama, start the `local-model` profile and pull the configured model.
The container database has its own persistent volume. The full app profile uses
production settings, including PostgreSQL workflow checkpoints and shared Redis
caching/rate limits. `SECRET_KEY` must be set; `setup_local.py` generates it.

## Scientific evidence

`data/runtime_bundle.tar.gz` packages the expanded CSV, OSDR metadata, FAISS index,
canonical PubMed identity/MeSH/author metadata, cached graph communities,
and an indexed SQLite copy of public PMC full text. The SQLite file is a read-only
research artifact, separate from the application PostgreSQL database. Build it or
refresh the bundle with:

```sh
.venv/bin/python scripts/enrich_pubmed_graph.py
.venv/bin/python scripts/package_runtime_data.py
```

PubMed enrichment resumes from the local SQLite cache, batches requests below the
public NCBI request limit, and retains canonical identifiers and structured terms.
A matching title and compatible PMCID are required before a source is marked
verified. Mismatched records are excluded from briefs; verified citations use
canonical PubMed links and abstracts. Expired records require refresh or remain
visibly unverified. PMID identity checks and claim-support checks are separate.

The bundled corpus is a snapshot, not a live exhaustive catalog. Full text is used
where public access permits it; otherwise the app uses abstracts. Excerpts are
selected using query terms. Agents receive numbered source excerpts and select
source IDs explicitly. The formatter never assigns papers by sentence order.
The auditor must select a supporting quote for each claim; the app checks that
the quote occurs in the cited source excerpt. The score measures checked-claim
coverage, not a statistical probability of truth. This remains an automated
assessment, not independent scientific verification. Failed audits are visibly unverified and are not cached.

OSDR and GeneLab share a dataset catalog; counts are not added twice. NASA cards
label resources with no in-app connector as **EXTERNAL**. Optional live refresh
requires `ALLOW_LIVE_NASA_FETCH=true`; external resource cards remain website links.

Brief ratings and notes are stored in the `research_feedback` table (migration
`0002`), one per research run. Langfuse is optional.

Signed-in conversation history is stored in the application database and scoped
to the authenticated user. Guests retain conversations and research history in
this browser. Signing in/out separates local history by account. The live radar
uses observed query logs, not a simulated agent roster.

## Check health and tests

```sh
.venv/bin/python -m pytest -q tests
.venv/bin/python scripts/verify_llm_provider.py
.venv/bin/python scripts/evaluate_retrieval.py
.venv/bin/python scripts/check_live_research.py
cd frontend && npm run build && npm run lint && npm audit
```

Tests always use disposable storage and never call the live model provider.
`/livez` checks process liveness. `/health` reports **degraded** until a real model
generation succeeds. `/readyz` checks model generation, the loaded corpus, database
connectivity, and Redis when configured; it returns 503 while not ready. Embedding
and reranker status are available in `/api/stats` under `architecture`.

Model calls have a total wall-clock deadline, bounded output tokens, explicit
fallback, and a brief failure cooldown. The overall research workflow has a
separate `QUERY_TIMEOUT_SECONDS` limit. Stream disconnects cancel the run; heartbeats
keep idle proxies informed. Degraded answers are not cached. Auth errors and weak
registration passwords are displayed explicitly.

## Prepared cloud configuration

`render.yaml` includes PostgreSQL, Redis, migrations and a backend with memory for
embedding/reranking models. It has **not** been deployed and uses paid plans.
Before deploying, supply the model credentials and the actual frontend/backend
URLs. `NEXT_PUBLIC_BACKEND_URL` is a build-time setting; rebuild after changing it.
Set `CORS_ORIGINS` to the exact frontend HTTPS origin. For Vercel, select `frontend` as the project Root Directory and set the backend URL in the project environment. For a separately hosted data
bundle, set both `DATA_BUNDLE_URL` and its `DATA_BUNDLE_SHA256` checksum.

`netlify.toml` now uses Node 22 and the native Next.js runtime, without the old SPA
rewrite. The frontend and backend Dockerfiles support local or later hosted builds.
Cloud deployment, account billing, backup scheduling and domain configuration are
not performed by the local preparation scripts.

## Verified local behavior

The local setup has been exercised with 8,946 publications, 639 OSDR dataset
records, PostgreSQL checkpoints, Redis, semantic search, cross-encoder reranking,
and GPU-backed Ollama inference. An earlier eight-stage workflow passed the source-quote and PMID identity
checks in about 4 minutes 4 seconds on a Mission Architect query. Before source-prefix reuse, a focused Research Scientist check took about
8 minutes and a broad query failed verification. The current audience-aware
workflow passed the focused question in 221 seconds (including one correction)
and the broad bone-loss question in 97 seconds for Research Scientist and
115 seconds for Mission Architect. These are local examples, not
guaranteed response times. The cached
result loaded in the browser in under one second. See
`docs/IMPLEMENTED_FEATURES.md` for the measured scope and limits. Allow several minutes for a run that needs correction. Cached verified runs are
faster. Browser checks cover desktop and 390 px layouts, registration, graph
navigation, streamed results, conversation messages, history restoration, and a
valid six-slide PowerPoint download.

Docker Compose configuration and the Render Blueprint schema were validated.
Container image builds and public deployment have not been performed.

The OSDR live connector was verified against 645 catalog entries. The searchable
local dataset snapshot contains 639 entries. During verification NASA TaskBook
returned HTTP 403 to automated requests; it remains an external resource and a
failed refresh preserves indexed data. The interface reports partial connector
failures explicitly.
