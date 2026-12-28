"""Preserve evidence checks while avoiding duplicate synthesis and source prefill."""
from types import SimpleNamespace
import pytest

from backend.agent_planning import PERSONA_OBJECTIVES
from backend.agents.analyst import AnalystAgent
from backend.agents.communicator import CommunicatorAgent
from backend.agents.reviewer import ReviewerAgent
from backend.agents.auditor import AuditorAgent
from backend.evidence import RESEARCH_SYSTEM, SynthesisPayload
from backend.llm_client import OSSLLMClient

SOURCES = [{'title':'Bone density in mice','url':'https://example.org/bone',
            'abstract':'Microgravity reduced bone density in the mice.'}]
SYNTHESIS = {'consensus':'Bone density fell [S1].','contradictions':[],
             'knowledge_gaps':[],'confidence':'Limited'}


def test_personas_are_generated_once_then_still_reviewed_and_audited(monkeypatch):
    analyst = AnalystAgent(SimpleNamespace(graph={'subjects':{},'stressors':{}}))
    communicator = CommunicatorAgent()
    monkeypatch.setattr(analyst.llm,'is_available',lambda:True)
    prompts = []
    def generate(prompt,**kwargs):
        prompts.append(prompt)
        assert kwargs['system_prompt'] == RESEARCH_SYSTEM
        return SYNTHESIS
    monkeypatch.setattr(analyst.llm,'generate_json',generate)
    def duplicate(*args,**kwargs):
        raise AssertionError('An already-generated audience synthesis must not be regenerated')
    monkeypatch.setattr(communicator.llm,'generate_json',duplicate)
    for persona,objective in PERSONA_OBJECTIVES.items():
        analysis = analyst.analyze_query_with_ai('bone',SOURCES,persona=persona)
        assert objective in prompts[-1]
        result = communicator.synthesize_for_persona(analysis,persona,'bone')
        assert result['persona_synthesis_origin'] == 'analyst'
        assert result['consensus'] == SYNTHESIS['consensus']
        assert 'audit' not in result  # Reuse never fabricates an audit result.
    assert len(set(prompts)) == len(PERSONA_OBJECTIVES)


def test_independent_stages_share_only_the_evidence_prefix(monkeypatch):
    analyst = AnalystAgent(SimpleNamespace(graph={'subjects':{},'stressors':{}}))
    reviewer = ReviewerAgent();auditor = AuditorAgent()
    prompts = [];systems = []
    def synthesis(prompt,**kwargs):
        prompts.append(prompt);systems.append(kwargs['system_prompt'])
        return SYNTHESIS
    def audit(prompt,**kwargs):
        prompts.append(prompt);systems.append(kwargs['system_prompt'])
        return {'claim_checks':[{'claim_id':'C1','source_id':'S1','evidence_id':'S1:E1','supported':True}]}
    for client in [analyst.llm,reviewer.ai_client,auditor.llm]:
        monkeypatch.setattr(client,'is_available',lambda:True)
    monkeypatch.setattr(analyst.llm,'generate_json',synthesis)
    monkeypatch.setattr(reviewer.ai_client,'generate_json',synthesis)
    monkeypatch.setattr(auditor.llm,'generate_json',audit)
    analysis = analyst.analyze_query_with_ai('bone',SOURCES)
    reviewed = reviewer.verify({**SYNTHESIS,'_research_query':'bone'},analysis['source_publications'])
    result = auditor.audit_and_reflect('bone',reviewed,analysis['source_publications'])
    prefixes = [prompt.split('ASSIGNED ROLE:',1)[0] for prompt in prompts]
    assert len(set(prefixes)) == 1
    assert len(set(prompts)) == 3
    assert systems == [RESEARCH_SYSTEM]*3
    assert result['is_grounded'] and result['claim_checks'][0]['quote'] == SOURCES[0]['abstract']


def test_reused_synthesis_is_not_relabelled_as_another_audience(monkeypatch):
    communicator = CommunicatorAgent()
    calls = []
    monkeypatch.setattr(communicator.llm,'generate_json',lambda *args,**kwargs:calls.append(args) or SYNTHESIS)
    analysis = {**SYNTHESIS,'_research_query':'bone','synthesis_persona':'Research Scientist',
                'persona_synthesis_status':'generated','source_publications':SOURCES}
    result = communicator.synthesize_for_persona(analysis,'Mission Architect','bone')
    assert len(calls) == 1 and result['persona_synthesis_origin'] == 'communicator'


def test_provider_metrics_are_real_counts_and_ms_without_source_text():
    metrics = OSSLLMClient.ollama_metrics({'prompt_eval_count':200,'prompt_eval_cached_count':180,
        'eval_count':40,'prompt_eval_duration':250_000_000,'eval_duration':1_000_000_000,
        'prompt':'PRIVATE TEXT','response':'PRIVATE TEXT'})
    assert metrics == {'input_tokens':200,'cached_input_tokens':180,'output_tokens':40,
                       'prompt_eval_ms':250.0,'generation_ms':1000.0}
    assert OSSLLMClient.ollama_metrics({}) == {}


def test_explicit_passage_citations_keep_their_source_mapping():
    result = SynthesisPayload.model_validate({**SYNTHESIS,'consensus':'Claim [S2:E9].',
        'knowledge_gaps':['A question [S1:E1]?']})
    assert result.consensus == 'Claim [S2].'
    assert result.knowledge_gaps == ['A question [S1]?']


@pytest.mark.parametrize('passage_id',['S-1:E1','s1:e1','[S1:E1]','`S1:E1`'])
def test_audit_id_formatting_cannot_invent_or_switch_sources(monkeypatch,passage_id):
    auditor = AuditorAgent()
    monkeypatch.setattr(auditor.llm,'is_available',lambda:True)
    payload = {'claim_checks':[{'claim_id':'C1','source_id':'S1','evidence_id':passage_id,'supported':True}]}
    monkeypatch.setattr(auditor.llm,'generate_json',lambda *args,**kwargs:payload)
    result = auditor.audit_and_reflect('bone',SYNTHESIS,SOURCES)
    assert result['is_grounded']
    assert result['claim_checks'][0]['quote'] == SOURCES[0]['abstract']
    payload['claim_checks'][0]['evidence_id'] = 'S-2:E1'
    assert not auditor.audit_and_reflect('bone',SYNTHESIS,SOURCES*2)['is_grounded']
    payload['claim_checks'][0]['evidence_id'] = 'S-1:E999'
    assert not auditor.audit_and_reflect('bone',SYNTHESIS,SOURCES)['is_grounded']
