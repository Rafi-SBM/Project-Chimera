# orchestrator manages the agents and coordinates the full pipeline
import asyncio
import contextvars
import hashlib
import json
import logging
import os
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from .librarian import LibrarianAgent
from .cartographer import CartographerAgent
from .analyst import AnalystAgent
from .communicator import CommunicatorAgent
from .reviewer import ReviewerAgent
from .auditor import AuditorAgent
from .nasa_data_sources import NASADataSourceManager

from backend.langgraph_workflow import ChimeraLangGraphWorkflow
from backend.agent_planning import ResearchPlanner
from backend.pubmed import PubMedVerifier

from backend.config import get_settings

from backend.telemetry import telemetry, trace_agent, trace_async_agent

logger = logging.getLogger("chimera.orchestrator")

# ContextVars to ensure complete concurrency isolation between requests
_request_logs: contextvars.ContextVar[List[str]] = contextvars.ContextVar("request_logs", default=[])
_request_callback: contextvars.ContextVar[Optional[Callable]] = contextvars.ContextVar("request_callback", default=None)
_cache_lock = threading.Lock()


class OrchestratorAgent:
    """
    Coordinates agent execution flow, caching, telemetry, and log streaming.
    Hardened for multi-user concurrency and non-blocking async execution.
    """

    def __init__(self):
        self.name = "The Orchestrator"
        self.role = "Project Manager & Coordinator"

        # Initialize the agent team
        self.librarian = LibrarianAgent()
        self.cartographer = CartographerAgent()
        self.analyst = None  # Will be initialized after cartographer builds graph
        self.communicator = CommunicatorAgent()
        self.reviewer = ReviewerAgent()
        self.auditor = AuditorAgent()
        self.nasa_data = NASADataSourceManager()
        self.research_planner = ResearchPlanner()
        self.pubmed_verifier = PubMedVerifier()
        self.settings = get_settings()

        # Fallback activity log for backwards compatibility
        self.activity_log = []
        self.is_initialized = False

        # Caching
        self.cache_dir = os.path.join(os.path.dirname(__file__), "..", "..", "data")
        os.makedirs(self.cache_dir, exist_ok=True)
        self.query_cache_file = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            self.settings.query_cache_file,
        )
        self.query_cache_redis = None
        if self.settings.redis_url.strip():
            try:
                import redis

                self.query_cache_redis = redis.Redis.from_url(self.settings.redis_url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3)
                self.query_cache_redis.ping()
            except Exception as exc:
                if self.settings.is_production:
                    raise RuntimeError("Configured REDIS_URL is unavailable") from exc
                logger.warning("Shared query cache unavailable; using local cache: %s", exc)
                self.query_cache_redis = None
        self.last_query_time_ms: Optional[float] = None
        self.processed_queries = 0
        self.cache_hits = 0
        self.recent_metrics: List[Dict[str, Any]] = []
        self.workflow = ChimeraLangGraphWorkflow(self)
        self.cache_version = 14
        self._initialize_lock = threading.RLock()
        self._query_slots = asyncio.Semaphore(self.settings.max_concurrent_queries)
        self._prune_query_cache()

    def _prune_query_cache(self) -> None:
        """Discard cache entries produced by older/fallback contracts."""
        if not os.path.exists(self.query_cache_file):
            return
        with _cache_lock:
            try:
                with open(self.query_cache_file, "r", encoding="utf-8") as cache_file:
                    cache = json.load(cache_file)
                valid = {
                    key: value for key, value in cache.items()
                    if isinstance(value, dict) and value.get("_meta", {}).get("cache_version") == self.cache_version
                }
                if valid == cache:
                    return
                directory = os.path.dirname(self.query_cache_file) or "."
                with tempfile.NamedTemporaryFile("w", dir=directory, delete=False, encoding="utf-8") as temp_file:
                    json.dump(valid, temp_file, indent=2)
                    temp_name = temp_file.name
                os.replace(temp_name, self.query_cache_file)
            except Exception as exc:
                logger.warning("Query cache reset skipped: %s", exc)

    def _get_cached_query(self, query: str, persona: str) -> Optional[Dict[str, Any]]:
        query_hash = hashlib.md5(f"{query.lower()}_{persona}".encode()).hexdigest()
        if self.query_cache_redis is not None:
            try:
                raw_item = self.query_cache_redis.get(self._redis_cache_key(query_hash))
                if raw_item:
                    cached_item = json.loads(raw_item)
                    return self._validated_cached_payload(cached_item)
                return None
            except Exception as exc:
                logger.error("Shared query cache read failed: %s", exc)
                if self.settings.is_production:
                    raise RuntimeError("Shared query cache unavailable") from exc

        if not os.path.exists(self.query_cache_file):
            return None
        with _cache_lock:
            try:
                with open(self.query_cache_file, "r") as f:
                    cache = json.load(f)
                cached_item = cache.get(query_hash)
                if not cached_item:
                    return None
                return self._validated_cached_payload(cached_item)
            except Exception:
                return None

    def _validated_cached_payload(self, item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Cached answers cannot outlive either the answer or source identity TTL."""
        try:
            meta = item.get("_meta", {})
            if meta.get("cache_version") != self.cache_version:
                return None
            now = datetime.now(timezone.utc)
            age = (now - datetime.fromisoformat(meta["timestamp"])).total_seconds()
            payload = item["payload"]
            if not 0 <= age < 86400 or not payload.get("audit", {}).get("is_grounded"):
                return None
            if payload.get("persona_synthesis", {}).get("status") != "generated":
                return None
            evidence = payload.get("evidence", [])
            if not evidence:
                return None
            for source in evidence:
                identity = source.get("identity_verification", {})
                if identity.get("status") != "verified":
                    return None
                checked = datetime.fromisoformat(identity["verified_at"])
                if not 0 <= (now - checked).total_seconds() < self.settings.pubmed_verification_max_age_days * 86400:
                    return None
            return payload
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    def _save_cached_query(self, query: str, persona: str, response: Dict[str, Any]):
        """Atomic write using temporary file and swap to prevent JSON corruption."""
        query_hash = hashlib.md5(f"{query.lower()}_{persona}".encode()).hexdigest()
        cache_item = {
            "_meta": {
                "cache_version": self.cache_version,
                "persona": persona,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            "payload": response,
        }
        if self.query_cache_redis is not None:
            try:
                self.query_cache_redis.set(
                    self._redis_cache_key(query_hash),
                    json.dumps(cache_item),
                    ex=86400,
                )
                return
            except Exception as exc:
                logger.error("Shared query cache write failed: %s", exc)
                if self.settings.is_production:
                    raise RuntimeError("Shared query cache unavailable") from exc

        with _cache_lock:
            try:
                cache = {}
                if os.path.exists(self.query_cache_file):
                    try:
                        with open(self.query_cache_file, "r") as f:
                            cache = json.load(f)
                    except Exception:
                        cache = {}

                cache[query_hash] = cache_item

                dir_name = os.path.dirname(self.query_cache_file)
                with tempfile.NamedTemporaryFile("w", dir=dir_name, delete=False) as tf:
                    json.dump(cache, tf, indent=2)
                    temp_name = tf.name

                os.replace(temp_name, self.query_cache_file)
            except Exception as e:
                logger.warning("Cache save failed: %s", e)

    def _redis_cache_key(self, query_hash: str) -> str:
        return f"chimera:query-cache:v{self.cache_version}:{query_hash}"

    def cached_query_count(self) -> Optional[int]:
        """Return the shared cache size when Redis is configured."""
        if self.query_cache_redis is None:
            return None
        try:
            return sum(1 for _ in self.query_cache_redis.scan_iter(match=f"chimera:query-cache:v{self.cache_version}:*"))
        except Exception as exc:
            logger.warning("Shared query cache count failed: %s", exc)
            return None

    def log(self, message: str, agent: Optional[str] = None) -> str:
        """Log activity with timestamp and agent name, isolated per request."""
        timestamp = time.strftime("%H:%M:%S")
        agent_name = agent or self.name
        log_entry = f"[{timestamp}] [{agent_name}] {message}"

        # Request-scoped log list
        logs = _request_logs.get()
        if logs is not None:
            logs.append(log_entry)

        # Bounded diagnostic history; request logs remain isolated.
        self.activity_log.append(log_entry)
        self.activity_log = self.activity_log[-500:]
        return log_entry

    def emit_log(self, message: str, agent: Optional[str] = None) -> str:
        """Log and stream immediately to the request's specific SSE callback."""
        entry = self.log(message, agent)
        cb = _request_callback.get()
        if cb:
            try:
                cb(entry)
            except Exception as e:
                logger.debug("Log callback error: %s", e)
        return entry

    def record_metric(self, agent: str, operation: str, time_ms: float, status: str = "success"):
        with _cache_lock:
            self.recent_metrics.insert(0, {
                "agent": agent,
                "operation": operation,
                "time_ms": round(time_ms, 2),
                "status": status,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            self.recent_metrics = self.recent_metrics[:20]

    def initialize_knowledge_base(self, log_callback: Optional[Callable] = None) -> Dict[str, Any]:
        with self._initialize_lock:
            return self._initialize_knowledge_base(log_callback)

    def _initialize_knowledge_base(self, log_callback: Optional[Callable] = None) -> Dict[str, Any]:
        """Initialize the knowledge base by loading publications and building the graph."""
        if self.is_initialized:
            return {"status": "already_initialized"}

        self.log("Initializing knowledge base...", self.name)
        if log_callback:
            log_callback(self.activity_log[-1])

        self.log("Loading NASA Space Biology publications...", self.librarian.name)
        if log_callback:
            log_callback(self.activity_log[-1])

        try:
            self.nasa_data.restore_saved_listings()
            df = self.librarian.load_publications()
            pub_count = len(df)

            self.log(f"Successfully loaded {pub_count} publications", self.librarian.name)
            if log_callback:
                log_callback(self.activity_log[-1])

            self.log("Extracting entities and building knowledge graph...", self.cartographer.name)
            if log_callback:
                log_callback(self.activity_log[-1])

            publications = self.librarian.get_all_publications()

            self.log(f"Processing {len(publications)} publications...", self.cartographer.name)
            if log_callback:
                log_callback(self.activity_log[-1])

            datasets = self.librarian.get_all_datasets()
            graph_stats = self.cartographer.build_graph(publications, datasets=datasets)
            self.librarian.attach_graph(self.cartographer.knowledge_graph.graph)

            self.log(
                f"Graph built: {graph_stats['total_publications']} pubs, "
                f"{graph_stats['unique_subjects']} subjects, "
                f"{graph_stats['unique_stressors']} stressors",
                self.cartographer.name,
            )
            if log_callback:
                log_callback(self.activity_log[-1])

            self.analyst = AnalystAgent(self.cartographer, self.librarian)

            self.log("Knowledge base ready. All agents online.", self.name)
            if log_callback:
                log_callback(self.activity_log[-1])

            self.is_initialized = True
            return {"status": "success", "statistics": graph_stats}

        except Exception as e:
            error_msg = f"Initialization failed: {str(e)}"
            self.log(error_msg, self.name)
            if log_callback:
                log_callback(self.activity_log[-1])
            return {"status": "error", "error": str(e)}

    async def process_query(
        self,
        query: str,
        persona: str = "Research Scientist",
        log_callback: Optional[Callable] = None,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Process a user query through the self-correcting multi-agent workflow.
        Ensures thread-safe isolated log streaming and Langfuse tracing.
        """
        trace_id = uuid.uuid4().hex
        telemetry.set_trace_id(trace_id)
        if session_id:
            telemetry.set_session_id(session_id)
        # Set up request-isolated context
        request_log_list: List[str] = []
        _request_logs.set(request_log_list)
        _request_callback.set(log_callback)

        query_start = time.time()

        # Ensure initialized
        if not self.is_initialized:
            self.emit_log("Knowledge base not initialized. Initializing now...", self.name)
            await asyncio.to_thread(self.initialize_knowledge_base, log_callback)

        try:
            # Check cache first
            cached_response = self._get_cached_query(query, persona)
            if cached_response:
                self.emit_log(f"Cache hit: Returning previously verified analysis for '{query}'", self.name)
                self.cache_hits += 1
                self.processed_queries += 1
                self.last_query_time_ms = round((time.time() - query_start) * 1000, 2)
                self.record_metric(self.name, "Cached query response", self.last_query_time_ms, "cached")
                
                resp = dict(cached_response)
                resp["agent_log"] = list(request_log_list)
                resp["success"] = True
                resp["trace_id"] = telemetry.get_trace_id() or "cached"
                return resp

            self.emit_log(f"Deconstructing user goal: '{query}'", self.name)
            thread_id = hashlib.md5(f"{persona}:{query}:{time.time()}".encode()).hexdigest()

            async def execute():
                async with self._query_slots:
                    return await self.workflow.run(
                        query=query, persona=persona, thread_id=thread_id,
                        session_id=session_id, log_callback=log_callback,
                    )
            workflow_state = await asyncio.wait_for(execute(), timeout=self.settings.query_timeout_seconds)
            response = workflow_state["response"]

            # Save to cache
            if response.get("audit", {}).get("is_grounded") and response.get("persona_synthesis", {}).get("status") == "generated":
                self._save_cached_query(query, persona, response)

            # Add activity log and trace_id to response
            response["agent_log"] = list(request_log_list)
            response["success"] = True
            response["trace_id"] = telemetry.get_trace_id()

            self.processed_queries += 1
            self.last_query_time_ms = round((time.time() - query_start) * 1000, 2)
            self.record_metric(self.name, "End-to-end query", self.last_query_time_ms)

            # Flush telemetry in background
            telemetry.flush()

            return response

        except TimeoutError:
            self.emit_log("The research run exceeded its time limit. Please retry.", self.name)
            return {"success": False, "error": "Research run exceeded its time limit. Please retry.", "agent_log": list(request_log_list), "trace_id": trace_id}
        except Exception as e:
            error_msg = f"Query processing failed: {str(e)}"
            self.emit_log(error_msg, self.name)
            logger.exception("Error processing query in orchestrator")

            return {
                "success": False,
                "error": str(e),
                "agent_log": list(request_log_list),
                "trace_id": telemetry.get_trace_id(),
            }
        finally:
            _request_callback.set(None)
            telemetry.set_trace_id(None)
            telemetry.set_session_id(None)

    async def fetch_live_data(self, query: str, refresh: bool = True) -> List[Dict[str, Any]]:
        """Fetch and search live NASA source data."""
        live_data_start = time.time()
        if refresh:
            await self.nasa_data.fetch_all_sources()
        live_data = self.nasa_data.search_dynamic_sources(query, limit=5)
        self.record_metric(self.nasa_data.name, "Dynamic source fetch", (time.time() - live_data_start) * 1000)
        return live_data

    async def plan_research(self, query, persona, feedback=None):
        self.emit_log("Planning bounded research tool use and evidence focus...", self.name)
        started = time.perf_counter()
        plan = await self.research_planner.plan(query, persona, feedback)
        self.record_metric(self.name, "Research planning", (time.perf_counter()-started)*1000)
        return plan

    async def gather_research_candidates(self, plan):
        self.emit_log("Selecting dense and sparse candidates for the research plan...", self.librarian.name)
        def gather():
            combined = {"semantic":[],"keyword":[],"phrase":[],"timings":{"bm25_ms":0,"dense_ms":0}}
            for query in plan['queries']:
                candidates = self.librarian.gather_candidates(query, limit=8)
                for name in ['semantic','keyword','phrase']:
                    seen = {self.librarian.retrieval._doc_id(pub) for pub in combined[name]}
                    for pub in candidates[name]:
                        key = self.librarian.retrieval._doc_id(pub)
                        if key not in seen:
                            combined[name].append(pub); seen.add(key)
                for name, duration in candidates['timings'].items():
                    combined['timings'][name] += duration
            return combined
        return await asyncio.to_thread(gather)

    async def expand_research_graph(self, query, candidates, plan):
        self.emit_log("Traversing biological evidence paths and research communities...", self.cartographer.name)
        def expand():
            started = time.perf_counter()
            graph_results, graph_meta = self.librarian.graph_retrieval.search(query, candidates['keyword'][:4]+candidates['semantic'][:4], self.settings.graph_max_expansions, focus_types=plan.get('graph_focus'))
            graph_ms = (time.perf_counter()-started)*1000
            results, meta = self.librarian.retrieval.retrieve(query=query, semantic_results=candidates['semantic'],keyword_results=candidates['keyword'],phrase_results=candidates['phrase'],graph_results=graph_results,limit=self.settings.reranker_candidate_limit)
            verified = self.pubmed_verifier.verify(results)
            usable = [pub for pub in verified if pub['identity_verification']['status'] not in {'mismatch','not_found'}][:self.settings.evidence_source_limit]
            from collections import Counter
            timings = {**candidates['timings'],'graph_ms':graph_ms,**meta.get('timings',{})}
            metadata = {**meta, **graph_meta,'timings':timings,'total_ms':round(sum(timings.values()),3),
                'identity_counts':dict(Counter(pub['identity_verification']['status'] for pub in verified))}
            return {'results':usable,'metadata':metadata}
        return await asyncio.to_thread(expand)

    async def synthesize_persona_async(self, analysis, persona, query):
        self.emit_log(f"Preparing audience-specific analysis for {persona}...", self.communicator.name)
        started = time.perf_counter()
        result = await asyncio.to_thread(self.communicator.synthesize_for_persona, analysis, persona, query)
        self.record_metric(self.communicator.name, "Audience preparation", (time.perf_counter()-started)*1000)
        return result

    async def run_analysis_async(
        self,
        query: str,
        live_data: List[Dict[str, Any]],
        corrective_instructions: Optional[str] = None,
        retrieval_result: Optional[Dict[str, Any]] = None,
        persona: str = 'Research Scientist',
    ) -> Dict[str, Any]:
        """Run the analyst stage asynchronously, offloading CPU work to thread pool."""
        self.emit_log("Extracting key concepts from query...", self.analyst.name)
        self.emit_log("Searching knowledge graph for relevant publications...", self.librarian.name)
        self.emit_log("Analyzing patterns, consensus, and contradictions...", self.analyst.name)

        # Offload search & retrieval to thread pool to protect FastAPI async event loop
        analysis = await asyncio.to_thread(
            self.analyst.analyze_query,
            query,
            live_data=live_data,
            corrective_instructions=corrective_instructions,
            retrieval_result=retrieval_result,
            persona=persona,
        )

        retrieval_meta = analysis.get("retrieval", {})
        if retrieval_meta:
            self.record_metric(
                self.librarian.name,
                f"Hybrid retrieval ({retrieval_meta.get('strategy', 'unknown')})",
                sum(retrieval_meta.get("timings",{}).values()),
            )
        self.record_metric(self.analyst.name, "Scientific analysis", analysis.get("analysis_time_ms", 0))
        self.emit_log(f"Retrieved {analysis['publication_count']} relevant publications", self.analyst.name)
        self.emit_log(f"Analysis complete: {analysis['confidence']} confidence consensus", self.analyst.name)
        return analysis

    async def review_analysis_async(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        """Verify the analysis against source publications asynchronously."""
        self.emit_log("Cross-checking facts to eliminate hallucinations...", self.reviewer.name)
        started = time.perf_counter()
        verified_data = await asyncio.to_thread(
            self.reviewer.verify,
            {
                "consensus": analysis["consensus"],
                "contradictions": analysis["contradictions"],
                "knowledge_gaps": analysis["knowledge_gaps"],
                "confidence": analysis["confidence"],
                "analysis_method": analysis.get("analysis_method", ""),
                "_research_query": analysis.get("_research_query", ""),
                "audience": analysis.get("synthesis_persona"),
                "audience_objective": analysis.get("persona_objective"),
            },
            analysis.get("source_publications", []),
        )
        self.record_metric(self.reviewer.name, "Source review", (time.perf_counter()-started)*1000)
        updated = dict(analysis)
        updated.update(verified_data)
        if verified_data.get("review_status") == "REVIEWED":
            updated["generation_metrics"] = {**analysis.get("generation_metrics", {}), "reviewer":dict(self.reviewer.ai_client.last_metrics)}
        return updated

    async def audit_and_reflect_async(self, analysis: Dict[str, Any], query: str) -> Dict[str, Any]:
        """Perform autonomous Reflexion and evidence grounding verification asynchronously."""
        auditor_name = self.auditor.name if hasattr(self, "auditor") else "The Auditor"
        self.emit_log("Performing evidence grounding & self-correction audit...", auditor_name)

        if hasattr(self, "auditor"):
            started = time.perf_counter()
            audit_res = await asyncio.to_thread(
                self.auditor.audit_and_reflect,
                query=query,
                brief=analysis,
                publications=analysis.get("source_publications", []),
            )
            self.emit_log(f"Reflexion Audit: {audit_res.get('reflexion_note', 'Passed')}", auditor_name)
            self.record_metric(auditor_name, "Reflexion Audit", (time.perf_counter()-started)*1000)
            updated = dict(analysis)
            updated["audit"] = audit_res
            if audit_res.get("generation_metrics"):
                updated["generation_metrics"] = {**analysis.get("generation_metrics", {}), "auditor":audit_res["generation_metrics"]}
            return updated

        return analysis

    def build_response(self, analysis: Dict[str, Any], persona: str, query: str) -> Dict[str, Any]:
        """Format the final user-facing response."""
        self.emit_log(f"Tailoring insights for persona: {persona}", self.communicator.name)
        started = time.perf_counter()
        response = self.communicator.communicate(analysis, persona, query)
        self.record_metric(self.communicator.name, "Persona formatting", (time.perf_counter()-started)*1000)
        self.emit_log("Synthesizing final brief...", self.communicator.name)
        self.emit_log("Analysis complete. Ready to deliver insights.", self.name)
        return response

    def get_graph_statistics(self) -> Dict[str, Any]:
        """Get current knowledge graph statistics."""
        if not self.is_initialized:
            return {"status": "not_initialized"}
        return self.cartographer.get_graph_stats()
