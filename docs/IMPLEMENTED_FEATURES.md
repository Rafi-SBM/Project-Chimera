# Implemented capabilities and limits

Local implementation, checked November 1, 2026. This is not a public deployment.

## Research workflow

Eight explicit LangGraph nodes now execute in this order:

1. **Orchestrator** uses a model to choose up to two retrieval queries, evidence focus, and NASA source policy. A validated policy fallback is available.
2. **NASA source manager** searches indexed metadata or refreshes available connectors according to the plan.
3. **Librarian** searches FAISS dense embeddings, BM25, and exact phrases.
4. **Cartographer** expands publication/entity paths and real Louvain communities, fuses and cross-encoder reranks candidates, then verifies PubMed identities.
5. **Analyst** generates the scientific synthesis for the selected audience from source excerpts.
6. **Communicator** prepares the audience-specific content before review, reusing the Analyst output instead of regenerating it. Scientist, mission architect, flight director, executive, and legacy manager personas have distinct objectives.
7. **Reviewer** checks the generated persona-specific claims against source excerpts.
8. **Auditor** requires exact supporting quotes and verified source identities. Unsupported claims can trigger one new planning, retrieval, and synthesis pass.

The normal path uses four model calls: planning, audience-specific analysis, review, and audit. Four roles execute source/retrieval/preparation tools; the Communicator can generate an adaptation when legacy input is for a different audience. These are bounded research roles, not eight unrestricted independent model planners. The interface exposes actual role actions, tools, passes, communities, and source identity status. SSE streams real progress messages and connection heartbeats.

## Workspace features

- **Literature domains** use one shared taxonomy (`backend/catalog.py`), so each card's count equals the list it opens. A publication can belong to several domains.
- **NASA dataset browser** searches OSDR / GeneLab metadata by topic, organism, mission, or accession. It uses the last refreshed listing when one exists, including after a restart, otherwise the indexed snapshot. Newly listed datasets show only an accession and link until `scripts/ingest_osdr_datasets.py` fetches their metadata.
- **Feedback** is saved in the application database and can be revised by the same user. Langfuse forwarding is optional.
- **Follow-up questions** are written to stand alone and depend on the audience. None are offered when no evidence was found.
- **Chat citations** keep the source numbering of the open brief.
- **Expired sessions** sign the user out and open the sign-in dialog instead of failing silently.

## Graph and identity data

The current graph has **53,936 nodes and 222,465 edges**, with **709 detected communities**. Counts come from the loaded data, not a target node count.

| Node type | Count |
|---|---:|
| Publications | 8,946 |
| Authors | 30,516 |
| Journals | 1,908 |
| MeSH descriptors | 6,261 |
| Chemicals | 3,104 |
| Lexically extracted genes | 2,415 |
| Organisms | 110 |
| Dataset references/records | 641 |
| Stressors | 18 |
| Pathways | 17 |

The local searchable OSDR snapshot contains 639 dataset records. Additional dataset nodes are references extracted from publications. MeSH and chemical identifiers, authors, ORCIDs when available, and journals are obtained from NCBI PubMed EFetch. Edges retain their source. Author names without ORCIDs may merge homonyms. Lexical gene/pathway matches and source co-mentions do not establish causal biological relationships.

All 8,946 listed PMIDs were resolved. **8,689 article identities matched; 257 records have title/identity mismatches.** Mismatches are excluded before sparse search, graph candidate selection, reranking, category browsing, and chat source selection, and the original corpus is retained for inspection. The reproducible report is `data/pubmed_identity_report.json`. Verified source text and citation links use canonical PubMed records, with public PMC full text where available. Cached identities expire after 30 days; failed refreshes remain visibly unverified.

The auditor chooses numbered passages from source text; the server supplies each selected quote and rejects unknown or cross-source passage IDs. Each passage contains at most 35 words. Abstracts retain their conclusions before supplemental full-text excerpts are added.

Source identity verification checks the cited article. Quote checking checks the model's selected supporting text. Neither replaces expert scientific review.

## Retrieval performance

`data/retrieval_benchmark_current.json` records the current benchmark, model settings, machine, date, and six fixed queries. It reports the complete uncached graph-hybrid retrieval path separately from the retrieval result cache. Model generation, HTTP overhead, and PubMed identity refresh are excluded.

Cross-encoder scoring uses up to 20 candidates and 256-token input pairs. The local synthesis stages use the top four usable sources with a 6,144-token
model context and bounded output. Both embedding and reranking models run on CPU to leave GPU memory for Ollama on the 8 GB local Mac. A bounded result cache uses defensive copies and can be explicitly bypassed for benchmarking.

The current CPU configuration measured **429 ms P50 / 459 ms P95** for the complete uncached path across 18 warmed queries. When exact query/source reranking scores were already cached, the same full search path measured **45 ms P50 / 48 ms P95**. Complete retrieval result-cache hits measured **0.60 ms P50**. Both caches are bypassed for the uncached measurement. The first retrieval does **not** meet a sub-50 ms target.

On December 28, 2026 the BM25 stage moved to a flat posting index (`backend/sparse_index.py`). Scores are identical to `rank_bm25` on the full corpus. The known-paper suite still finds 15 of 15 references in first place, with a 349 ms median uncached search on that run.

A bounded 2,048-entry score cache keys each score by the exact query and a hash of the model input text. Source changes force fresh scoring. Reciprocal-rank fusion is recomputed per request. Graph edge counts and eligible adjacency lists are computed once per immutable graph snapshot, avoiding repeated global graph scans.

