# Project Chimera Flagship Rebuild Plan

## Goal

Turn Project Chimera into a flagship AI/ML portfolio system: an open-source, multi-agent research platform for NASA-style scientific discovery that is architected cleanly enough to feel like real product infrastructure rather than a hackathon demo.

## Current Status

The foundation pass is already largely complete.

### Already implemented

- Next.js frontend migration completed
- FastAPI backend aligned to the frontend contract
- LangGraph wrapper introduced for orchestration
- centralized runtime config added
- OSS model runtime adapter unified around Ollama-style inference
- hybrid retrieval implemented
- reranking implemented
- live stats endpoints wired
- SSE query streaming wired to the UI
- auth flow and guest mode aligned
- category explorer, performance dashboard, and contextual chat working in the current app shell

### Current architectural shape

- Frontend: Next.js 15 + React 19
- Backend: FastAPI
- Orchestration: LangGraph-backed workflow wrapper
- Retrieval: semantic + keyword + phrase + reranker
- Persistence today: SQLite
- Live-ready infra path: PostgreSQL + Ollama via Docker

## What Still Separates “Working” From “Flagship”

### Runtime maturity

- make OSS model availability the default, not a manual follow-up
- define a cleaner production model-serving path beyond local Ollama

### Persistence maturity

- move from SQLite-default to PostgreSQL-default
- decide how LangGraph run persistence should be stored long-term

### Retrieval maturity

- evaluate chunking and citation quality on a larger corpus
- add measurable retrieval and answer-grounding benchmarks

### Product maturity

- enrich result explainability and graph discovery depth
- add clearer deployment and operator documentation

## Recommended End-State Stack

### Application layer

- Frontend: Next.js + TypeScript
- Backend API: FastAPI
- Agent runtime: LangGraph
- Agent/tool orchestration: LangChain-compatible modules

### Model layer

- Local development inference: Ollama
- Hosted OSS inference later: vLLM or another OpenAI-compatible OSS serving layer
- Primary instruct family: Qwen-family instruct models
- Embeddings: `sentence-transformers` or BGE-family embeddings
- Reranker: cross-encoder or BGE reranker family

### Retrieval and memory

- Hybrid retrieval
- Reranking
- query cache
- LangGraph checkpointer with persistent backing store
- long-term user/session persistence in PostgreSQL

### Data layer

- PostgreSQL as the main runtime database
- pgvector or equivalent live vector persistence later if FAISS is no longer enough
- relational metadata store for users, sessions, cached artifacts, and source ingestion state

## Phase Plan

## Phase 1: Foundation Stabilization

Status: mostly complete

- unify frontend and backend contracts
- finish Next.js migration
- stabilize streaming, auth, and dashboard paths
- centralize runtime configuration

## Phase 2: Production-Grade Orchestration

Status: partially complete

- expand the LangGraph workflow from wrapper mode toward fuller graph-native state handling
- add persistent checkpointer strategy
- support resumable runs and richer introspection

## Phase 3: Retrieval Quality

Status: strong foundation in place

- continue improving ranking quality
- evaluate chunking and citation grounding
- add retrieval benchmarks and regression suites

## Phase 4: Data and Memory

Status: in progress

- move the main runtime from SQLite to PostgreSQL
- harden user/session/history persistence
- define long-term memory boundaries versus transient workflow state

## Phase 5: Trust and Evaluation

Status: still needed

- add answer-grounding checks
- track citation coverage
- measure hallucination and unsupported-claim rates
- create reproducible benchmark queries

## Phase 6: Public Deployment

Status: pending

- package the backend and runtime for public hosting
- define the hosted OSS inference path
- document deployment, ops, and recovery procedures
- publish a stable live environment

## Resume Positioning

When Chimera reaches the flagship target, the project should read like this:

> Built an open-source multi-agent scientific research platform using Next.js, FastAPI, LangGraph, hybrid retrieval, reranking, and locally served OSS models; implemented streaming agent traces, grounded evidence synthesis, and persistent user-aware workflows over NASA space biology literature.

## Immediate Highest-Value Next Steps

1. make PostgreSQL the default flagship runtime path
2. harden the OSS model runtime setup so local inference is turnkey
3. persist LangGraph workflow state beyond in-memory checkpointing
4. add evaluation and regression harnesses for retrieval and final answers
