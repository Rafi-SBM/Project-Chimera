"""Eight explicit research roles with bounded planning and corrective re-retrieval."""
from __future__ import annotations

import asyncio
from typing import Any, Optional
from typing_extensions import TypedDict
from langgraph.graph import END, StateGraph

from backend.config import get_settings
from backend.telemetry import telemetry
from backend.agent_registry import AGENT_ROSTER


class ChimeraWorkflowState(TypedDict, total=False):
    query: str
    persona: str
    thread_id: str
    session_id: Optional[str]
    plan: dict
    live_data: list
    candidates: dict
    retrieval: dict
    analysis: dict
    iteration_count: int
    corrective_instructions: Optional[str]
    decisions: list[dict]
    response: dict


class ChimeraLangGraphWorkflow:
    def __init__(self, orchestrator: Any):
        self.orchestrator = orchestrator
        self._checkpointer_context = None
        self.checkpointer = None
        self._init_lock = asyncio.Lock()
        self.graph = None if get_settings().workflow_checkpointer.lower() == 'postgres' else self._build_graph()

    def _build_graph(self):
        builder = StateGraph(ChimeraWorkflowState)
        for role in ['orchestrator','nasa_data','librarian','cartographer','analyst','communicator','reviewer','auditor']:
            builder.add_node(role, getattr(self, 'stage_' + role))
        builder.set_entry_point('orchestrator')
        for source, target in zip(['orchestrator','nasa_data','librarian','cartographer','analyst','communicator','reviewer'], ['nasa_data','librarian','cartographer','analyst','communicator','reviewer','auditor']):
            builder.add_edge(source, target)
        builder.add_conditional_edges('auditor', self.route_after_audit, {'self_correct': 'orchestrator', 'proceed': END})
        return builder.compile(checkpointer=self.checkpointer, name='chimera_eight_role_research_workflow')

    async def initialize(self):
        if self.graph is not None:
            return
        async with self._init_lock:
            if self.graph is not None:
                return
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            settings = get_settings()
            self._checkpointer_context = AsyncPostgresSaver.from_conn_string(settings.database_url.replace('+psycopg',''), pipeline=False)
            try:
                self.checkpointer = await self._checkpointer_context.__aenter__()
                await self.checkpointer.setup()
                self.graph = self._build_graph()
            except Exception:
                await self._checkpointer_context.__aexit__(None,None,None)
                self._checkpointer_context = None
                raise

    async def close(self):
        if self._checkpointer_context is not None:
            await self._checkpointer_context.__aexit__(None,None,None)
            self._checkpointer_context = None
            self.checkpointer = None

    def route_after_audit(self, state):
        return 'self_correct' if state.get('analysis',{}).get('audit',{}).get('needs_correction') and state.get('iteration_count',0) < 2 else 'proceed'

    def decision(self, state, role, action, tools, details=None):
        name = next(agent['name'] for agent in AGENT_ROSTER if agent['id'] == role)
        self.orchestrator.emit_log(action, name)
        record = {'agent_id': role, 'action': action, 'tools': tools, 'iteration': state.get('iteration_count',0)+1, 'details': details or {}}
        return {'decisions': state.get('decisions',[]) + [record]}

    async def run(self, query, persona, thread_id, session_id=None, log_callback=None):
        await self.initialize()
        config = {'configurable': {'thread_id': thread_id}}
        callback = telemetry.create_langchain_callback(trace_context={'trace_id': telemetry.get_trace_id()})
        if callback:
            config['callbacks'] = [callback]
        state = await self.graph.ainvoke({'query':query,'persona':persona,'thread_id':thread_id,
            'session_id':session_id,'iteration_count':0,'corrective_instructions':None,'decisions':[]}, config=config)
        analysis = dict(state['analysis'])
        if not analysis.get('audit',{}).get('is_grounded'):
            analysis['confidence'] = 'Unverified (evidence or identity checks incomplete)'
        response = self.orchestrator.build_response(analysis, persona=persona, query=query)
        response['agent_decisions'] = state.get('decisions',[])
        response['research_plan'] = state.get('plan')
        state['response'] = response
        return state

    async def stage_orchestrator(self, state):
        plan = await self.orchestrator.plan_research(state['query'], state['persona'], state.get('corrective_instructions'))
        return {'plan':plan, **self.decision(state,'orchestrator','Choose retrieval queries, evidence focus and source policy',['research_planner'], {'intent':plan['intent'],'mode':plan['mode'],'queries':plan['queries']})}

    async def stage_nasa_data(self, state):
        live = await self.orchestrator.fetch_live_data(state['query'], refresh=state['plan']['source_policy']=='refresh_if_stale')
        return {'live_data':live, **self.decision(state,'nasa_data','Choose indexed or refresh-if-stale NASA metadata',['NASA OSDR/GeneLab'], {'source_policy':state['plan']['source_policy'],'matching_records':len(live)})}

    async def stage_librarian(self, state):
        candidates = await self.orchestrator.gather_research_candidates(state['plan'])
        return {'candidates':candidates, **self.decision(state,'librarian','Search dense and sparse indexes; merge focused query results',['FAISS','BM25','phrase_search'], {'semantic':len(candidates['semantic']),'keyword':len(candidates['keyword'])})}

    async def stage_cartographer(self, state):
        retrieval = await self.orchestrator.expand_research_graph(state['query'],state['candidates'],state['plan'])
        return {'retrieval':retrieval, **self.decision(state,'cartographer','Expand graph paths and communities, rerank, and resolve source identities',['graph_traversal','Louvain','cross_encoder','PubMed EFetch'], {'graph_candidates':retrieval['metadata'].get('graph_candidates',0),'returned':len(retrieval['results']),'identity':retrieval['metadata'].get('identity_counts',{})})}

    async def stage_analyst(self, state):
        analysis = await self.orchestrator.run_analysis_async(state['query'],state.get('live_data',[]),state.get('corrective_instructions'),retrieval_result=state['retrieval'],persona=state['persona'])
        return {'analysis':analysis, **self.decision(state,'analyst','Synthesize audience-specific scientific findings from the selected source excerpts',['source_grounded_generation'], {'sources':analysis.get('publication_count',0)})}

    async def stage_communicator(self, state):
        analysis = await self.orchestrator.synthesize_persona_async(state['analysis'],state['persona'],state['query'])
        return {'analysis':analysis, **self.decision(state,'communicator','Prepare the audience-specific synthesis for independent review',['audience_preparation'], {'persona':state['persona'],'status':analysis.get('persona_synthesis_status'),'origin':analysis.get('persona_synthesis_origin')})}

    async def stage_reviewer(self, state):
        analysis = await self.orchestrator.review_analysis_async(state['analysis'])
        return {'analysis':analysis, **self.decision(state,'reviewer','Remove unsupported claims from the persona-specific synthesis',['source_fact_check'], {'review_status':analysis.get('review_status')})}

    async def stage_auditor(self, state):
        analysis = await self.orchestrator.audit_and_reflect_async(state['analysis'],state['query'])
        audit = analysis.get('audit',{})
        identities = [pub.get('identity_verification',{}).get('status','unverified') for pub in analysis.get('source_publications',[])]
        if not identities or any(status != 'verified' for status in identities):
            audit = {**audit, 'is_grounded':False,'audit_status':'UNVERIFIED',
                'needs_correction': any(status in {'mismatch','not_found'} for status in identities),
                'reflexion_note': 'Some source identities could not be verified against PubMed. Do not present these citations as verified. ' + audit.get('reflexion_note','')}
            analysis['audit'] = audit
        audit['identity_verification'] = 'verified' if identities and all(status=='verified' for status in identities) else 'unverified'
        return {'analysis':analysis,'iteration_count':state.get('iteration_count',0)+1,
            'corrective_instructions':audit.get('reflexion_note') if audit.get('needs_correction') else None,
            **self.decision(state,'auditor','Validate source quotes and PMID identities; accept or re-plan once',['quote_validation','citation_identity_gate'], {'audit_status':audit.get('audit_status'),'needs_correction':audit.get('needs_correction')})}
