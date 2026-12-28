#!/usr/bin/env python3
"""
Project Chimera: 20-Query Batch Test via Gateway Cloud Endpoint
Executes 20 diverse space biology queries through the full agent pipeline.
"""
import os
import sys
import json
import time
import asyncio

# Add project root and backend to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'backend')))

from backend.agents.orchestrator import OrchestratorAgent
from backend.config import get_settings

TEST_QUERIES = [
    "What are the molecular mechanisms driving muscle atrophy in rodents during spaceflight?",
    "How does high-LET space radiation induce complex DNA double-strand breaks in hematopoietic cells?",
    "What role do statoliths and PIN auxin efflux carriers play in Arabidopsis root gravitropism in microgravity?",
    "What physiological factors contribute to Spaceflight-Associated Neuro-ocular Syndrome (SANS) in astronauts?",
    "How does microgravity affect osteoblast differentiation and osteoclast-mediated bone resorption?",
    "How does spaceflight impact human T-cell activation and cytokine production?",
    "What mitochondrial metabolic alterations and oxidative phosphorylation defects occur during space missions?",
    "How does cephalic fluid shift alter cardiovascular remodeling and arterial compliance in microgravity?",
    "Does microgravity increase bacterial virulence and biofilm thickness in pathogens like Pseudomonas and Salmonella?",
    "What epigenetic DNA methylation alterations were observed in the NASA Twins Study during extended spaceflight?",
    "How does long-duration spaceflight induce retinal apoptosis and microvascular changes in rodent models?",
    "What explains the transient telomere elongation observed in astronauts during spaceflight and rapid shortening upon return?",
    "How does spaceflight alter the human and rodent gut microbiome composition and short-chain fatty acid metabolism?",
    "What are the effects of microgravity on vascular endothelial cell nitric oxide synthase (eNOS) and barrier integrity?",
    "What mechanisms increase renal stone formation risk and calcium excretion in astronauts?",
    "How does orbital flight disrupt circadian rhythms, melatonin synthesis, and clock gene expression?",
    "What causes spaceflight anemia, and how does microgravity accelerate hemolysis and splenic erythrocyte clearance?",
    "How does prolonged microgravity affect brain ventricular volume and cerebrospinal fluid redistribution?",
    "How do spaceflight and simulated weightlessness alter plant cell wall remodeling and XTH gene expression?",
    "What is the comparative efficacy of resistive exercise (ARED) versus bisphosphonates for preserving bone density in space?"
]

async def run_20_queries():
    print("=" * 70)
    print("PROJECT CHIMERA: 20-QUERY GATEWAY TEST EXECUTION")
    print("=" * 70)
    
    settings = get_settings()
    print(f"Gateway URL: {settings.omniroute_base_url}")
    print(f"Gateway Model: {settings.omniroute_model}")
    print(f"Provider: {settings.llm_provider}\n")
    
    orchestrator = OrchestratorAgent()
    init_res = orchestrator.initialize_knowledge_base()
    print(f"Knowledge Base Initialized: {init_res.get('status')}\n")
    
    results = []
    
    for idx, query in enumerate(TEST_QUERIES, 1):
        print(f"[{idx}/20] Processing Query: {query}")
        start_t = time.time()
        
        try:
            res = await orchestrator.process_query(
                query=query,
                persona="Research Scientist"
            )
            elapsed_ms = round((time.time() - start_t) * 1000, 2)
            
            brief = res.get("brief", {})
            evidence = res.get("evidence", [])
            analysis_meta = res.get("analysis_metadata", {})
            
            query_result = {
                "query_number": idx,
                "query": query,
                "elapsed_ms": elapsed_ms,
                "confidence": brief.get("confidence", "Unknown"),
                "consensus": brief.get("consensus", ""),
                "contradictions": brief.get("contradictions", ""),
                "knowledge_gaps": brief.get("knowledge_gaps", ""),
                "evidence_count": len(evidence),
                "evidence_samples": [
                    {"title": e.get("title"), "url": e.get("url"), "year": e.get("year")}
                    for e in evidence[:5]
                ],
                "highlighted_concepts": res.get("highlighted_concepts", [])
            }
            results.append(query_result)
            print(f"  -> Done in {elapsed_ms}ms | Confidence: {brief.get('confidence')} | Evidence count: {len(evidence)}")
            
        except Exception as e:
            print(f"  -> ERROR on query {idx}: {e}")
            results.append({
                "query_number": idx,
                "query": query,
                "error": str(e)
            })
            
        # Small cooldown between requests
        await asyncio.sleep(1.5)
        
    out_file = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data', 'gateway_20_queries_output.json'))
    with open(out_file, 'w') as f:
        json.dump(results, f, indent=2)
        
    print(f"\nAll 20 queries completed and saved to {out_file}!")

if __name__ == "__main__":
    asyncio.run(run_20_queries())
