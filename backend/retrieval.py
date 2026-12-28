"""
Hybrid retrieval and reranking utilities.
"""
from __future__ import annotations

from collections import defaultdict
from collections import OrderedDict
import hashlib
import math
import threading
import time
from typing import Any, Dict, List, Sequence, Tuple
import re

from backend.config import get_settings

try:
    from sentence_transformers import CrossEncoder
except Exception:  # pragma: no cover - optional runtime dependency path
    CrossEncoder = None  # type: ignore


class HybridRetrievalService:
    """Fuse keyword and semantic search, then rerank the candidates."""

    def __init__(self):
        self.settings = get_settings()
        self.enable_reranking = self.settings.enable_reranking and CrossEncoder is not None
        self.reranker_model_name = self.settings.reranker_model
        self._reranker = None
        self._reranker_lock = threading.Lock()
        self._score_cache: OrderedDict[tuple[str, str], float] = OrderedDict()
        self._score_cache_lock = threading.Lock()

    def retrieve(
        self,
        *,
        query: str,
        semantic_results: Sequence[Dict[str, Any]],
        keyword_results: Sequence[Dict[str, Any]],
        phrase_results: Sequence[Dict[str, Any]],
        limit: int = 20,
        graph_results: Sequence[Dict[str, Any]] = (),
        use_cache: bool = True,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Run reciprocal-rank fusion and optional reranking."""
        started = time.perf_counter()
        fused = self._fuse_rankings(
            query=query,
            result_sets={
                "semantic": list(semantic_results),
                "keyword": list(keyword_results),
                "phrase": list(phrase_results),
                "graph": list(graph_results),
            },
        )

        fusion_ms = (time.perf_counter() - started) * 1000
        top_candidates = fused[:max(limit, self.settings.reranker_candidate_limit)]
        rerank_start = time.perf_counter()
        reranked = self._rerank(query, top_candidates, limit=limit, use_cache=use_cache)
        scored = [doc for doc in reranked if '_reranker_score' in doc]
        minimum = self.settings.reranker_min_score
        if scored and minimum is not None:
            reranked = [doc for doc in reranked if float(doc['_reranker_score']) >= minimum]

        metadata = {
            "strategy": ("graph_rrf_rerank" if self.enable_reranking else "graph_rrf") if graph_results else ("hybrid_rrf_rerank" if self.enable_reranking else "hybrid_rrf"),
            "graph_candidates": len(graph_results),
            "reranked_candidates": len(top_candidates) if scored else 0,
            "reranker_cache_hits": sum(bool(doc.get('_reranker_cache_hit')) for doc in scored),
            "best_reranker_score": max((doc['_reranker_score'] for doc in scored), default=None),
            "minimum_reranker_score": minimum if scored else None,
            "relevance_rejections": len(scored)-len(reranked) if scored else 0,
            "rejection_reason": 'No sufficiently relevant sources passed the retrieval check' if scored and not reranked else None,
            "timings": {"fusion_ms": fusion_ms, "rerank_ms": (time.perf_counter()-rerank_start)*1000},
            "semantic_candidates": len(semantic_results),
            "keyword_candidates": len(keyword_results),
            "phrase_candidates": len(phrase_results),
            "fused_candidates": len(fused),
            "returned": len(reranked),
            "reranking_enabled": self.enable_reranking,
        }
        return reranked, metadata

    def _fuse_rankings(
        self,
        *,
        query: str,
        result_sets: Dict[str, List[Dict[str, Any]]],
        k: int = 60,
    ) -> List[Dict[str, Any]]:
        query_terms = self._tokenize(query)
        scores: Dict[str, float] = defaultdict(float)
        docs: Dict[str, Dict[str, Any]] = {}

        for source_name, results in result_sets.items():
            for rank, doc in enumerate(results, start=1):
                if doc.get('_identity_status') == 'mismatch' or doc.get('identity_verification', {}).get('status') in {'mismatch', 'not_found'}:
                    continue
                doc_id = self._doc_id(doc)
                sources = set(docs.get(doc_id, {}).get("_retrieval_sources", set()))
                docs[doc_id] = dict(doc)
                docs[doc_id]["_retrieval_sources"] = sources
                scores[doc_id] += 1.0 / (k + rank)
                docs[doc_id].setdefault("_retrieval_sources", set()).add(source_name)

        for doc_id, doc in docs.items():
            text = f"{doc.get('title', '')} {doc.get('abstract', '')}".lower()
            lexical_overlap = sum(1 for term in query_terms if term in text)
            subject_overlap = sum(
                1
                for subject in doc.get("subjects", [])
                if any(term in subject.lower() for term in query_terms)
            )
            scores[doc_id] += lexical_overlap * 0.02
            scores[doc_id] += subject_overlap * 0.05
            doc["_hybrid_score"] = round(scores[doc_id], 6)
            doc["_retrieval_sources"] = sorted(doc["_retrieval_sources"])

        ranked_ids = sorted(scores.keys(), key=lambda doc_id: scores[doc_id], reverse=True)
        return [docs[doc_id] for doc_id in ranked_ids]

    def _rerank(self, query: str, candidates: Sequence[Dict[str, Any]], limit: int, *, use_cache: bool = True) -> List[Dict[str, Any]]:
        if not candidates:
            return []

        if not self.enable_reranking:
            return list(candidates[:limit])

        # Avoid loading the cross-encoder for a title-only result set; its
        # score would not be meaningful without source text.
        if not any(str(candidate.get("abstract", "")).strip() for candidate in candidates):
            return list(candidates[:limit])

        try:
            texts = [self._doc_text(candidate) for candidate in candidates]
            keys = [(query, hashlib.sha256(text.encode()).hexdigest()) for text in texts]
            scores = [None] * len(candidates)
            cache_hits = [False] * len(candidates)
            if use_cache:
                with self._score_cache_lock:
                    for i, key in enumerate(keys):
                        if key in self._score_cache:
                            scores[i] = self._score_cache[key]
                            cache_hits[i] = True
                            self._score_cache.move_to_end(key)
            missing = [i for i, score in enumerate(scores) if score is None]
            if missing:
                reranker = self._get_reranker()
                predicted = reranker.predict([(query, texts[i]) for i in missing], batch_size=8, show_progress_bar=False)
                if len(predicted) != len(missing) or not all(math.isfinite(float(score)) for score in predicted):
                    raise ValueError('Reranker returned invalid scores')
                for i, score in zip(missing, predicted):
                    scores[i] = float(score)
                if use_cache and self.settings.reranker_score_cache_size > 0:
                    with self._score_cache_lock:
                        for i in missing:
                            self._score_cache[keys[i]] = scores[i]
                            self._score_cache.move_to_end(keys[i])
                        while len(self._score_cache) > self.settings.reranker_score_cache_size:
                            self._score_cache.popitem(last=False)
            enriched = []
            for candidate, score, hit in zip(candidates, scores, cache_hits):
                doc = dict(candidate)
                doc["_reranker_score"] = float(score)
                doc['_reranker_cache_hit'] = hit
                doc["_final_score"] = float(score) + float(doc.get("_hybrid_score", 0))
                enriched.append(doc)
            enriched.sort(key=lambda doc: doc["_final_score"], reverse=True)
            return enriched[:limit]
        except Exception as exc:
            self.enable_reranking = False
            print(f"WARNING: Reranking disabled: {exc}")
            return list(candidates[:limit])

    def _get_reranker(self):
        with self._reranker_lock:
            if self._reranker is None:
                self._reranker = CrossEncoder(self.reranker_model_name, device="cpu", max_length=self.settings.reranker_max_length)
        return self._reranker

    def _doc_id(self, doc: Dict[str, Any]) -> str:
        return str(doc.get("url") or doc.get("pmid") or doc.get("pmcid") or doc.get("id") or doc.get("title", "")[:100])

    def _doc_text(self, doc: Dict[str, Any]) -> str:
        return (
            f"Title: {doc.get('title', '')}\n"
            f"Abstract: {doc.get('abstract', '')}\n"
            f"Subjects: {', '.join(doc.get('subjects', []))}\n"
            f"Stressors: {', '.join(doc.get('stressors', []))}"
        )

    def _tokenize(self, text: str) -> List[str]:
        return [token for token in re.findall(r"\b[a-zA-Z]{3,}\b", text.lower()) if len(token) > 2]
