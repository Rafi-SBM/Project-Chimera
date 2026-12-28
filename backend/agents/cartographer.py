# cartographer agent builds a graph connecting subjects and stressors from papers
from typing import List, Dict, Any, Set, Tuple, Optional
from collections import defaultdict
import time

from backend.config import get_settings
from backend.knowledge_graph import BiologicalKnowledgeGraph


class CartographerAgent:
    # tracks relationships between organisms, space stressors, and publications
    
    def __init__(self):
        self.name = "The Cartographer"
        self.role = "Knowledge Graph Architect"
        
        # Core graph structures with inverted indices
        self.graph = {
            'publications': {},
            'subjects': defaultdict(list),  # subject -> [pub_ids]
            'stressors': defaultdict(list),  # stressor -> [pub_ids]
            'connections': defaultdict(list)  # (subject, stressor) -> [pub_ids]
        }
        
        # Performance optimization caches
        self.cached_stats = None
        self.subject_index = {}  # Normalized subject -> canonical form
        self.stressor_index = {}  # Normalized stressor -> canonical form
        self.is_initialized = False
        self.build_time = 0
        self.settings = get_settings()
        self.knowledge_graph = BiologicalKnowledgeGraph()
    
    def log(self, message: str) -> str:
        """Format log message with agent identity"""
        return f"[{self.name}] {message}"
    
    def build_graph(self, publications: List[Dict[str, Any]], datasets: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """
        Build knowledge graph from publications with millisecond-level performance
        
        **OPTIMIZATIONS:**
        - Batch indexing for faster graph construction
        - Normalized entity names for fuzzy matching
        - Pre-computed statistics
        
        Args:
            publications: List of publication dictionaries from Librarian
            
        Returns:
            Graph statistics with build time
        """
        start_time = time.time()

        # Rebuilds are deterministic and must not retain entities from a prior
        # corpus snapshot.
        self.graph['publications'].clear()
        self.graph['subjects'].clear()
        self.graph['stressors'].clear()
        self.graph['connections'].clear()
        self.subject_index.clear()
        self.stressor_index.clear()
        
        for pub in publications:
            record_id = pub.get('id')
            pub_id = str(record_id) if record_id is not None and str(record_id).strip() else (pub.get('pmid', '') or pub.get('title', '')[:50])
            
            # Store publication
            self.graph['publications'][pub_id] = pub
            
            # Index by subjects with normalization
            for subject in pub.get('subjects', []):
                normalized = subject.lower().strip()
                self.subject_index[normalized] = subject
                self.graph['subjects'][subject].append(pub_id)
            
            # Index by stressors with normalization
            for stressor in pub.get('stressors', []):
                normalized = stressor.lower().strip()
                self.stressor_index[normalized] = stressor
                self.graph['stressors'][stressor].append(pub_id)
            
            # Create subject-stressor connections
            for subject in pub.get('subjects', []):
                for stressor in pub.get('stressors', []):
                    key = (subject, stressor)
                    self.graph['connections'][key].append(pub_id)

        typed_graph_stats = self.knowledge_graph.build(publications, datasets=datasets or [])
        neo4j_sync = {'status': 'disabled'}
        if self.settings.neo4j_sync_on_build:
            neo4j_sync = self._sync_neo4j_if_configured()
        
        # Cache statistics for instant retrieval
        self.build_time = (time.time() - start_time) * 1000  # Convert to ms
        self.is_initialized = True
        self.cached_stats = {
            'total_publications': len(self.graph['publications']),
            'unique_subjects': len(self.graph['subjects']),
            'unique_stressors': len(self.graph['stressors']),
            'connections': len(self.graph['connections']),
            'build_time_ms': round(self.build_time, 2),
            'avg_subjects_per_pub': round(
                sum(len(pub.get('subjects', [])) for pub in self.graph['publications'].values()) / 
                max(len(self.graph['publications']), 1), 2
            ),
            'avg_stressors_per_pub': round(
                sum(len(pub.get('stressors', [])) for pub in self.graph['publications'].values()) / 
                max(len(self.graph['publications']), 1), 2
            ),
            'graph_backend': typed_graph_stats['backend'],
            'graph_nodes': typed_graph_stats['nodes'],
            'graph_edges': typed_graph_stats['edges'],
            'graph_node_types': typed_graph_stats['node_types'],
            'graph_edge_types': typed_graph_stats['edge_types'],
            'neo4j_sync': neo4j_sync,
        }
        
        return self.cached_stats

    def _sync_neo4j_if_configured(self) -> Dict[str, Any]:
        """Persist to Neo4j only when explicitly enabled and configured."""
        import os

        uri = os.getenv('NEO4J_URI', '').strip()
        username = os.getenv('NEO4J_USERNAME', '').strip()
        password = os.getenv('NEO4J_PASSWORD', '')
        if not all((uri, username, password)):
            return {'status': 'skipped', 'reason': 'NEO4J_URI/NEO4J_USERNAME/NEO4J_PASSWORD not configured'}
        try:
            return self.knowledge_graph.persist_to_neo4j(
                uri,
                username,
                password,
                database=self.settings.neo4j_database or None,
            )
        except Exception as exc:
            self.log(f'Neo4j sync failed; retaining local NetworkX graph: {exc}')
            return {'status': 'failed', 'error': str(exc)}
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get cached graph statistics in <5ms"""
        if self.cached_stats:
            return self.cached_stats
        return {
            'total_publications': len(self.graph['publications']),
            'unique_subjects': len(self.graph['subjects']),
            'unique_stressors': len(self.graph['stressors']),
            'connections': len(self.graph['connections']),
            **self.knowledge_graph.stats(),
        }

    def query_typed_graph(self, entity_type: Optional[str] = None, name: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        """Query the typed NetworkX graph without exposing its internal object."""
        return self.knowledge_graph.query(entity_type=entity_type, name=name, limit=limit)
    
    def query_by_subject(self, subject: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Find all publications studying a specific subject in <10ms
        Supports fuzzy matching via normalized index
        """
        # Try exact match first
        pub_ids = self.graph['subjects'].get(subject, [])
        
        # Try normalized match if no exact match
        if not pub_ids:
            normalized = subject.lower().strip()
            canonical = self.subject_index.get(normalized)
            if canonical:
                pub_ids = self.graph['subjects'].get(canonical, [])
        
        # Apply limit if specified
        if limit:
            pub_ids = pub_ids[:limit]
            
        return [self.graph['publications'][pid] for pid in pub_ids if pid in self.graph['publications']]
    
    def query_by_stressor(self, stressor: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Find all publications applying a specific stressor in <10ms
        Supports fuzzy matching via normalized index
        """
        # Try exact match first
        pub_ids = self.graph['stressors'].get(stressor, [])
        
        # Try normalized match if no exact match
        if not pub_ids:
            normalized = stressor.lower().strip()
            canonical = self.stressor_index.get(normalized)
            if canonical:
                pub_ids = self.graph['stressors'].get(canonical, [])
        
        # Apply limit if specified
        if limit:
            pub_ids = pub_ids[:limit]
            
        return [self.graph['publications'][pid] for pid in pub_ids if pid in self.graph['publications']]
    
    def query_connection(self, subject: str, stressor: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Find publications studying a specific subject under a specific stressor in <10ms
        """
        pub_ids = self.graph['connections'].get((subject, stressor), [])
        
        # Apply limit if specified
        if limit:
            pub_ids = pub_ids[:limit]
            
        return [self.graph['publications'][pid] for pid in pub_ids if pid in self.graph['publications']]
    
    def find_related_subjects(self, subject: str) -> List[Tuple[str, int]]:
        """
        Find subjects that appear in similar research contexts
        
        Returns:
            List of (subject, shared_publications_count) tuples
        """
        # Get all publications for this subject
        target_pubs = set(self.graph['subjects'].get(subject, []))
        
        related = defaultdict(int)
        for other_subject, pub_ids in self.graph['subjects'].items():
            if other_subject != subject:
                overlap = len(target_pubs.intersection(set(pub_ids)))
                if overlap > 0:
                    related[other_subject] = overlap
        
        return sorted(related.items(), key=lambda x: x[1], reverse=True)
    
    def get_stressor_coverage(self) -> Dict[str, int]:
        """Get publication count for each stressor"""
        return {stressor: len(pubs) for stressor, pubs in self.graph['stressors'].items()}
    
    def get_subject_coverage(self) -> Dict[str, int]:
        """Get publication count for each subject"""
        return {subject: len(pubs) for subject, pubs in self.graph['subjects'].items()}
    
    def get_graph_stats(self) -> Dict[str, Any]:
        """Get comprehensive graph statistics"""
        return {
            'publications': len(self.graph['publications']),
            'subjects': len(self.graph['subjects']),
            'stressors': len(self.graph['stressors']),
            'subject_stressor_pairs': len(self.graph['connections']),
            'datasets': self.knowledge_graph.stats().get('datasets', 0),
            'graph_backend': self.knowledge_graph.stats().get('backend', 'networkx'),
            'graph_nodes': self.knowledge_graph.stats().get('nodes', 0),
            'graph_edges': self.knowledge_graph.stats().get('edges', 0),
            'graph_node_types': self.knowledge_graph.stats().get('node_types', {}),
            'graph_edge_types': self.knowledge_graph.stats().get('edge_types', {}),
            'top_subjects': sorted(
                [(s, len(p)) for s, p in self.graph['subjects'].items()],
                key=lambda x: x[1],
                reverse=True
            )[:5],
            'top_stressors': sorted(
                [(s, len(p)) for s, p in self.graph['stressors'].items()],
                key=lambda x: x[1],
                reverse=True
            )[:5]
        }