The separate `scripts/evaluate_retrieval.py` suite validates each anchor article's title/PMID identity, retrieves all **15 reference papers in first place**, and rejects all **three unrelated-query controls**, with zero mismatched sources returned. The report is `data/retrieval_quality_report.json`. These known-paper checks do not establish general scientific answer quality. The legacy golden dataset contains incorrect labels and is not used as ground truth. The included reranker's rejection cutoff is -5; recalibrate when changing models.

Chat resolves canonical PubMed links and original corpus URLs against server-owned records before generation. Rejected sources and browser-supplied article text cannot become trusted chat evidence.

Reproduce measurements with the app idle and no other model/build jobs running:

```sh
.venv/bin/python scripts/benchmark_retrieval.py --iterations 5 --limit 8 --output data/retrieval_benchmark_current.json
```

## Local generation efficiency

Scientific synthesis now includes the audience objective in its first generation.
The Communicator reuses that result only when the query and audience match;
independent review, quote auditing, PMID checking, and bounded correction still run.

Analyst, Reviewer, and Auditor share a role-neutral system message and byte-identical
evidence prefix. Role-specific instructions follow the evidence. This permits
Ollama to reuse source tokens while each stage performs its own task. Source text
and outputs are never saved in usage metrics.

A fresh broad Research Scientist query, “How does microgravity affect bone loss
in mice?”, passed PMID and source-quote checks in **97 seconds** in one pass
(`data/live_broad_optimized_check.json`). The same question for Mission Architect
also passed in **115 seconds** (`data/live_mission_optimized_check.json`). Review reused 2,117 input tokens and
auditing reused 2,119, as reported by Ollama.

The same focused Bion-M 1 query completed in **221 seconds**, including one
corrective pass, versus **478 seconds** in the earlier five-call workflow. The
final pass reported 1,250 cached input tokens for review and 1,252 for audit.
These are exercised local scenarios, not general latency guarantees. Reports:
`data/live_research_check_before_prompt_reuse.json` and
`data/live_research_check_after_prompt_reuse.json`.

`generation_metrics` in research responses records provider-reported input,
cached-input and output counts plus load, prompt-evaluation and generation times.
It describes the final pass of each role; overall elapsed time also includes any
earlier passes, retrieval, and queuing. Missing provider fields remain absent.
The isolated synthetic prefix probe is recorded in `data/prefix_reuse_probe.json`.
Timing field definitions: [Ollama usage metrics](https://docs.ollama.com/api/usage).

## Checks and remaining limits

A complete local Mission Architect run of “How does microgravity affect bone loss
in mice?” executed all eight stages in **244 seconds**. It generated an audience
synthesis, verified all four selected PMID identities, and passed the exact-source
quote audit for four claims. This is one exercised scenario, not a guarantee that
every question will pass automated review. The bounded corrective loop was also
exercised in an earlier run, which remained unverified and was not cached. A
later broad Research Scientist run failed its quote audit, then hit a local-model
timeout during correction (`data/live_broad_query_check.json`). Broad synthesis
is still limited by the local 4B model and this machine's memory. The passage-ID
auditor and complete-abstract preservation were added after that run.


After those changes, a fresh focused Research Scientist query about the Bion-M 1
training-and-selection paper passed all eight stages in **478 seconds**, using
two verified papers and three server-resolved source quotes
(`data/live_research_check.json`). The live unrelated recipe question returned
no scientific finding and passed the abstention check
(`data/unsupported_query_check.json`). Full synthesis remains slow on this local
model; the retrieval timings above exclude that generation time.

- **77 automated tests pass** (December 28, 2026), covering domain counts, dataset search, feedback storage, stream errors, follow-up questions, BM25 equivalence, source identity mismatches and expiry, exact quote checks, graph retrieval of a source absent from initial rankings, cached community reuse, all five persona objectives, bounded planning, eight-stage corrective execution, score-cache invalidation and bypass, unrelated-query abstention, canonical chat source resolution, and cache isolation.
- Frontend production build and lint pass. Desktop and 390-pixel browser checks show all eight role decisions, four verified PMID badges, four supporting quotes, and no horizontal overflow or browser errors. The cached research result loaded in under one second.
- Runtime data packaging includes the PubMed identity store, community cache, expanded publication/index data, and evidence store.
- The app is prepared locally. Public hosting, domain setup, hosted inference, and production operation remain outside this local implementation.
- NASA ingestion covers publication evidence and dataset metadata. Downloading and scientifically analyzing arbitrary raw omics files is not implemented.
- Failed model generations or incomplete audits remain explicitly unverified and are not cached as successful verified research. Saved answers expire after 24 hours and are rejected earlier if a cited PubMed verification expires.

On December 28, 2026, a full browser pass on the 8 GB local Mac covered the brief, citations, review details, all four exports, feedback, live chat, literature, datasets, graph, activity, accounts, session expiry, and 390-pixel layouts, with no console errors. A fresh Mission Architect question about muscle atrophy in mice passed source checks in 113 seconds, and an unrelated recipe question was refused. Times depend heavily on free memory: an earlier fresh run that day took 220 seconds while the machine was swapping.

An earlier browser verification confirmed distinct Scientist and Mission Architect briefs, all eight role entries, visible source quotes, and no browser errors or mobile overflow. The cached Mission Architect result loaded in 0.37 seconds. The updated unsupported-query live check also passed (`data/unsupported_query_optimized_check.json`).
