"""Bounded graph traversal and real Louvain community context for hybrid RAG."""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import networkx as nx

BIO_TYPES = {'organism', 'stressor', 'gene', 'pathway', 'dataset', 'mesh_term', 'chemical'}
STOP = {'the','and','for','with','what','how','does','effects','effect','show','are','during','study','studies','from'}


class GraphRetrieval:
    def __init__(self, graph: nx.MultiDiGraph, publications: list[dict[str, Any]], cache_path: Path | None = None):
        self.graph = graph
        # The graph is a fixed retrieval snapshot until attach_graph rebuilds it.
        # NetworkX counts multigraph edges by traversing adjacency; do it once.
        self.graph_size = {'graph_nodes':graph.number_of_nodes(), 'graph_edges':graph.number_of_edges()}
        self.publications = {f"publication:{pub['id']}": pub for pub in publications if pub.get('_identity_status') != 'mismatch'}
        self.entity_nodes = [node for node, data in graph.nodes(data=True) if data.get('type') in BIO_TYPES]
        self.node_terms = {node: self.tokens(str(graph.nodes[node].get('name', node))) for node in self.entity_nodes}
        self.pub_tokens = {node: self.tokens(pub.get('title','') + ' ' + pub.get('abstract','')) for node,pub in self.publications.items()}
        self.entities_by_term = defaultdict(set)
        for node, terms in self.node_terms.items():
            for term in terms:
                self.entities_by_term[term].add(node)
        self.seed_entities = {
            node: tuple(entity for entity in graph.successors(node)
                        if graph.nodes[entity].get('type') in BIO_TYPES and graph.degree(entity) <= 500)
            for node in self.publications if node in graph
        }
        self.entity_publications = {
            entity: tuple(node for node in graph.predecessors(entity) if node in self.publications)
            for entity in self.entity_nodes
        }
        self.entity_degree = {entity: graph.in_degree(entity) for entity in self.entity_nodes}
        self.community_by_node: dict[str, int] = {}
        self.communities: dict[int, dict[str, Any]] = {}
        fingerprint = hashlib.sha256()
        fingerprint.update('|'.join(sorted(self.publications)).encode())
        for node in sorted(graph):
            fingerprint.update(node.encode())
        for a, b, relation in sorted((a,b,str(data.get('relation',''))) for a,b,data in graph.edges(data=True)):
            fingerprint.update(f'{a}|{b}|{relation}'.encode())
        self.fingerprint = fingerprint.hexdigest()
        cached = None
        if cache_path and cache_path.exists():
            try:
                payload = json.loads(cache_path.read_text())
                if payload.get('fingerprint') == self.fingerprint:
                    cached = payload
            except (OSError, ValueError):
                pass
        if cached:
            self.community_by_node = cached['assignments']
            self.communities = {int(key): value for key, value in cached['communities'].items()}
        else:
            # Metadata authors/journals are excluded: communities represent research entities.
            allowed = set(self.publications) | set(self.entity_nodes)
            network = nx.Graph(graph.subgraph(allowed))
            # High-degree generic entities can erase topical structure.
            network.remove_nodes_from([node for node in self.entity_nodes if node in network and network.degree(node) > 1000])
            parts = nx.community.louvain_communities(network, seed=42, max_level=3) if network.number_of_edges() else [{node} for node in network]
            for cid, part in enumerate(sorted(parts, key=lambda p: min(p))):
                entities = sorted((node for node in part if node in self.node_terms), key=lambda node: (-network.degree(node), node))[:8]
                self.communities[cid] = {'id': cid, 'entities': [graph.nodes[node].get('name', node) for node in entities],
                    'publication_ids': sorted(node for node in part if node in self.publications), 'method': 'Louvain on publication/entity edges'}
                for node in part:
                    self.community_by_node[node] = cid
            if cache_path:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                temporary = cache_path.with_suffix('.building')
                temporary.write_text(json.dumps({'fingerprint': self.fingerprint, 'assignments': self.community_by_node, 'communities': self.communities}))
                temporary.replace(cache_path)

    @staticmethod
    def tokens(value: str) -> set[str]:
        return {word for word in re.findall(r'[a-z0-9]+', value.lower()) if len(word) > 2 and word not in STOP}

    def search(self, query: str, seeds: list[dict[str, Any]], limit: int = 24, focus_types: list[str] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        query_terms = self.tokens(query)
        matches = []
        eligible = set().union(*(self.entities_by_term.get(term,set()) for term in query_terms)) if query_terms else set()
        for node in eligible:
            if focus_types and self.graph.nodes[node].get('type') not in focus_types:
                continue
            terms = self.node_terms[node]
            overlap = len(terms & query_terms)
            if overlap and overlap / max(len(terms), 1) >= 0.5:
                matches.append((overlap / math.log2(self.graph.degree(node) + 2), node))
        matched_entities = [node for _, node in sorted(matches, reverse=True)[:12]]
        seed_nodes = [f"publication:{pub['id']}" for pub in seeds[:6] if f"publication:{pub['id']}" in self.publications]
        # Paths are publication -> biological entity -> another publication.
        via = set(matched_entities)
        for seed in seed_nodes:
            via.update(self.seed_entities[seed])
        scores: dict[str, float] = defaultdict(float)
        path_entities: dict[str, list[str]] = defaultdict(list)
        for entity in sorted(via):
            degree = self.entity_degree[entity]
            if degree > 1500:
                continue
            weight = (2 if entity in matched_entities else 1) / math.log2(degree + 2)
            for publication in self.entity_publications[entity]:
                scores[publication] += weight
                if len(path_entities[publication]) < 4:
                    path_entities[publication].append(entity)
        votes = Counter(self.community_by_node[node] for node in seed_nodes + matched_entities if node in self.community_by_node)
        selected_communities = [cid for cid, _ in votes.most_common(3)]
        # Community candidates add recall independently of the direct neighbor walk.
        for cid in selected_communities:
            community = self.communities[cid]
            for node in community['publication_ids']:
                overlap = len(query_terms & self.pub_tokens[node])
                if overlap >= 2:
                    scores[node] += 0.15 * overlap
        ranked = sorted(scores, key=lambda node: (-scores[node], node))[:limit]
        results = [{**self.publications[node], '_graph_score': round(scores[node], 5),
                    '_graph_paths': [{'entity_id': entity, 'entity': self.graph.nodes[entity].get('name', entity),
                                      'relation': 'shares_source_entity'} for entity in path_entities[node]],
                    '_community_id': self.community_by_node.get(node)} for node in ranked]
        return results, {'matched_entities': [{'id': node, 'name': self.graph.nodes[node].get('name', node)} for node in matched_entities],
            'communities': [{key: value for key,value in self.communities[cid].items() if key != 'publication_ids'} for cid in selected_communities],
            'graph_candidates': len(results), **self.graph_size,
            'community_count': len(self.communities), 'method': 'two-hop graph expansion + Louvain community retrieval'}
