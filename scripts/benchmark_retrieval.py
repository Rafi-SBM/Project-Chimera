#!/usr/bin/env python3
"""Measure warmed retrieval latency and write a reproducible JSON report.

This measures retrieval itself, not LLM synthesis or HTTP overhead. Hybrid
latency includes reciprocal-rank fusion and the configured cross-encoder when
reranking is enabled.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.librarian import LibrarianAgent
from backend.agents.cartographer import CartographerAgent
from datetime import datetime, timezone


QUERIES = [
    "radiation oxidative stress",
    "microgravity bone loss",
    "plant photosynthesis spaceflight",
    "muscle atrophy",
    "cardiovascular system mice",
    "immune response microgravity",
]


def percentile(values: List[float], quantile: float) -> float:
    if len(values) < 2:
        return values[0] if values else 0.0
    return statistics.quantiles(values, n=100, method="inclusive")[int(quantile * 100) - 1]


def summarize(values: List[float]) -> Dict[str, float | int]:
    return {
        "samples": len(values),
        "min_ms": round(min(values), 3) if values else 0.0,
        "p50_ms": round(statistics.median(values), 3) if values else 0.0,
        "p95_ms": round(percentile(values, 0.95), 3) if values else 0.0,
        "mean_ms": round(statistics.mean(values), 3) if values else 0.0,
        "max_ms": round(max(values), 3) if values else 0.0,
    }


def measure(fn: Callable[[str], object], queries: List[str], iterations: int) -> List[float]:
    samples: List[float] = []
    for _ in range(iterations):
        for query in queries:
            started = time.perf_counter()
            fn(query)
            samples.append((time.perf_counter() - started) * 1000)
    return samples


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=5, help="Passes over the fixed query set")
    parser.add_argument("--limit", type=int, default=20, help="Results requested from each stage")
    parser.add_argument("--output", default="data/retrieval_benchmark.json")
    args = parser.parse_args()
    if args.iterations < 1 or args.limit < 1:
        parser.error("--iterations and --limit must be positive")

    librarian = LibrarianAgent()
    librarian.load_publications()
    cartographer = CartographerAgent()
    cartographer.build_graph(librarian.get_all_publications(), librarian.get_all_datasets())
    librarian.attach_graph(cartographer.knowledge_graph.graph)

    # Warm model and index paths before collecting measurements.
    for query in QUERIES[:2]:
        librarian.bm25_search(query, limit=args.limit)
        librarian.semantic_search(query, limit=args.limit)
        librarian.hybrid_search(query, limit=args.limit)

    stages = {
        "bm25": measure(lambda query: librarian.bm25_search(query, limit=args.limit), QUERIES, args.iterations),
        "semantic_faiss": measure(lambda query: librarian.semantic_search(query, limit=args.limit), QUERIES, args.iterations),
        "uncached_graph_hybrid_rerank": measure(lambda query: librarian.hybrid_search(query, limit=args.limit, use_cache=False), QUERIES, args.iterations),
    }
    for query in QUERIES:
        librarian.hybrid_search(query, limit=args.limit, use_cache=False, use_score_cache=True)
    stages["hybrid_with_cached_reranker_scores"] = measure(
        lambda query: librarian.hybrid_search(query, limit=args.limit, use_cache=False, use_score_cache=True), QUERIES, args.iterations)
    for query in QUERIES:
        librarian.hybrid_search(query, limit=args.limit)
    stages["retrieval_cache_hit"] = measure(lambda query: librarian.hybrid_search(query, limit=args.limit), QUERIES, args.iterations)
    stats = librarian.get_statistics()
    report = {
        "benchmark": "Project Chimera complete graph-hybrid retrieval",
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "cache_policy": "Uncached stage bypasses result AND reranker-score caches. Score reuse and full result hits are separate stages.",
        "graph_nodes": cartographer.knowledge_graph.graph.number_of_nodes(),
        "graph_edges": cartographer.knowledge_graph.graph.number_of_edges(),
        "graph_communities": len(librarian.graph_retrieval.communities),
        "reranker_candidate_limit": librarian.settings.reranker_candidate_limit,
        "reranker_max_length": librarian.settings.reranker_max_length,
        "corpus_size": stats.get("total_publications", 0),
        "bm25_documents": stats.get("bm25_documents", 0),
        "semantic_search_enabled": stats.get("semantic_search_enabled", False),
        "reranking_enabled": stats.get("reranking_enabled", False),
        "iterations": args.iterations,
        "queries": QUERIES,
        "limit": args.limit,
        "environment": {
            "python": platform.python_version(),
            "embedding_device": librarian.settings.embedding_device,
            "reranker_device": "cpu",
            "platform": platform.platform(),
        },
        "stages": {name: summarize(values) for name, values in stages.items()},
    }

    output_path = ROOT / args.output
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report["sub_50_ms_uncached_p95"] = report["stages"]["uncached_graph_hybrid_rerank"]["p95_ms"] < 50
    report["sub_50_ms_cache_p95"] = report["stages"]["retrieval_cache_hit"]["p95_ms"] < 50
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"Corpus: {report['corpus_size']} publications | BM25 documents: {report['bm25_documents']}")
    print(f"Reranking enabled: {report['reranking_enabled']}")
    print("stage                 samples    p50 ms    p95 ms    mean ms    max ms")
    for name, summary in report["stages"].items():
        print(
            f"{name:<22} {summary['samples']:>7} {summary['p50_ms']:>10.2f}"
            f" {summary['p95_ms']:>10.2f} {summary['mean_ms']:>10.2f} {summary['max_ms']:>10.2f}"
        )
    print(f"Report: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
