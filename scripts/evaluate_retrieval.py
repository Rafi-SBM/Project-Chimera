"""Evaluate known-paper recall, source integrity, and warmed uncached latency.

No generative models are called. Every anchor's title must first match the
canonical PubMed record, so invalid legacy citation labels cannot pass the gate.
"""
from __future__ import annotations
import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.agents.librarian import LibrarianAgent
from backend.agents.cartographer import CartographerAgent
from backend.pubmed import article_identity_matches


def evaluate(librarian, dataset, limit=8):
    known = {str(pub['pmid']):pub for pub in librarian.get_all_publications()}
    for case in dataset['cases']:
        for pmid in case['pmids']:
            if pmid not in known or not article_identity_matches(known[pmid], librarian._pubmed_metadata.get(pmid, {})):
                raise ValueError(f'Unverified benchmark anchor: {case["id"]}: PMID {pmid}')
    rows = []
    for case in dataset['cases'] + dataset.get('negative_controls', []):
        start = time.perf_counter()
        result = librarian.hybrid_search(case['query'], limit=limit, use_cache=False)
        elapsed = (time.perf_counter()-start)*1000
        pubs = result['results']
        ids = [str(pub.get('pmid','')) for pub in pubs]
        expected = case.get('pmids', [])
        ranks = [ids.index(pmid)+1 for pmid in expected if pmid in ids]
        row = {'id':case['id'],'query':case['query'],'pmids':ids,
               'expected_pmids':expected,'anchor_hit': bool(ranks) if expected else None,
               'reciprocal_rank':1/min(ranks) if ranks else 0,
               'identity_mismatches':sum(not article_identity_matches(pub,librarian._pubmed_metadata.get(str(pub.get('pmid','')),{})) for pub in pubs),
               'top_reranker_score':result['metadata'].get('best_reranker_score'),
               'abstained':not pubs,
               'uncached_ms':round(elapsed,3),'timings':result['metadata'].get('timings',{})}
        rows.append(row)
        print(f'{case["id"]}: hit={row["anchor_hit"]} top_score={row["top_reranker_score"]} {elapsed:.1f}ms', flush=True)
    positives = [row for row in rows if row['expected_pmids']]
    return {'measured_at':datetime.now(timezone.utc).isoformat(),'scope':dataset['scope'],
            'limit':limit,'known_paper_cases':len(positives),'negative_controls':len(rows)-len(positives),
            'anchor_hit_rate':sum(row['anchor_hit'] for row in positives)/len(positives),
            'mrr':statistics.mean(row['reciprocal_rank'] for row in positives),
            'identity_mismatches':sum(row['identity_mismatches'] for row in rows),
            'negative_controls_rejected':sum(row['abstained'] for row in rows if not row['expected_pmids']),
            'median_uncached_ms':statistics.median(row['uncached_ms'] for row in rows),
            'corpus':librarian.get_statistics(),'cases':rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',default='tests/eval/retrieval_cases.json')
    parser.add_argument('--output',default='data/retrieval_quality_report.json')
    parser.add_argument('--limit',type=int,default=8)
    args = parser.parse_args()
    librarian = LibrarianAgent();librarian.load_publications()
    graph = CartographerAgent();graph.build_graph(librarian.get_all_publications(),librarian.get_all_datasets())
    librarian.attach_graph(graph.knowledge_graph.graph)
    librarian.hybrid_search('microgravity bone loss',limit=args.limit,use_cache=False)
    report = evaluate(librarian,json.loads((ROOT/args.dataset).read_text()),args.limit)
    report['graph_nodes'] = graph.knowledge_graph.graph.number_of_nodes()
    report['graph_edges'] = graph.knowledge_graph.graph.number_of_edges()
    report['graph_communities'] = len(librarian.graph_retrieval.communities)
    (ROOT/args.output).write_text(json.dumps(report,indent=2)+'\n')
    passed = (report['anchor_hit_rate'] >= 0.9 and report['identity_mismatches'] == 0
              and report['negative_controls_rejected'] == report['negative_controls'])
    print('Known-paper retrieval gate:', 'PASS' if passed else 'FAIL',flush=True)
    return 0 if passed else 1

if __name__=='__main__':
    raise SystemExit(main())
