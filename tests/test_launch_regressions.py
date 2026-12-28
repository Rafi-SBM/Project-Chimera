"""Regression coverage for the failures found during the launch audit.

Run with isolated settings from tests/conftest.py; never touches the user's DB or provider.
"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.evidence import render_citations, source_excerpt
from backend.llm_client import OSSLLMClient
from backend.langgraph_workflow import ChimeraLangGraphWorkflow
from backend.agents.orchestrator import OrchestratorAgent
from backend.agents.auditor import AuditorAgent
from backend.database import Base, engine
import backend.main as main


@pytest.fixture(autouse=True)
def provider_health():
    OSSLLMClient._health.clear()
    yield
    OSSLLMClient._health.clear()


def test_failed_generation_tries_ollama_without_sending_primary_credentials(monkeypatch):
    client = OSSLLMClient()
    client.enable_fallback = True
    calls = []
    async def request(provider, *args):
        calls.append(provider)
        if provider == 'omniroute':
            raise ValueError('Invalid provider output')
        return 'Fallback response'
    monkeypatch.setattr(client, '_request', request)
    assert asyncio.run(client.agenerate('test')) == 'Fallback response'
    assert calls == ['omniroute', 'ollama']
    assert client.get_status()['generation_verified'] is True
    assert client.get_status()['provider'] == 'ollama'


def test_model_request_has_wall_clock_deadline(monkeypatch):
    client = OSSLLMClient()
    client.timeout = 0.02
    client.enable_fallback = False
    async def slow_request(*args):
        await asyncio.sleep(10)
    monkeypatch.setattr(client, '_request', slow_request)
    with pytest.raises(RuntimeError, match='deadline exceeded'):
        asyncio.run(asyncio.wait_for(client.agenerate('test'), timeout=0.5))
    assert client.get_status()['generation_verified'] is False


def test_citations_never_attach_an_unrelated_source_by_position():
    evidence = [{'url': 'https://example.org/first'}, {'url': 'https://example.org/second'}]
    assert render_citations('Unsupported claim.', evidence) == 'Unsupported claim.'
    assert render_citations('Claim [S2].', evidence) == 'Claim [2](https://example.org/second).'
    assert 'unsupported source' in render_citations('Claim [S99].', evidence)


def test_failed_audit_retries_once_then_stops():
    workflow = ChimeraLangGraphWorkflow.__new__(ChimeraLangGraphWorkflow)
    state = {'analysis': {'audit': {'needs_correction': True}}, 'iteration_count': 1}
    assert workflow.route_after_audit(state) == 'self_correct'
    state['iteration_count'] = 2
    assert workflow.route_after_audit(state) == 'proceed'


def test_missing_citations_cannot_pass_audit():
    audit = AuditorAgent().audit_and_reflect('bone', {'consensus': 'Bone loss occurs.'}, [{'abstract': 'Evidence about bone loss'}])
    assert audit['is_grounded'] is False
    assert audit['needs_correction'] is True


def test_provider_score_cannot_override_failed_grounding(monkeypatch):
    auditor = AuditorAgent()
    monkeypatch.setattr(auditor.llm, 'is_available', lambda: True)
    monkeypatch.setattr(auditor.llm, 'generate_json', lambda *args, **kwargs: {'grounding_score': 0.1, 'is_grounded': False, 'audit_status': 'PASSED', 'needs_correction': False})
    audit = auditor.audit_and_reflect('bone', {'consensus': 'Claim [S1]'}, [{'abstract': 'Evidence'}])
    assert audit['audit_status'] == 'UNVERIFIED'
    assert audit['needs_correction'] is True


def test_degraded_results_are_not_cached(monkeypatch):
    orchestrator = OrchestratorAgent()
    orchestrator.is_initialized = True
    response = {'brief': {'confidence': 'Unverified'}, 'audit': {'is_grounded': False}}
    monkeypatch.setattr(orchestrator, '_get_cached_query', lambda *args: None)
    monkeypatch.setattr(orchestrator.workflow, 'run', AsyncMock(return_value={'response': response}))
    saved = []
    monkeypatch.setattr(orchestrator, '_save_cached_query', lambda *args: saved.append(args))
    assert asyncio.run(orchestrator.process_query('test'))['success'] is True
    assert saved == []


@pytest.fixture
def client(monkeypatch):
    Base.metadata.create_all(engine)
    publications = [{'id': 0, 'title': 'Bone loss in mice', 'year': '2025', 'url': 'https://example.org/bone', 'abstract': 'Mice lost bone density under microgravity.', 'pmid': '123', 'pmcid': ''}]
    monkeypatch.setattr(main, 'ensure_orchestrator_initialized', lambda: None)
    monkeypatch.setattr(main.orchestrator.librarian, 'get_all_publications', lambda: publications)
    monkeypatch.setattr(main.orchestrator.librarian, 'hybrid_search', lambda *args, **kwargs: {'results': publications})
    from backend.agents.analyst import AnalystAgent
    monkeypatch.setattr(main.orchestrator, 'analyst', AnalystAgent(SimpleNamespace(graph={'subjects': {}, 'stressors': {}})))
    monkeypatch.setattr(main.chat_llm, 'agenerate', AsyncMock(return_value='Bone density decreased [S1].'))
    monkeypatch.setattr(main.chat_llm, 'is_available', lambda: True)
    monkeypatch.setattr(main._rate_limiter, 'enforce', lambda *args: None)
    # No lifespan: tests explicitly use a disposable database and small source fixture.
    with TestClient(main.app) as test_client:
        yield test_client


def test_chat_resolves_real_source_text_and_preserves_conversation(client):
    import uuid
    email = f'{uuid.uuid4().hex}@example.org'
    token = client.post('/auth/register', json={'email': email, 'password': 'StrongPassword123!'}).json()['access_token']
    headers = {'Authorization': f'Bearer {token}'}
    payload = {'message': 'What happened to the mice?', 'context': {'evidence': [{'url': 'https://example.org/bone', 'abstract': 'UNTRUSTED_BROWSER_TEXT'}]}}
    first = client.post('/api/chat', json=payload, headers=headers).json()
    assert first['mode'] == 'llm'
    prompt = main.chat_llm.agenerate.call_args.args[0]
    assert 'Mice lost bone density' in prompt
    assert 'UNTRUSTED_BROWSER_TEXT' not in prompt
    payload['session_id'] = first['session_id']
    second = client.post('/api/chat', json=payload, headers=headers).json()
    assert second['session_id'] == first['session_id']
    restored = client.get('/api/chat/sessions/' + first['session_id'], headers=headers).json()
    assert len(restored['messages']) == 4
    assert restored['messages'][0]['role'] == 'user'
    assert first['verified'] is False


def test_chat_resolves_canonical_pubmed_links_without_changing_sources(client, monkeypatch):
    def unexpected_search(*args, **kwargs):
        raise AssertionError('A selected source must resolve without a new search')
    monkeypatch.setattr(main.orchestrator.librarian,'hybrid_search',unexpected_search)
    response = client.post('/api/chat',json={'message':'Which organism was studied?',
        'context':{'evidence':[{'url':'https://pubmed.ncbi.nlm.nih.gov/123/', 'abstract':'untrusted browser text'}]}})
    assert response.status_code == 200
    prompt = main.chat_llm.agenerate.call_args.args[0]
    assert 'Mice lost bone density' in prompt
    assert 'untrusted browser text' not in prompt


def test_chat_session_cannot_be_read_by_another_user(client):
    assert client.get('/api/chat/sessions/private-session').status_code == 401


def test_health_does_not_claim_verified_generation(client):
    state = client.get('/health').json()
    assert state['status'] == 'degraded'
    assert state['llm']['generation_verified'] is False
    assert client.get('/readyz').status_code == 503


def test_source_excerpt_without_full_text_uses_actual_abstract():
    assert source_excerpt({'abstract': 'An actual source abstract.'}) == 'An actual source abstract.'


def test_model_cannot_invent_a_citation_url():
    assert render_citations('Claim [study](https://invented.example/paper).', [{'url': 'https://example.org/real'}]) == 'Claim [unsupported source].'


def test_retry_after_recovers_a_rate_limited_provider(monkeypatch):
    import httpx
    client = OSSLLMClient()
    client.enable_fallback = False
    attempts = []
    async def request(*args):
        attempts.append(1)
        if len(attempts) == 1:
            response = httpx.Response(429, headers={'Retry-After': '0.1'}, request=httpx.Request('POST', 'https://provider.example'))
            raise httpx.HTTPStatusError('rate limited', request=response.request, response=response)
        return 'Recovered'
    monkeypatch.setattr(client, '_request', request)
    assert asyncio.run(client.agenerate('test')) == 'Recovered'
    assert len(attempts) == 2


def test_graph_endpoint_returns_source_backed_links(client, monkeypatch):
    from backend.knowledge_graph import BiologicalKnowledgeGraph
    graph = BiologicalKnowledgeGraph()
    graph.build([{'id': 0, 'title': 'Bone loss in mice', 'subjects': ['Mice'], 'stressors': ['Microgravity'], 'url': 'https://example.org/bone', 'abstract': 'Bone remodeling changed.'}])
    monkeypatch.setattr(main.orchestrator.cartographer, 'knowledge_graph', graph)
    response = client.post('/visualize', json={'query': 'bone'})
    assert response.status_code == 200
    data = response.json()
    assert any(node['type'] == 'publication' for node in data['nodes'])
    assert any(link['relation'] == 'studies' for link in data['links'])


def test_expired_token_is_not_silently_treated_as_a_guest(client):
    assert client.get('/auth/me', headers={'Authorization': 'Bearer invalid'}).status_code == 401


def test_graph_executes_one_corrective_analysis_pass():
    analyses = []
    class Team:
        is_initialized = True
        nasa_data = SimpleNamespace(name='NASA')
        analyst = SimpleNamespace(name='Analyst')
        name = 'Orchestrator'
        def emit_log(self, *args):
            pass
        async def plan_research(self, query, persona, feedback=None):
            return {'queries':[query], 'intent':'overview', 'source_policy':'indexed', 'mode':'policy_fallback'}
        async def gather_research_candidates(self, plan):
            return {'semantic':[], 'keyword':[], 'phrase':[]}
        async def expand_research_graph(self, query, candidates, plan):
            return {'results':[], 'metadata':{}}
        async def synthesize_persona_async(self, analysis, persona, query):
            return analysis
        async def fetch_live_data(self, query, refresh=True):
            return []
        async def run_analysis_async(self, query, live_data, corrective_instructions=None, retrieval_result=None, persona="Research Scientist"):
            analyses.append(corrective_instructions)
            return {'consensus': 'Claim [S1]', 'confidence': 'High', 'source_publications':[{'identity_verification':{'status':'verified'}}]}
        async def review_analysis_async(self, analysis):
            return analysis
        async def audit_and_reflect_async(self, analysis, query):
            return {**analysis, 'audit': {'needs_correction': len(analyses) == 1, 'is_grounded': len(analyses) > 1, 'grounding_score': 0.9 if len(analyses) > 1 else 0.1, 'reflexion_note': 'Use supported claims only'}}
        def build_response(self, analysis, **kwargs):
            return analysis
    workflow = ChimeraLangGraphWorkflow(Team())
    result = asyncio.run(workflow.run('bone', 'Research Scientist', 'test-correction'))
    assert len(analyses) == 2
    assert analyses[1] == 'Use supported claims only'
    assert result['response']['audit']['is_grounded'] is True
    roles = ['orchestrator','nasa_data','librarian','cartographer','analyst','communicator','reviewer','auditor']
    assert [item['agent_id'] for item in result['response']['agent_decisions']] == roles * 2
    assert [item['iteration'] for item in result['response']['agent_decisions']] == [1]*8 + [2]*8


def test_audit_requires_a_real_quote_from_the_cited_source(monkeypatch):
    auditor = AuditorAgent()
    monkeypatch.setattr(auditor.llm, 'is_available', lambda: True)
    quote = 'Microgravity exposure reduced bone density in the mice.'
    response = {'claim_checks': [{'claim_id': 'C1', 'source_id': 'S1', 'supported': True, 'quote': quote}]}
    monkeypatch.setattr(auditor.llm, 'generate_json', lambda *args, **kwargs: response)
    sources = [{'abstract': quote}]
    audit = auditor.audit_and_reflect('bone', {'consensus': 'Bone density fell [S1].'}, sources)
    assert audit['is_grounded'] is True
    response['claim_checks'][0]['quote'] = 'Invented evidence that is not in the source.'
    audit = auditor.audit_and_reflect('bone', {'consensus': 'Bone density fell [S1].'}, sources)
    assert audit['is_grounded'] is False
    assert audit['needs_correction'] is True


def test_manual_nasa_refresh_bypasses_fresh_cache(monkeypatch, tmp_path):
    from datetime import datetime
    from backend.agents.nasa_data_sources import NASADataSourceManager
    manager = NASADataSourceManager()
    manager.allow_live_fetch = True
    manager.cache_file = str(tmp_path / 'nasa.json')
    manager.stats['last_update'] = datetime.now()
    fetch = AsyncMock(return_value=[])
    monkeypatch.setattr(manager, 'fetch_biological_physical_data', fetch)
    monkeypatch.setattr(manager, 'fetch_nslsl_data', AsyncMock(return_value=[]))
    monkeypatch.setattr(manager, 'fetch_taskbook_data', AsyncMock(return_value=[]))
    asyncio.run(manager.fetch_all_sources())
    assert fetch.await_count == 0
    asyncio.run(manager.fetch_all_sources(force=True))
    assert fetch.await_count == 1
