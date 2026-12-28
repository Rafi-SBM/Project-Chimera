# Current Architecture

## Summary

Project Chimera is currently a two-tier application:

- a Next.js frontend for the research workspace
- a FastAPI backend for orchestration, retrieval, auth, and streaming

The product is built around an open-source-model-first backend and a multi-agent research workflow.

## Topology

```text
Browser
  -> Next.js application
    -> FastAPI API layer
      -> LangGraph workflow wrapper
        -> Chimera agent modules
          -> Hybrid retrieval service
          -> NASA data services
          -> OSS LLM runtime client
      -> SQLAlchemy database (SQLite for development, PostgreSQL for production)
      -> Redis shared rate limiter and query cache in production
```

## Frontend

The frontend lives in `frontend/` and now uses Next.js App Router rather than Vite.

### Key frontend pieces

- `frontend/app/layout.tsx`
  - global layout and font loading
- `frontend/app/page.tsx`
  - renders the main app shell
- `frontend/src/App.tsx`
  - orchestrates the landing page, query flow, result view, and guest/auth state
- `frontend/src/components/CategoryDashboard.tsx`
  - research terrain and category exploration
- `frontend/src/components/workspace/Activity.tsx`
  - live system stats, research workflow progress, and measured operations
- `frontend/src/components/workspace/ResearchBrief.tsx`
  - the finished brief, its evidence, review details, and exports
- `frontend/src/components/ChatBot.tsx`
  - contextual follow-up assistant grounded in the active brief

### Product states

The main app shell is structured around three major user states:

1. exploration state
   - research terrain
   - example prompts
   - system posture
2. live processing state
   - streaming agent activity
   - active orchestration panel
3. results state
   - structured brief
   - evidence list
   - follow-up questions
   - contextual chat

## Backend

The backend lives in `backend/` and exposes the application API.

### Core modules

- `backend/main.py`
  - FastAPI app
  - auth endpoints
  - query endpoints
  - stats endpoints
  - categories and chat endpoints
  - metrics streaming
- `backend/config.py`
  - centralized runtime configuration via environment variables
- `backend/database.py`
  - SQLAlchemy models and persistence
- `backend/auth.py`
  - JWT auth helpers and current-user handling
- `backend/llm_client.py`
  - local-first OSS model runtime adapter
- `backend/retrieval.py`
  - hybrid retrieval and reranking
- `backend/langgraph_workflow.py`
  - LangGraph wrapper around the current agent pipeline

## Agent System

Project Chimera currently exposes an explicit eight-role runtime roster in the API and frontend:

- Librarian
  - document retrieval and evidence candidate gathering
- Cartographer
  - typed NetworkX evidence graph construction and relationship framing
- NASA Data Source Manager
  - NASA connector, cache, provenance, and live-source policy management
- Analyst
  - research synthesis and interpretation
- Reviewer
  - scientific accuracy and claim verification
- Auditor
  - evidence grounding and reflexion feedback
- Communicator
  - persona-aware answer shaping
- Orchestrator
  - workflow coordination, logging, and end-to-end execution

## Retrieval Pipeline

The retrieval pipeline is already beyond basic vector RAG.

### Current flow

1. gather semantic candidates from embeddings
2. gather BM25 sparse keyword matches
3. gather phrase matches
4. fuse ranks with reciprocal-rank fusion
5. optionally rerank with a cross-encoder
6. send the best evidence set into analysis

### Current retrieval components

- embeddings
  - `sentence-transformers/all-MiniLM-L6-v2`
- vector store
  - FAISS-backed local index
- sparse ranker
  - `rank-bm25` Okapi BM25 over the full publication snapshot
- corpus expansion
  - `scripts/expand_publication_corpus.py` merges records from a reproducible space-biology PubMed query by PMID/DOI/title
  - current local snapshot: 8,946 publications, 8,619 abstracts, and 3,019 publicly accessible PMC full texts
- NASA dataset metadata
  - `scripts/ingest_osdr_datasets.py` ingests 639 OSDR/GeneLab dataset metadata records without downloading experimental files
- reranker
  - configured through `RERANKER_MODEL`
  - default in code is `cross-encoder/ms-marco-MiniLM-L-6-v2`

### Runtime flags

- `ENABLE_SEMANTIC_SEARCH=true`
- `ENABLE_RERANKING=true`
- `KNOWLEDGE_GRAPH_BACKEND=networkx`
- `NEO4J_SYNC_ON_BUILD=false` by default; enable only with explicit Neo4j credentials

`scripts/benchmark_retrieval.py` records warmed BM25, FAISS, and complete hybrid
retrieval P50/P95 latency in `data/retrieval_benchmark.json`.

## Orchestration

The orchestration layer is implemented in two pieces:

- the existing orchestrator agent logic
- a LangGraph wrapper in `backend/langgraph_workflow.py`

The current LangGraph state tracks:

- query
- persona
- live NASA data
- analysis
- response

Workflow execution is request-scoped in development. Production requires the
PostgreSQL LangGraph checkpointer, while durable user/session data remains in
SQLAlchemy.

## Model Runtime

The current model path is:

- primary provider: OmniRoute/OpenAI-compatible chat completions
- fallback provider: Ollama
- provider generation is tracked separately from `/models` reachability

The backend is intentionally local-first. It can start even if the local model runtime is not currently reachable, but best output quality requires the configured OSS model endpoint to be live.

## Persistence

### Development default

- SQLite

### Production path

- PostgreSQL with Alembic migrations
- Redis for shared rate limiting and query caching
- SQLite auto-schema creation is rejected in production

### Persisted application concerns

- users
- preferences
- usage counts
- lightweight learning signals
- query cache
- NASA source cache

## Local Infrastructure

`docker-compose.yml` currently provides:

- PostgreSQL
- Ollama

`scripts/start_local_stack.sh` is the intended quick start for local infrastructure.

## What Is Working Today

The current codebase has already been validated for:

- frontend production build and dependency audit
- backend import/compile validation
- health endpoint
- stats endpoints
- category endpoints
- query endpoint
- chat endpoint

## What Is Not Final Yet

The architecture is strong, but a few pieces are still “flagship in progress” rather than “production complete”:

- production PostgreSQL/Redis instances still need to be provisioned during deployment
- local OSS model setup is still operator-dependent
- retrieval evaluation and full regression testing need expansion
- deployment docs and production hosting flow still need a final pass
