#!/usr/bin/env python3
"""
End-to-End Evaluation & Benchmarking Harness for Project Chimera.
Powered by Langfuse Observability.

Evaluates:
1. Retrieval Hit Rate / Context Recall across NASA OSDR Publications
2. Evidence Grounding & Faithfulness (Reflexion Score)
3. Domain Concept Coverage & Relevancy
4. End-to-End Latency & Agent Execution Metrics
5. Schema Integrity & Anti-Hallucination Conformance

Outputs summary tables and pushes experiment scores to Langfuse Cloud.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from typing import Any, Dict, List

# Add project root and backend to python path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv
load_dotenv()

from backend.agents.orchestrator import OrchestratorAgent
from backend.telemetry import telemetry


def _to_float(val: Any) -> float:
    """Safely convert any metric value to float, defaulting to 0.0."""
    if val is None or isinstance(val, bool):
        return 0.0
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.0


def compute_concept_coverage(text: str, ground_truth_concepts: List[str]) -> float:
    """Calculate the ratio of ground truth concepts mentioned in the synthesized brief."""
    if not ground_truth_concepts:
        return 1.0
    text_lower = text.lower()
    matches = sum(1 for concept in ground_truth_concepts if concept.lower() in text_lower)
    return round(matches / len(ground_truth_concepts), 3)


def compute_retrieval_hit_rate(evidence: List[Dict[str, Any]], expected_keywords: List[str]) -> float:
    """Verify if the expected publication keywords were retrieved in top-k evidence."""
    if not expected_keywords:
        return 1.0
    all_evidence_titles = " ".join([item.get("title", "") for item in evidence]).lower()
    matches = sum(1 for kw in expected_keywords if kw.lower() in all_evidence_titles)
    return round(matches / len(expected_keywords), 3)


async def run_benchmark(
    dataset_path: str,
    sample_size: int = 0,
    domain_filter: str = "",
    persona: str = "Research Scientist",
) -> int:
    print("\n" + "=" * 75)
    print("🚀 PROJECT CHIMERA: NASA SPACE BIOLOGY EVALUATION HARNESS")
    print("=" * 75)

    if not os.path.exists(dataset_path):
        print(f"❌ Error: Dataset file not found at {dataset_path}")
        return 1

    with open(dataset_path, "r") as f:
        benchmarks = json.load(f)

    if domain_filter:
        benchmarks = [b for b in benchmarks if domain_filter.lower() in b.get("domain", "").lower()]

    if sample_size > 0:
        benchmarks = benchmarks[:sample_size]

    print(f"📋 Loaded {len(benchmarks)} benchmark scenarios from {dataset_path}")
    print(f"📡 Langfuse Observability: {'ENABLED (https://cloud.langfuse.com)' if telemetry.enabled else 'DISABLED'}")
    print(f"👤 Evaluation Persona: {persona}\n")

    orchestrator = OrchestratorAgent()
    print("⏳ Initializing knowledge base and building graph...")
    init_res = orchestrator.initialize_knowledge_base()
    print(f"✅ Knowledge base initialized: {init_res.get('status')}\n")

    results = []
    total_start = time.time()

    for idx, item in enumerate(benchmarks, start=1):
        test_id = item.get("id", f"TEST-{idx}")
        domain = item.get("domain", "General")
        question = item.get("question", "")
        ground_truth_concepts = item.get("ground_truth_concepts", [])
        expected_keywords = item.get("expected_publication_keywords", [])

        print(f"[{idx}/{len(benchmarks)}] Running {test_id} ({domain})...")
        print(f"    Query: \"{question}\"")

        start_t = time.time()
        session_id = f"eval-harness-{test_id.lower()}"

        try:
            response = await orchestrator.process_query(
                query=question,
                persona=persona,
                session_id=session_id,
            )
            elapsed_ms = round((time.time() - start_t) * 1000, 1)

            if not response.get("success"):
                print(f"    ❌ Execution Failed: {response.get('error')}")
                results.append({
                    "id": test_id,
                    "domain": domain,
                    "success": False,
                    "elapsed_ms": elapsed_ms,
                    "retrieval_hit_rate": 0.0,
                    "concept_coverage": 0.0,
                    "grounding_score": 0.0,
                    "trace_id": None,
                })
                continue

            brief = response.get("brief", {})
            consensus = brief.get("consensus", "")
            evidence = response.get("evidence", [])
            audit = response.get("audit", {})
            trace_id = response.get("trace_id")

            # Metrics
            hit_rate = compute_retrieval_hit_rate(evidence, expected_keywords)
            concept_cov = compute_concept_coverage(consensus, ground_truth_concepts)
            grounding_score = float(audit.get("grounding_score", 0.0))

            # Push harness evaluation scores directly to Langfuse
            if telemetry.enabled and trace_id:
                telemetry.record_score("eval_retrieval_hit_rate", hit_rate, trace_id=trace_id)
                telemetry.record_score("eval_concept_coverage", concept_cov, trace_id=trace_id)
                telemetry.record_score("eval_latency_ms", elapsed_ms, trace_id=trace_id)
                telemetry.record_score("eval_grounding_score", grounding_score, trace_id=trace_id)

            print(f"    ✅ Completed in {elapsed_ms}ms | Hit Rate: {int(hit_rate*100)}% | Concept Cov: {int(concept_cov*100)}% | Grounding: {grounding_score}")

            results.append({
                "id": test_id,
                "domain": domain,
                "success": True,
                "elapsed_ms": elapsed_ms,
                "retrieval_hit_rate": hit_rate,
                "concept_coverage": concept_cov,
                "grounding_score": grounding_score,
                "trace_id": trace_id,
            })

        except Exception as exc:
            print(f"    ❌ Exception: {exc}")
            results.append({
                "id": test_id,
                "domain": domain,
                "success": False,
                "elapsed_ms": 0,
                "retrieval_hit_rate": 0.0,
                "concept_coverage": 0.0,
                "grounding_score": 0.0,
                "trace_id": None,
            })

    telemetry.flush()
    total_time = round(time.time() - total_start, 2)

    # Summary Statistics
    successful_runs = [r for r in results if r["success"]]
    pass_rate = round((len(successful_runs) / len(results)) * 100, 1) if results else 0.0
    avg_latency = round(sum(_to_float(r.get("elapsed_ms")) for r in successful_runs) / len(successful_runs), 1) if successful_runs else 0.0
    avg_hit_rate = round(sum(_to_float(r.get("retrieval_hit_rate")) for r in successful_runs) / len(successful_runs), 3) if successful_runs else 0.0
    avg_concept_cov = round(sum(_to_float(r.get("concept_coverage")) for r in successful_runs) / len(successful_runs), 3) if successful_runs else 0.0
    avg_grounding = round(sum(_to_float(r.get("grounding_score")) for r in successful_runs) / len(successful_runs), 3) if successful_runs else 0.0

    print("\n" + "=" * 75)
    print("📊 EVALUATION HARNESS BENCHMARK RESULTS")
    print("=" * 75)
    print(f"• Scenarios Tested:        {len(results)}")
    print(f"• Pipeline Pass Rate:      {pass_rate}% ({len(successful_runs)}/{len(results)})")
    print(f"• Avg Execution Latency:   {avg_latency} ms")
    print(f"• Avg Retrieval Hit Rate:  {round(avg_hit_rate * 100, 1)}%")
    print(f"• Avg Concept Coverage:    {round(avg_concept_cov * 100, 1)}%")
    print(f"• Avg Evidence Grounding:  {round(avg_grounding * 100, 1)}%")
    print(f"• Total Benchmark Runtime: {total_time} s")
    print("=" * 75)

    # Quality Gate Thresholds for CI/CD
    failed_reasons = []
    if pass_rate < 90.0:
        failed_reasons.append(f"Pass rate {pass_rate}% is below threshold 90%")
    if avg_grounding < 0.70:
        failed_reasons.append(f"Average grounding score {avg_grounding} is below threshold 0.70")
    if avg_hit_rate < 0.50:
        failed_reasons.append(f"Average retrieval hit rate {avg_hit_rate} is below threshold 0.50")

    if failed_reasons:
        print("\n❌ CI/CD QUALITY GATE: FAILED")
        for reason in failed_reasons:
            print(f"   └─ {reason}")
        return 1
    else:
        print("\n✅ CI/CD QUALITY GATE: PASSED (All thresholds satisfied)")
        return 0


def main():
    parser = argparse.ArgumentParser(description="Run Project Chimera Evaluation Harness")
    parser.add_argument(
        "--dataset",
        type=str,
        default=os.path.join(ROOT_DIR, "tests", "eval", "golden_dataset.json"),
        help="Path to golden benchmark dataset JSON",
    )
    parser.add_argument("--sample", "--sample-size", type=int, default=0, help="Number of samples to run (0 for all)")
    parser.add_argument("--domain", type=str, default="", help="Filter by space biology domain")
    parser.add_argument("--persona", type=str, default="Research Scientist", help="User persona to test")
    args = parser.parse_args()

    exit_code = asyncio.run(run_benchmark(
        dataset_path=args.dataset,
        sample_size=args.sample,
        domain_filter=args.domain,
        persona=args.persona,
    ))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
