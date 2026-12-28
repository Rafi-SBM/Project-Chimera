# librarian agent handles searching through the nasa space biology papers
import pandas as pd
from typing import List, Dict, Any, Iterable, Optional
import os
import re
import json
import copy
import time
import threading
from collections import OrderedDict
from backend.pubmed import PubMedVerifier, article_identity_matches
from collections import defaultdict
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document

try:
    from backend.sparse_index import SparseBM25
except ImportError:  # pragma: no cover - dependency is installed in supported runtimes
    SparseBM25 = None  # type: ignore

from backend.catalog import CATEGORY_KEYWORDS, matches_category
from backend.retrieval import HybridRetrievalService

from backend.config import get_settings


class LibrarianAgent:
    # loads and searches through all papers using keyword index and faiss vector search
    
    def __init__(self):
        settings = get_settings()
        self.name = "The Librarian"
        self.role = "Data Ingestion & Search"
        
        # Pre-loaded data structures for instant access
        self.publications_cache = None
        self.keyword_index = defaultdict(list)  # Fallback inverted index: word -> [publication indices]
        self.bm25 = None
        self._bm25_publications = []
        self.all_publications = []  # Pre-processed publications list
        self.dataset_cache = None
        self.is_initialized = False
        self._statistics = None
        self._domains = None
        
        # Pre-compiled regex patterns for speed
        self.subject_pattern = None
        self.stressor_pattern = None
        
        # FAISS Semantic Search
        self.vector_store = None
        self.embeddings = None
        self.settings = settings
        self.faiss_index_path = os.path.join(
            os.path.dirname(__file__),
            '..',
            '..',
            settings.faiss_index_dir,
        )
        self.embedding_model_name = settings.embedding_model
        self.enable_semantic_search = settings.enable_semantic_search
        self.retrieval = HybridRetrievalService()
        self.graph_retrieval = None
        self._canonical = {}
        self._retrieval_cache = OrderedDict()
        self._retrieval_cache_lock = threading.Lock()
        self._pubmed_metadata = PubMedVerifier().cached()
        
    def log(self, message: str) -> str:
        """Format log message with agent identity"""
        return f"[{self.name}] {message}"
    
    def load_publications(self, csv_path: Optional[str] = None) -> pd.DataFrame:
        """
        Load and pre-index all available publications for instant search.
        This runs ONCE at startup and builds both sparse and dense retrieval indexes.
        
        Args:
            csv_path: Path to CSV file (auto-detected if None)
            
        Returns:
            DataFrame with all publications
        """
        if self.is_initialized and self.publications_cache is not None:
            return self.publications_cache
            
        if csv_path is None:
            # Auto-detect CSV location
            possible_paths = [
                os.path.join(os.path.dirname(__file__), '..', '..', self.settings.publication_csv_file),
                os.path.join(os.path.dirname(__file__), '..', '..', 'data', 'SB_publication_PMC.csv'),
                os.path.join(os.path.dirname(__file__), '..', '..', 'scripts', 'SB_publication_PMC.csv'),
                os.path.join(os.path.dirname(__file__), '..', '..', 'SB_publication_PMC.csv'),
                os.path.join(os.getcwd(), 'data', 'SB_publication_PMC.csv'),
                os.path.join(os.getcwd(), 'scripts', 'SB_publication_PMC.csv'),
                os.path.join(os.getcwd(), 'SB_publication_PMC.csv'),
                'data/SB_publication_PMC.csv',
                'scripts/SB_publication_PMC.csv',
                'SB_publication_PMC.csv'
            ]
            
            for path in possible_paths:
                if os.path.exists(path):
                    csv_path = path
                    break
        
        if not csv_path:
            raise FileNotFoundError("Could not find SB_publication_PMC.csv")
        
        try:
            # Fast CSV loading
            df = pd.read_csv(csv_path, low_memory=False, keep_default_na=False)
            df = self._normalize_dataframe_columns(df)
            self.publications_cache = df
            
            # Build search indices
            self._build_search_indices(df)
            self._canonical = {str(pub.get("url")): pub for pub in self.all_publications}
            
            self._initialize_semantic_search()
            
            self.is_initialized = True
            return df
        except Exception as e:
            raise Exception(f"Error loading publications: {str(e)}")

    def _normalize_dataframe_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalize CSV columns to avoid BOM/export differences."""
        df = df.copy()
        df.columns = [str(column).replace("\ufeff", "").strip() for column in df.columns]
        return df

    def _initialize_semantic_search(self):
        """Initialize vector search if the runtime supports it."""
        if not self.enable_semantic_search:
            return

        try:
            import torch
            torch.set_num_threads(self.settings.torch_num_threads)
            self.embeddings = HuggingFaceEmbeddings(model_name=self.embedding_model_name, model_kwargs={"device": self.settings.embedding_device})

            if os.path.exists(self.faiss_index_path):
                self.log("Loading FAISS index from disk...")
                self.vector_store = FAISS.load_local(
                    self.faiss_index_path,
                    self.embeddings,
                    allow_dangerous_deserialization=True,
                )
                if self.vector_store.index.ntotal != len(self.all_publications):
                    raise ValueError("FAISS corpus does not match publication snapshot; rebuild the index")
            else:
                self.log("Building FAISS index (this may take a moment)...")
                documents = []
                for pub in self.all_publications:
                    text = (
                        f"Title: {pub['title']}\n"
                        f"Abstract: {pub['abstract']}\n"
                        f"Subjects: {', '.join(pub['subjects'])}\n"
                        f"Stressors: {', '.join(pub['stressors'])}"
                    )
                    documents.append(Document(page_content=text, metadata=pub))

                self.vector_store = FAISS.from_documents(documents, self.embeddings)
                os.makedirs(os.path.dirname(self.faiss_index_path), exist_ok=True)
                self.vector_store.save_local(self.faiss_index_path)
        except Exception as exc:
            self.vector_store = None
            self.embeddings = None
            print(f"WARNING: Semantic search disabled: {exc}")
    
    def _build_search_indices(self, df: pd.DataFrame):
        """
        Pre-build inverted indices for millisecond-level search.
        Transforms the loaded publications into instant-search data structures.
        Time cost: ~50ms one-time at startup.
        """
        # Compile regex patterns once for fast matching
        subjects = ['mice', 'mouse', 'rodents?', 'rats?', 'arabidopsis', 'plants?', 
                   'wheat', 'lettuce', 'humans?', 'cells?', 'tissues?', 
                   'bacteria', 'yeast', 'fungus', 'nematode']
        stressors = ['microgravity', 'gravity', 'weightlessness', 'radiation', 
                    'cosmic\\s*rays?', 'solar\\s*particles?', 'hypoxia', 'oxygen',
                    'temperature', 'heat', 'cold', 'isolation', 'confinement']
        
        self.subject_pattern = re.compile('|'.join(subjects), re.IGNORECASE)
        self.stressor_pattern = re.compile('|'.join(stressors), re.IGNORECASE)
        
        # Pre-process all publications
        self.all_publications = []
        self._statistics = None
        self._domains = None
        self.keyword_index.clear()
        for idx, row in df.iterrows():
            pub = self._process_publication(row.to_dict(), int(idx))  # type: ignore
            metadata = self._pubmed_metadata.get(str(pub.get('pmid', '')))
            pub['_identity_status'] = 'unverified'
            if metadata and not article_identity_matches(pub, metadata):
                pub['_identity_status'] = 'mismatch'
            elif metadata:
                pub['_identity_status'] = 'matched'
                pub['abstract'] = metadata.get('abstract', '')
                for field in ['authors', 'mesh_terms', 'chemicals', 'journal_issn', 'publication_types']:
                    pub[field] = metadata.get(field, []) if field != 'journal_issn' else metadata.get(field, '')
                pub['pubmed_metadata_verified_at'] = metadata.get('verified_at')
            self.all_publications.append(pub)
            if not self.is_retrievable(pub):
                continue
            
            # Build inverted index for instant keyword search
            title = pub['title'].lower()
            abstract = pub['abstract'].lower()
            combined = f"{title} {abstract}"
            
            # Extract keywords (words 4+ characters)
            words = set(re.findall(r'\b\w{4,}\b', combined))
            for word in words:
                self.keyword_index[word].append(idx)

        # BM25 is the production sparse retrieval path. Keep the inverted index
        # above as a cheap compatibility fallback for minimal environments.
        self._bm25_publications = [pub for pub in self.all_publications if self.is_retrievable(pub)]
        tokenized_corpus = [
            self._tokenize_bm25(self._publication_search_text(pub))
            for pub in self._bm25_publications
        ]
        if SparseBM25 is not None and tokenized_corpus:
            self.bm25 = SparseBM25(tokenized_corpus)
        else:
            self.bm25 = None
    
    def _process_publication(self, row: Dict[str, Any], idx: int) -> Dict[str, Any]:
        """
        Process a single publication using pre-compiled regex patterns.
        Processing time: <1ms per publication.
        
        Args:
            row: Publication data row
            idx: Index in dataframe
            
        Returns:
            Structured publication data
        """
        title = self._clean_text(row.get('Title', ''))
        abstract = self._clean_text(row.get('Abstract', ''))
        combined_text = f"{title} {abstract}"
        
        # Fast regex extraction
        subjects = []
        if self.subject_pattern:
            matches = self.subject_pattern.findall(combined_text)
            subjects = list(set([s.capitalize() for s in matches]))
        
        stressors = []
        if self.stressor_pattern:
            matches = self.stressor_pattern.findall(combined_text)
            for match in matches:
                if 'micro' in match.lower() or 'gravity' in match.lower():
                    stressors.append('Microgravity')
                elif 'radia' in match.lower():
                    stressors.append('Space Radiation')
                elif 'oxygen' in match.lower() or 'hypoxia' in match.lower():
                    stressors.append('Hypoxia')
                else:
                    stressors.append(match.title())
            stressors = list(set(stressors))
        
        url = self._clean_text(row.get('Link', ''))
        pmid = self._clean_text(row.get('PMID', '')) or self._extract_pubmed_id(url)
        pmcid = self._clean_text(row.get('PMC_ID', '')) or self._extract_pmc_id(url)
        year = self._clean_text(row.get('Year', ''))
        
        return {
            'id': idx,
            'title': title,
            'pmid': pmid,
            'pmcid': pmcid,
            'year': year,
            'journal': self._clean_text(row.get('Journal', '')),
            'abstract': abstract,
            'subjects': subjects,
            'stressors': stressors,
            'url': url or (f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else '#')
        }

    @staticmethod
    def _clean_text(value: Any) -> str:
        """Normalize CSV values without turning missing cells into 'nan'."""
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ''
        text = str(value).strip()
        return '' if text.lower() in {'nan', 'none', 'null'} else text

    def _extract_pubmed_id(self, url: str) -> str:
        match = re.search(r'pubmed\.ncbi\.nlm\.nih\.gov/(\d+)', url)
        return match.group(1) if match else ''

    def _extract_pmc_id(self, url: str) -> str:
        match = re.search(r'PMC(\d+)', url, re.IGNORECASE)
        return match.group(1) if match else ''
        
    def semantic_search(self, query: str, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Next-Level Semantic Search using FAISS Vector Store.
        
        Args:
            query: Semantic query
            limit: Maximum results
            
        Returns:
            Publications sorted by semantic relevance
        """
        if not self.is_initialized:
            self.load_publications()

        if not self.vector_store:
            return self.search_publications_fast(query, limit=limit)

        # Over-fetch so quarantined vector entries cannot consume result slots.
        total = len(self.all_publications)
        count = min(total, max(limit * 2, limit + 16))
        while count:
            docs = self.vector_store.similarity_search(query, k=count)
            candidates = [dict(self._canonical.get(str(doc.metadata.get('url')), doc.metadata)) for doc in docs]
            results = [pub for pub in candidates if self.is_retrievable(pub)]
            if len(results) >= limit or count >= total:
                return results[:limit]
            count = min(total, count * 2)
        return []

    @staticmethod
    def is_retrievable(publication: Dict[str, Any]) -> bool:
        return publication.get('_identity_status') != 'mismatch' and publication.get('identity_verification', {}).get('status') not in {'mismatch', 'not_found'}

    def resolve_source_urls(self, urls: Iterable[str], limit: int = 8) -> List[Dict[str, Any]]:
        """Resolve browser source references against trusted original/canonical URLs.

        Results keep the requested order, so source numbers match the brief.
        """
        order = {url: position for position, url in reversed(list(enumerate(urls)))}
        matches = []
        for pub in self.get_all_publications():
            canonical = f"https://pubmed.ncbi.nlm.nih.gov/{pub.get('pmid', '')}/"
            positions = [order[url] for url in (pub.get('url', ''), canonical) if url in order]
            if positions and self.is_retrievable(pub):
                matches.append((min(positions), dict(pub)))
        matches.sort(key=lambda match: match[0])
        return [pub for _, pub in matches[:limit]]
    
    def search_publications_fast(self, query: str, limit: int = 50) -> List[Dict[str, Any]]:
        """
        ULTRA-FAST search using pre-built inverted index.
        Performance depends on corpus size and query shape.
        
        Args:
            query: Search query (keywords or phrase)
            limit: Maximum results
            
        Returns:
            Matching publications ranked by relevance
        """
        if not self.is_initialized:
            self.load_publications()
        
        query_lower = query.lower()
        query_words = set(re.findall(r'\b\w{4,}\b', query_lower))
        
        # Use inverted index for instant keyword matching
        matching_indices = set()
        relevance_scores = defaultdict(int)
        
        for word in query_words:
            if word in self.keyword_index:
                for idx in self.keyword_index[word]:
                    matching_indices.add(idx)
                    relevance_scores[idx] += 1
        
        # Fallback to phrase search if no keyword matches
        if not matching_indices:
            return self.search_publications(query, limit)
        
        # Rank by relevance and return top results
        ranked = sorted(matching_indices, key=lambda x: relevance_scores[x], reverse=True)[:limit]
        
        return [self.all_publications[idx] for idx in ranked if idx < len(self.all_publications)]

    @staticmethod
    def _tokenize_bm25(text: str) -> List[str]:
        return re.findall(r"\b[a-z0-9][a-z0-9_-]{1,}\b", text.lower())

    @staticmethod
    def _publication_search_text(pub: Dict[str, Any]) -> str:
        return " ".join([
            str(pub.get("title", "")),
            str(pub.get("abstract", "")),
            " ".join(str(item) for item in pub.get("subjects", [])),
            " ".join(str(item) for item in pub.get("stressors", [])),
        ])

    def bm25_search(self, query: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Rank the corpus with Okapi BM25 and return sparse relevance scores."""
        if not self.is_initialized:
            self.load_publications()
        if self.bm25 is None:
            return self.search_publications_fast(query, limit=limit)

        query_tokens = self._tokenize_bm25(query)
        if not query_tokens:
            return []
        scores = self.bm25.get_scores(query_tokens)
        ranked_indices = sorted(
            range(len(scores)), key=lambda index: float(scores[index]), reverse=True
        )
        results = []
        for index in ranked_indices[:limit]:
            if float(scores[index]) <= 0:
                continue
            document = dict(self._bm25_publications[index])
            document["_bm25_score"] = round(float(scores[index]), 6)
            results.append(document)
        return results
    
    def search_publications(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Phrase search fallback (for exact phrase matching).
        
        Args:
            query: Search phrase
            limit: Maximum results
            
        Returns:
            Matching publications
        """
        if not self.is_initialized:
            self.load_publications()
        
        query_lower = query.lower()
        results = []
        
        for pub in self.all_publications:
            if not self.is_retrievable(pub):
                continue
            if query_lower in pub['title'].lower() or query_lower in pub['abstract'].lower():
                results.append(pub)
                if len(results) >= limit:
                    break
        
        return results

    def attach_graph(self, graph):
        from pathlib import Path
        from backend.graph_retrieval import GraphRetrieval
        self.graph_retrieval = GraphRetrieval(graph, self.all_publications, Path(__file__).resolve().parents[2] / "data/graph_communities.json")
        with self._retrieval_cache_lock:
            self._retrieval_cache.clear()

    def gather_candidates(self, query: str, limit: int = 8) -> Dict[str, Any]:
        start = time.perf_counter()
        keyword = self.bm25_search(query, limit=max(limit * 2, 20))
        sparse_ms = (time.perf_counter() - start) * 1000
        start = time.perf_counter()
        semantic = self.semantic_search(query, limit=max(limit * 2, 20))
        # Prefer current canonical metadata over serialized FAISS metadata.
        semantic = [{**doc, **self._canonical.get(str(doc.get('url')), {})} for doc in semantic]
        dense_ms = (time.perf_counter() - start) * 1000
        return {"semantic": semantic, "keyword": keyword, "phrase": self.search_publications(query, limit=10),
                "timings": {"bm25_ms": sparse_ms, "dense_ms": dense_ms}}

    def hybrid_search(self, query: str, limit: int = 20, *, use_cache: bool = True, use_score_cache: bool | None = None) -> Dict[str, Any]:
        if not self.is_initialized:
            self.load_publications()
        key = (query.strip().casefold(), limit)
        score_cache = use_cache if use_score_cache is None else use_score_cache
        start = time.perf_counter()
        if use_cache:
            with self._retrieval_cache_lock:
                cached = self._retrieval_cache.get(key)
                if cached is not None:
                    self._retrieval_cache.move_to_end(key)
                    result = copy.deepcopy(cached)
                    result['metadata'].update(cache_hit=True, total_ms=round((time.perf_counter() - start)*1000, 3))
                    return result
        candidates = self.gather_candidates(query, limit)
        graph_results, graph_meta = [], {}
        graph_start = time.perf_counter()
        if self.graph_retrieval:
            graph_results, graph_meta = self.graph_retrieval.search(query, candidates['keyword'][:4] + candidates['semantic'][:4], self.settings.graph_max_expansions)
        graph_ms = (time.perf_counter() - graph_start) * 1000
        results, metadata = self.retrieval.retrieve(query=query, semantic_results=candidates['semantic'],
            keyword_results=candidates['keyword'], phrase_results=candidates['phrase'], graph_results=graph_results, limit=limit, use_cache=score_cache)
        result = {"results": results, "metadata": {**metadata, **graph_meta,
            "timings": {**candidates['timings'], "graph_ms": graph_ms, **metadata.get('timings', {})},
            "total_ms": round((time.perf_counter()-start)*1000, 3), "cache_hit": False,
            "sparse_ranker": "bm25" if self.bm25 is not None else "inverted_index"}}
        if use_cache and self.settings.retrieval_cache_size > 0 and metadata.get('reranking_enabled') == self.retrieval.enable_reranking:
            with self._retrieval_cache_lock:
                self._retrieval_cache[key] = copy.deepcopy(result)
                self._retrieval_cache.move_to_end(key)
                while len(self._retrieval_cache) > self.settings.retrieval_cache_size:
                    self._retrieval_cache.popitem(last=False)
        return result

    def filter_by_subject(self, subject: str, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Instant filtering by subject/organism.
        Performance depends on corpus size and subject distribution.
        
        Args:
            subject: Subject to filter (e.g., "mice", "plant")
            limit: Maximum results
            
        Returns:
            Publications about the subject
        """
        if not self.is_initialized:
            self.load_publications()
        
        subject_lower = subject.lower()
        results = []
        
        for pub in self.all_publications:
            if not self.is_retrievable(pub):
                continue
            if any(subject_lower in s.lower() for s in pub['subjects']):
                results.append(pub)
                if len(results) >= limit:
                    break
        
        return results
    
    def filter_by_stressor(self, stressor: str, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Instant filtering by environmental stressor.
        Performance depends on corpus size and stressor distribution.
        
        Args:
            stressor: Stressor to filter (e.g., "microgravity", "radiation")
            limit: Maximum results
            
        Returns:
            Publications about the stressor
        """
        if not self.is_initialized:
            self.load_publications()
        
        stressor_lower = stressor.lower()
        results = []
        
        for pub in self.all_publications:
            if not self.is_retrievable(pub):
                continue
            if any(stressor_lower in s.lower() for s in pub['stressors']):
                results.append(pub)
                if len(results) >= limit:
                    break
        
        return results
    
    def get_all_publications(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Get all pre-processed publications already loaded in memory.
        
        Args:
            limit: Optional limit
            
        Returns:
            List of all publications
        """
        if not self.is_initialized:
            self.load_publications()
        
        return self.all_publications if limit is None else self.all_publications[:limit]

    def get_all_datasets(self) -> List[Dict[str, Any]]:
        """Load the separately ingested NASA OSDR/GeneLab metadata snapshot."""
        if self.dataset_cache is not None:
            return self.dataset_cache
        path = os.path.join(os.path.dirname(__file__), '..', '..', self.settings.dataset_json_file)
        if not os.path.exists(path):
            self.dataset_cache = []
            return self.dataset_cache
        try:
            with open(path, encoding='utf-8') as handle:
                payload = json.load(handle)
            self.dataset_cache = payload if isinstance(payload, list) else []
        except (OSError, json.JSONDecodeError):
            self.dataset_cache = []
        return self.dataset_cache
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        Get instant statistics about the publication database.
        Performance: <10ms.
        
        Returns:
            Database statistics
        """
        if not self.is_initialized:
            self.load_publications()
        if self._statistics is None:
            self._statistics = self._corpus_statistics()
        # Search availability can change at runtime; corpus totals cannot.
        return {
            **self._statistics,
            'search_ready': self.is_initialized,
            'semantic_search_enabled': self.vector_store is not None,
            'reranking_enabled': self.retrieval.enable_reranking,
        }

    def publications_by_domain(self) -> Dict[str, List[Dict[str, Any]]]:
        """Group searchable publications by research domain, once per loaded snapshot."""
        if self._domains is None:
            publications = [pub for pub in self.get_all_publications() if self.is_retrievable(pub)]
            self._domains = {
                name: [pub for pub in publications if matches_category(pub.get('title'), name)]
                for name in CATEGORY_KEYWORDS
            }
        return self._domains

    def _corpus_statistics(self) -> Dict[str, Any]:
        all_subjects = set()
        all_stressors = set()
        years = []
        
        for pub in self.all_publications:
            all_subjects.update(pub['subjects'])
            all_stressors.update(pub['stressors'])
            if pub['year']:
                try:
                    years.append(int(pub['year']))
                except:
                    pass
        
        return {
            'total_publications': len(self.all_publications),
            'searchable_publications': len(self._bm25_publications),
            'quarantined_publications': sum(not self.is_retrievable(pub) for pub in self.all_publications),
            'subjects': sorted(list(all_subjects)),
            'stressors': sorted(list(all_stressors)),
            'year_range': f"{min(years)}-{max(years)}" if years else "Unknown",
            'indexed_keywords': len(self.keyword_index),
            'bm25_enabled': self.bm25 is not None,
            'bm25_documents': len(self._bm25_publications) if self.bm25 is not None else 0,
            'dataset_records': len(self.get_all_datasets()),
            'sparse_ranker': 'bm25' if self.bm25 is not None else 'inverted_index',
        }

    def generate_hyde_doc(self, query: str) -> str:
        """
        HyDE (Hypothetical Document Embeddings):
        Generates a hypothetical NASA Space Biology research abstract for the query
        to improve vector embedding search precision.
        """
        try:
            from llm_client import OSSLLMClient
            llm = OSSLLMClient()
            if llm.is_available():
                prompt = (
                    f"Write a 3-sentence hypothetical NASA space biology research abstract answering: '{query}'. "
                    "Include biological subjects, spaceflight stressors, and expected gene/cellular mechanisms."
                )
                return llm.generate(prompt, temperature=0.1)
        except Exception:
            pass
        return query

    def reorder_context_for_llm(self, publications: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Lost-in-the-Middle Context Re-ordering:
        Positions highest-scoring publications at the beginning and end of the context array
        to optimize LLM attention during RAG synthesis.
        """
        if len(publications) <= 3:
            return publications

        sorted_pubs = publications.copy()
        reordered = []
        left = 0
        right = len(sorted_pubs) - 1
        toggle = True

        while left <= right:
            if toggle:
                reordered.append(sorted_pubs[left])
                left += 1
            else:
                reordered.append(sorted_pubs[right])
                right -= 1
            toggle = not toggle

        return reordered
    
    # Legacy compatibility methods
    def extract_subjects(self, text: str) -> List[str]:
        """Extract subjects from text (legacy compatibility)"""
        if self.subject_pattern:
            matches = self.subject_pattern.findall(text)
            return list(set([s.capitalize() for s in matches]))
        return []
    
    def extract_stressors(self, text: str) -> List[str]:
        """Extract stressors from text (legacy compatibility)"""
        if self.stressor_pattern:
            matches = self.stressor_pattern.findall(text)
            stressors = []
            for match in matches:
                if 'micro' in match.lower() or 'gravity' in match.lower():
                    stressors.append('Microgravity')
                elif 'radia' in match.lower():
                    stressors.append('Space Radiation')
                elif 'oxygen' in match.lower() or 'hypoxia' in match.lower():
                    stressors.append('Hypoxia')
                else:
                    stressors.append(match.title())
            return list(set(stressors))
        return []
    
    def ingest_publication(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Process single publication (legacy compatibility)"""
        return self._process_publication(row, 0)
