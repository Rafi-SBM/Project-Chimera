# Project Chimera: NASA Space Biology Multi-Agent RAG Engine

> Local startup, repaired features, verification, and later deployment instructions: [Local setup](docs/LOCAL_SETUP.md). This guide supersedes older deployment examples below.

[![NASA Space Apps](https://img.shields.io/badge/NASA%20Space%20Apps-2024%20Challenge-0B3D91?style=for-the-badge&logo=nasa&logoColor=white)](https://www.spaceappschallenge.org/)
[![Next.js](https://img.shields.io/badge/Next.js-16.4-000000?style=for-the-badge&logo=next.js&logoColor=white)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.109-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.2+-FF6F00?style=for-the-badge&logo=langchain&logoColor=white)](https://www.langchain.com/langgraph)
[![Langfuse](https://img.shields.io/badge/Langfuse-Observability-000000?style=for-the-badge&logo=opentelemetry&logoColor=white)](https://langfuse.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](https://opensource.org/licenses/MIT)

Project Chimera is an autonomous **Multi-Agent Retrieval-Augmented Generation (RAG)** engine built for the NASA Space Apps Challenge. The current reproducible local snapshot contains 8,946 unique space-biology PubMed records (8,619 with abstracts), indexed with BM25 sparse retrieval and FAISS dense retrieval. Public PMC full text is attached for 3,019 records where access permits, and the NASA OSDR catalog contributes 639 dataset metadata records. A typed NetworkX evidence graph links publications, datasets, organisms, stressors, genes, and pathways; optional Neo4j persistence is available when a Neo4j instance is configured. The LangGraph workflow adds evidence review and grounding checks before producing citation-anchored research briefs.

---

## System Architecture

Project Chimera decouples analytical workflows into specialized autonomous agents orchestrated via a cyclic LangGraph state machine, monitored via Langfuse distributed tracing, and streamed to a Next.js research workspace.

```mermaid
flowchart TD
    UI[Next.js interface] <-->|SSE / REST| API[FastAPI]
    API --> Planner[Orchestrator: bounded research plan]
    Planner --> NASA[NASA: indexed or live metadata]
    NASA --> Librarian[Librarian: FAISS + BM25 + phrase search]
    Librarian --> Graph[Cartographer: graph paths + communities + reranking + PMID checks]
    Graph --> Analyst[Analyst: source-based audience synthesis]
    Analyst --> Persona[Communicator: audience preparation]
    Persona --> Reviewer[Reviewer: source fact check]
    Reviewer --> Audit[Auditor: exact quotes + PMID identity gate]
    Audit -->|One corrective pass| Planner
    Audit --> Result[Evidence-linked brief and research decisions]
    Result --> UI
```

The workflow has eight explicit roles. The normal path uses four model calls for
planning, audience-specific analysis, review, and audit. The Communicator reuses
the audience synthesis and can generate an adaptation when given legacy analysis
for another audience. Planning is bounded to two queries, and the auditor
can request one new retrieval pass. Graph connections represent indexed terms,
metadata, and co-mentions, rather than established causal relationships.

The current local snapshot contains 8,946 publications, 639 OSDR dataset records,
and a 53,936-node, 222,465-edge graph including author and journal metadata.
See [implemented capabilities and measurements](docs/IMPLEMENTED_FEATURES.md) for
the exact scope, identity exclusions, and performance limits.


---

## Codebase & Application Structure

```
Project-Chimera-master/
├── backend/                             # FastAPI backend service
│   ├── agents/                          # Specialized autonomous agents
│   │   ├── __init__.py                  # Agent package exports
│   │   ├── analyst.py                   # AnalystAgent: Domain evidence synthesis & contradiction detection
│   │   ├── auditor.py                   # AuditorAgent: Reflexion grounding & factual verification scoring
│   │   ├── cartographer.py              # CartographerAgent: NetworkX biological knowledge graph builder
│   │   ├── communicator.py              # CommunicatorAgent: Persona-tailored brief synthesis with PMC citations
│   │   ├── librarian.py                 # LibrarianAgent: Hybrid vector/keyword retrieval & cross-encoder ranking
│   │   ├── nasa_data_sources.py         # NASADataSourceManager: Live NASA OSDR & PMC REST API ingestion
│   │   ├── orchestrator.py              # OrchestratorAgent: Workflow coordination, caching, & SSE broadcaster
│   │   └── reviewer.py                  # ReviewerAgent: Zero-shot anti-hallucination verification
│   ├── catalog.py                       # Shared research-domain taxonomy & NASA dataset search
│   ├── auth.py                          # JWT authentication, passlib bcrypt security, & user identity
│   ├── config.py                        # Pydantic BaseSettings centralized environment configuration
│   ├── database.py                      # SQLAlchemy 2.0 ORM models (users, chats, history, feedback)
│   ├── langgraph_workflow.py            # LangGraph StateGraph engine with cyclic self-correcting reflexion loop
│   ├── llm_client.py                    # Multi-provider LLM client (OmniRoute Gateway, Ollama, OpenAI fallback)
│   ├── main.py                          # FastAPI application routing, SSE streaming, & CORS middleware
│   ├── migrations/                      # Alembic schema migrations
│   ├── sparse_index.py                  # Compact BM25 index (same scores as rank_bm25)
│   ├── retrieval.py                     # Reciprocal-Rank Fusion (RRF) & Cross-Encoder reranking service
│   └── telemetry.py                     # Langfuse v4 / OpenTelemetry distributed tracing & evaluation service
├── frontend/                            # Next.js 16 App Router frontend application
│   ├── app/                             # Next.js App Router root layout & routing
│   │   ├── globals.css                  # Core CSS reset & typography imports
│   │   ├── layout.tsx                   # HTML shell, metadata, & viewport configuration
│   │   └── page.tsx                     # Main client page wrapper mounting <App />
│   ├── src/                             # Core React 19 UI source code
│   │   ├── App.tsx                      # Research workspace: navigation, query flow, exports, & accounts
│   │   ├── App.css / index.css          # Workspace styling (see frontend/DESIGN.md)
│   │   ├── components/                  # Views, drawers, and dialogs
│   │   │   ├── CategoryDashboard.tsx    # Literature browser by research domain
│   │   │   ├── NASAResources.tsx        # Data sources & live refresh
│   │   │   ├── DatasetBrowser.tsx       # NASA OSDR / GeneLab dataset search
│   │   │   ├── ChatBot.tsx              # Follow-up chat grounded in the active brief
│   │   │   ├── Login.tsx                # Sign in / create account dialog
│   │   │   ├── ResearchGraph.tsx        # Interactive evidence graph
│   │   │   └── workspace/               # Brief, activity, feedback, & dialog components
│   │   ├── hooks/useResearch.ts         # Streaming research runs, retries, & cancellation
│   │   └── types/                       # TypeScript interfaces for research data
│   ├── package.json                     # Frontend dependencies (Next 16, React 19)
│   └── tsconfig.json                    # TypeScript compiler configuration
├── data/                                # Local knowledge artifacts & pre-computed indexes
│   ├── faiss_index/                     # Serialized FAISS vector index (all-MiniLM-L6-v2 embeddings)
│   ├── SB_publication_PMC.csv           # NASA Space Biology publication corpus with PMC identifiers
│   ├── nasa_cache.json                  # Cached NASA OSDR REST API metadata
│   └── query_cache.json                 # Fast-response cache for frequent scientific queries
├── scripts/                             # Ingestion, testing, and infrastructure automation
│   ├── ingest_data.py                   # Data ingestion pipeline: scrapes text & builds knowledge graph
│   ├── start_local_stack.sh             # Starts Dockerized local services (PostgreSQL, Ollama)
│   └── test_20_queries_gateway.py       # Automated benchmark across 20 canonical space biology queries
├── tests/                               # Comprehensive testing & evaluation suites
│   └── eval/
│       ├── retrieval_cases.json         # Verified PubMed anchor articles and negative controls
│       └── run_eval_harness.py          # End-to-end evaluation harness logging metrics to Langfuse Cloud
├── docs/                                # Technical specifications & architecture blueprints
│   ├── CURRENT_ARCHITECTURE.md          # Architectural decisions & runtime topology
│   └── FLAGSHIP_REBUILD_PLAN.md         # Production readiness & roadmap documentation
├── extras_a/                            # Supplemental reference materials
│   ├── interview_100_faqs.md            # Technical interview Q&A (100 questions)
│   ├── interview_300_faqs.md            # Comprehensive technical interview Q&A (300 questions)
│   └── tech_stack.md                    # In-depth architectural tech stack deep-dive
├── check_servers.sh                     # Bash script to probe backend & frontend server ports
├── docker-compose.yml                   # Multi-container stack (PostgreSQL with pgvector, Ollama)
├── export_nasa_publications_json.py     # Exports structured publication dataset to JSON format
├── nasa_osdr_publications.json          # Original 607-record publication snapshot
├── data/publications_expanded.json      # Expanded, provenance-tracked PubMed corpus
├── data/pmc_full_text_cache.json        # Full text returned by the public PMC API
├── netlify.toml                         # Netlify build & rewrite configuration
├── render.yaml                          # Render Blueprint IaC configuration (Backend + Frontend)
├── requirements.txt                     # Backend Python dependencies
├── runtime.txt                          # Python runtime pin (Python 3.12.3)
├── test_backend.py                      # Smoke tests for health, category, and query endpoints
├── test_production_readiness.py         # 11-stage automated production readiness validation suite
├── vercel.json                          # Vercel deployment configuration with proxy routing
├── .env.example                         # Environment variable configuration template
└── README.md                            # Main project documentation
```

---

## Core System Components

### 1. Multi-Agent Autonomous Pipeline (LangGraph Reflexion Engine)

The multi-agent pipeline is coordinated via `ChimeraLangGraphWorkflow`, a stateful acyclic/cyclic graph built on `langgraph`:

- **Orchestrator Agent (`OrchestratorAgent`)**: Serves as the mission controller. Initializes state, handles user preference personalization, manages the response cache, and broadcasts real-time execution steps via Server-Sent Events (SSE).
- **Librarian Agent (`LibrarianAgent`)**: Runs BM25 sparse retrieval, `sentence-transformers/all-MiniLM-L6-v2` dense vector search in FAISS, reciprocal-rank fusion, and optional cross-encoder reranking across the 8,946-record local publication snapshot. Run `scripts/benchmark_retrieval.py` for warmed P50/P95 measurements; latency depends heavily on reranking and hardware.
- **NASA Data Source Manager (`NASADataSourceManager`)**: Queries live NASA OSDR, GeneLab Omics packages, and PubMed Central (PMC) REST APIs for real-time validation and supplementary metadata.
- **OSDR dataset snapshot**: `scripts/ingest_osdr_datasets.py` fetches normalized metadata for the public NASA OSDR/GeneLab dataset listing without downloading experimental files. The current local snapshot contains 639 dataset records.
- **Cartographer Agent (`CartographerAgent`)**: Builds a typed NetworkX evidence graph linking publication records, explicit dataset references, organisms, environmental stressors, genes, and molecular pathways. The current snapshot is measured at runtime through `/api/stats`; the graph can optionally be persisted to Neo4j.
- **Analyst Agent (`AnalystAgent`)**: Synthesizes retrieved domain evidence into consensus statements, detects methodological contradictions, and highlights unaddressed research gaps.
- **Reviewer Agent (`ReviewerAgent`)**: Conducts zero-shot anti-hallucination verification by cross-referencing synthesized claims against original publication abstracts.
- **Auditor Agent (`AuditorAgent`)**: Requires a checked source quote for every factual claim and verified PMID identities. Unsupported claims can trigger one new planning/retrieval pass. The numerical score is claim coverage, not a probability of truth.
- **Communicator Agent (`CommunicatorAgent`)**: Prepares the audience-specific analysis for review, reusing content already generated for that audience, then formats checked findings with explicit source-ID citations.

### 2. Retrieval-Augmented Generation (RAG) Architecture

- **Bounded Research Planning**: Selects the original question plus one optional focused retrieval query, with validated intent, graph focus, and source policy.
- **Reciprocal-Rank Fusion (RRF)**: Merges dense vector similarity rankings with BM25 sparse keyword scores to ensure balanced candidate selection.
- **Cross-Encoder Re-Ranking**: Reranks top candidates using `cross-encoder/ms-marco-MiniLM-L-6-v2` to prioritize high-relevance evidence.
- **Knowledge Graph Traversal**: Retrieves related publications through shared biological entities and actual Louvain research communities before reranking.
- **Citation Anchoring**: Resolves explicitly generated source IDs to verified PubMed links. The auditor checks exact supporting source quotes.

### Local Retrieval Benchmark

Run `.venv/bin/python scripts/benchmark_retrieval.py --iterations 5 --limit 8 --output data/retrieval_benchmark_current.json` with the app idle. The report separates uncached graph-hybrid retrieval, including cross-encoder reranking, from result-cache hits. The full path does not meet a sub-50 ms target. See [current measurements and limits](docs/IMPLEMENTED_FEATURES.md).

### 3. Observability & Distributed Tracing (Langfuse v4)

Project Chimera incorporates native distributed tracing via **Langfuse v4 (OpenTelemetry Native)** in `backend/telemetry.py`:
- **Request Isolation**: Uses Python `contextvars` to isolate trace sessions across concurrent requests.
- **Span Generation**: Decorates agent executions (`@trace_async_agent`, `@trace_agent`) to record latency, inputs, outputs, and token counts for each node in the LangGraph workflow.
- **Grounding Evaluation**: Logs automated reflexion scores directly to Langfuse traces.
- **User Feedback Hook (`POST /api/feedback`)**: Saves a rating (useful / not useful) and an optional note for each brief in the application database. When Langfuse is configured, the score is also attached to the matching trace.

### 4. Research Workspace Frontend (Next.js 16)

- **Research workspace**: Ask a question, follow the eight roles live over SSE, then read the brief with numbered citations, source excerpts, review details, and follow-up questions.
- **Literature**: Browse the searchable collection by research domain, filter it, and start research from a domain.
- **Evidence graph**: Search and explore links between publications, organisms, stressors, and MeSH terms.
- **Data sources**: Check source status, refresh the NASA listing, and search OSDR / GeneLab datasets by topic, organism, mission, or accession.
- **Activity**: See model status, cache rate, workflow progress, and measured operations.
- **Accounts**: Sign in to keep research history and conversations across browsers. Guests keep them in the current browser.
- **Adaptive Persona Selector**: Selects substantive evidence-focused objectives before source review (with the legacy Manager option retained):
  - **Research Scientist**: Study design, organisms, mechanisms, and experimental uncertainties supported by sources.
  - **Mission Architect**: Focus on life support systems, mission risks, and engineering impacts.
  - **Flight Director**: Evidence-supported monitoring needs and uncertainties before operational decisions.
  - **Executive Leader**: Supported findings, research priorities, and unresolved decisions.
- **Export Capabilities**: Downloads a brief as Markdown, PowerPoint (`.pptx`), a plain-text executive summary, or an email draft (`.eml`).
- **Contextual Chat Assistant (`ChatBot.tsx`)**: An interactive drawer assistant grounded in the active brief for deep-dive questions.

---

## Technical Stack

| Layer | Technologies & Frameworks | Purpose |
|---|---|---|
| **Frontend Framework** | Next.js 16 (App Router), React 19, TypeScript | High-performance interactive UI workspace |
| **Styling & Motion** | Custom CSS, Lucide Icons | Workspace design described in `frontend/DESIGN.md` |
| **Data Visualization** | SVG with a force-directed layout | Interactive evidence graph |
| **Backend Framework** | Python 3.12, FastAPI, Uvicorn (ASGI), Pydantic v2 | High-throughput asynchronous REST & SSE API |
| **Orchestration** | LangGraph 0.2+, LangChain | Cyclic stateful agent graph with reflexion self-correction |
| **Vector Indexing** | FAISS (CPU), SentenceTransformers (`all-MiniLM-L6-v2`) | Local semantic publication search |
| **Reranking** | Cross-Encoder (`ms-marco-MiniLM-L-6-v2`), BM25 | Hybrid sparse-dense ranking & reciprocal-rank fusion |
| **Knowledge Graph** | NetworkX, Neo4j driver | Indexed biological subject and stressor relationships |
| **Model Ingress** | OmniRoute/OpenAI-compatible gateway (Primary), Ollama (Secondary) | Provider health and generation verification with fallback |
| **Observability** | Langfuse v4 (OpenTelemetry Native) | Distributed tracing, agent span logging, & feedback capture |
| **Database & ORM** | SQLAlchemy 2.0, Alembic, SQLite (development), PostgreSQL | User profiles, preference learning, and durable schema migrations |
| **Security** | JWT (`python-jose`), direct `bcrypt`, CORS, Redis limits | Secure authentication and shared request controls |

---

## Installation & Setup Guide

### 1. Prerequisites

- **Node.js**: v22
- **Python**: v3.12
- **Git**
- *(Optional)* **Docker & Docker Compose**: For local PostgreSQL and Ollama instances

### 2. Environment Configuration

Copy `.env.example` to create your local `.env` file:

```bash
cp .env.example .env
```

Review and adjust settings in `.env`:

```env
APP_ENV=development
DEBUG=false
SECRET_KEY=generate-a-secure-random-secret-key
DATABASE_URL=sqlite:///./backend/project_chimera.db
# Development convenience only; production must use PostgreSQL and migrations.
AUTO_CREATE_DB_SCHEMA=true
REDIS_URL=
WORKFLOW_CHECKPOINTER=none

# LLM Gateway Settings (OmniRoute / OpenAI / Ollama)
LLM_PROVIDER=omniroute
OMNIROUTE_BASE_URL=http://localhost:20128/v1
OMNIROUTE_API_KEY=your_omniroute_key
OMNIROUTE_MODEL=auto

# Ollama Fallback Settings
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_CHAT_MODEL=qwen3:8b

# Hybrid Retrieval Settings
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
ENABLE_SEMANTIC_SEARCH=true
RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2
ENABLE_RERANKING=true
ALLOW_LIVE_NASA_FETCH=false
NASA_FETCH_TIMEOUT_SECONDS=10
# Restrict this to the exact browser origins that should call the API.
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Observability (optional; disabled automatically when credentials are absent)
ENABLE_LANGFUSE=false
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=https://cloud.langfuse.com
```

### 3. Backend Setup

```bash
# 1. Create and activate a Python virtual environment
python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 2. Upgrade pip and install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# 3. (Optional) Refresh PMC abstracts and rebuild the local corpus
# The checked-in snapshot is already enriched; this command is resumable.
python scripts/enrich_publication_metadata.py

# 4. Expand with the reproducible public space-biology PubMed query and merge by PMID/DOI/title.
# This writes data/publications_expanded.json and data/SB_publication_expanded.csv.
python scripts/expand_publication_corpus.py --max-results 8164 \
  --query '((spaceflight[Title/Abstract] OR "space flight"[Title/Abstract] OR microgravity[Title/Abstract] OR "space radiation"[Title/Abstract]) AND (biolog*[Title/Abstract] OR plant*[Title/Abstract] OR cell*[Title/Abstract] OR mouse[Title/Abstract] OR mice[Title/Abstract] OR astronaut*[Title/Abstract]))'

# 5. Fetch publicly available PMC full text without bypassing access controls.
python scripts/enrich_pmc_full_text.py

# 6. Launch the FastAPI backend server
PYTHONPATH=. python backend/main.py
```

For production, set `APP_ENV=production`, use PostgreSQL, set
`AUTO_CREATE_DB_SCHEMA=false`, configure `REDIS_URL`, and run:

```bash
alembic upgrade head
```

Set `WORKFLOW_CHECKPOINTER=postgres` in production to persist LangGraph
workflow state in PostgreSQL.

The application refuses to start in production when the schema is incomplete
or shared Redis services are not configured.

The backend server initializes at **`http://localhost:8000`**. Interactive OpenAPI documentation is available at **`http://localhost:8000/docs`**.

### 4. Frontend Setup

```bash
# Navigate to the frontend directory
cd frontend

# Install dependencies
npm install

# Start the Next.js development server
npm run dev
```

Open **`http://localhost:3000`** in your browser to use the research workspace.

---

## Primary API Specifications

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Returns service status and active agent roster |
| `GET` | `/health` | Health check endpoint returning agent readiness & LLM status |
| `POST` | `/initialize` | Pre-warms and initializes all agent indexes and datasets |
| `GET` | `/stats` | Returns publication counts, vector store dimensions, and LLM telemetry |
| `GET` | `/api/stats` | Alias endpoint returning live stats for the frontend dashboard |
| `POST` | `/query` | Executes the complete multi-agent RAG workflow synchronously |
| `GET` | `/query/stream` | Server-Sent Events (SSE) streaming live agent logs and final brief |
| `GET` | `/api/categories` | Returns research categories, biological clusters, and topic taxonomy |
| `GET` | `/api/categories/{category_name}/publications` | Retrieves publications associated with a specific research category |
| `POST` | `/api/chat` | Context-grounded conversational AI assistant drawer endpoint |
| `GET` | `/api/metrics-stream` | Streams real-time telemetry metrics (latency, memory, token rates) |
| `POST` | `/api/feedback` | Saves a rating and optional note for a brief (also sent to Langfuse when configured) |
| `GET` | `/api/sources` | Returns source status and record counts |
| `POST` | `/api/sources/refresh` | Refreshes the NASA listings (requires `ALLOW_LIVE_NASA_FETCH=true`) |
| `GET` | `/api/datasets` | Searches NASA OSDR / GeneLab datasets (`query`, `organism`, `page`, `page_size`) |
| `POST` | `/visualize` | Returns the evidence graph around a query |
| `GET` | `/api/history` | Returns the signed-in user's recent research questions |
| `GET` | `/api/chat/sessions/{session_id}` | Restores a signed-in user's saved conversation |
| `GET` | `/livez`, `/readyz` | Process liveness, and full readiness (503 until the model, data, and services are ready) |
| `POST` | `/auth/register` | Registers a new user account |
| `POST` | `/auth/login` | Authenticates user credentials and returns a JWT access token |
| `GET` | `/auth/me` | Fetches authenticated user profile, learned preferences, and persona metrics |

---

## Testing & Verification

Run the isolated tests first, then the retrieval checks. The live workflow check
uses the running local app and can take several minutes.

```sh
.venv/bin/python -m pytest -q tests
.venv/bin/python scripts/evaluate_retrieval.py
.venv/bin/python scripts/benchmark_retrieval.py --iterations 3 --limit 8 --output data/retrieval_benchmark_current.json
.venv/bin/python scripts/check_live_research.py
.venv/bin/python scripts/check_live_research.py --question "Give me a chocolate cake recipe with baking temperatures" --expect-no-evidence --output data/unsupported_query_check.json
```

The retrieval suite checks 15 known papers against canonical PubMed identities
and tests three unrelated queries. These are software checks, not an exhaustive
scientific relevance evaluation. The legacy `golden_dataset.json` contains
incorrect citation labels and must not be treated as expert ground truth.

---

## Containerization & Cloud Deployment

### 1. Docker Compose (Local Stack)

Launch PostgreSQL with `pgvector` and a local Ollama instance:

```bash
docker compose up -d
# Or run the automation helper:
chmod +x scripts/start_local_stack.sh && ./scripts/start_local_stack.sh
```

### 2. Vercel Deployment (Frontend)

The repository contains [`vercel.json`](vercel.json) configured for deploying the Next.js frontend:

```bash
cd frontend
vercel deploy
```

Configure `NEXT_PUBLIC_BACKEND_URL` in the Vercel project dashboard to point to your live backend instance.

### 3. Render Deployment (Full-Stack Blueprint)

The repository includes [`render.yaml`](render.yaml) describing an Infrastructure-as-Code blueprint for deploying both:
- `chimera-backend-api` (FastAPI Python web service)
- `chimera-frontend` (Next.js Node web service)

Connect the repository to Render and deploy via **Blueprints**.

### 4. Netlify Deployment (Frontend Alternative)

A [`netlify.toml`](netlify.toml) configuration is provided for building and deploying the frontend on Netlify.

---

## User Personas

Project Chimera adapts its analytical outputs according to the selected user persona:

1. **Research Scientist**: Deep biochemical mechanisms, gene expression markers, statistical significance, and unaddressed scientific questions.
2. **Mission Architect**: Engineering impact, environmental control and life support systems (ECLSS), radiation shielding requirements, and hardware design constraints.
3. **Flight Director**: Evidence-supported operational monitoring and crew-health uncertainties; no invented go/no-go thresholds.
4. **Executive Leader**: High-level strategic briefings, budget allocations, inter-agency collaborations, and long-term space exploration roadmaps.

---

## License

Distributed under the MIT License. See `LICENSE` for details.
