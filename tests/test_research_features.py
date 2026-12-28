"""Scientific identity, graph recall, and workflow contracts without network calls."""
import asyncio
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import networkx as nx
import pytest

from backend.agent_planning import PERSONA_OBJECTIVES, ResearchPlan, ResearchPlanner
from backend.agents.communicator import CommunicatorAgent
from backend.agents.analyst import AnalystAgent
from backend.agents.librarian import LibrarianAgent
from backend.graph_retrieval import GraphRetrieval
from backend.knowledge_graph import BiologicalKnowledgeGraph
from backend.langgraph_workflow import ChimeraLangGraphWorkflow
from backend.main import QueryRequest
from backend.pubmed import PubMedVerifier, parse_pubmed_xml
from backend.agents.orchestrator import OrchestratorAgent
from backend.retrieval import HybridRetrievalService
from backend.agents.auditor import AuditorAgent
from backend.evidence import source_passages, source_excerpt


XML = '''<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID>
<Article><ArticleTitle>Bone <i>loss</i> in mice</ArticleTitle>
<Abstract><AbstractText>Microgravity reduced bone density in mice.</AbstractText></Abstract>
<Journal><ISSN>1234-5678</ISSN><Title>Space Biology</Title></Journal>
<AuthorList><Author><ForeName>Ada</ForeName><LastName>Smith</LastName>
<Identifier Source="ORCID">0000-0001</Identifier></Author></AuthorList></Article>
<MeshHeadingList><MeshHeading><DescriptorName UI="D001">Bone Density</DescriptorName></MeshHeading></MeshHeadingList>
<ChemicalList><Chemical><NameOfSubstance UI="D002">Calcium</NameOfSubstance></Chemical></ChemicalList>
</MedlineCitation><PubmedData><ArticleIdList><ArticleId IdType="pmc">PMC456</ArticleId>
</ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>'''


def verifier_with_record(tmp_path, age=0):
    verifier = PubMedVerifier(tmp_path / 'identities.sqlite3')
    record = parse_pubmed_xml(XML)['123']
    with sqlite3.connect(verifier.path) as db:
        db.execute('INSERT INTO records VALUES (?,?,?)', ('123', json.dumps(record), time.time()-age))
    return verifier


def test_pubmed_xml_preserves_identifiers_and_indexed_provenance():
    record = parse_pubmed_xml(XML)['123']
    assert record['title'] == 'Bone loss in mice'
    assert record['pmcid'] == 'PMC456'
    assert record['authors'][0]['orcid'] == '0000-0001'
    graph = BiologicalKnowledgeGraph()
    stats = graph.build([{**record, 'id': 1}])
    assert {'author','mesh_term','chemical','journal'} <= set(stats['node_types'])
    assert graph.graph['publication:1']['mesh_term:D001'][0]['source_pmid'] == '123'
    with pytest.raises(ValueError):
        parse_pubmed_xml('<!ENTITY bad SYSTEM "file:///etc/passwd">')


def test_identity_check_uses_canonical_text_and_rejects_wrong_title_or_pmc(tmp_path):
    verifier = verifier_with_record(tmp_path)
    publication = {'pmid':'123','title':'Bone loss in mice','pmcid':'PMC456',
                   'abstract':'Outdated local text','url':'https://example.org/wrong-link'}
    result = verifier.verify([publication])[0]
    assert result['identity_verification']['status'] == 'verified'
    assert result['url'] == 'https://pubmed.ncbi.nlm.nih.gov/123/'
    assert result['abstract'] == 'Microgravity reduced bone density in mice.'
    assert verifier.verify([{**publication,'title':'Unrelated plant study'}])[0]['identity_verification']['status'] == 'mismatch'
    assert verifier.verify([{**publication,'pmcid':'PMC999'}])[0]['identity_verification']['status'] == 'mismatch'
    assert publication['url'] == 'https://example.org/wrong-link'


def test_old_or_missing_identity_does_not_appear_verified(tmp_path):
    verifier = verifier_with_record(tmp_path, age=40*86400)
    statuses = [pub['identity_verification']['status'] for pub in verifier.verify([
        {'pmid':'123','title':'Bone loss in mice'}, {'pmid':'999','title':'Missing'}, {'title':'No PMID'}])]
    assert statuses == ['stale','unverified','unverified']


def test_graph_retrieves_source_missing_from_initial_rankings_and_reuses_communities(tmp_path):
    publications = [
        {'id':1,'title':'Spaceflight mechanisms','abstract':'TP53 response'},
        {'id':2,'title':'An independently indexed experiment','abstract':'TP53 response'},
        {'id':3,'title':'Unrelated botany','abstract':'Plant growth'},
    ]
    graph = nx.MultiDiGraph()
    for pub in publications:
        graph.add_node(f"publication:{pub['id']}", type='publication')
    graph.add_node('gene:tp53',type='gene',name='TP53')
    graph.add_node('chemical:calcium',type='chemical',name='Calcium')
    graph.add_edge('publication:1','gene:tp53',relation='mentions')
    graph.add_edge('publication:2','gene:tp53',relation='mentions')
    graph.add_edge('publication:3','chemical:calcium',relation='investigates_substance')
    cache = tmp_path / 'communities.json'
    retriever = GraphRetrieval(graph, publications, cache)
    results, metadata = retriever.search('TP53', [publications[0]])
    assert {pub['id'] for pub in results} == {1,2}
    assert results[1]['_graph_paths'][0]['entity'] == 'TP53'
    assert metadata['communities'][0]['method'].startswith('Louvain')
    assert GraphRetrieval(graph, publications, cache).community_by_node == retriever.community_by_node
    _, focused = retriever.search('TP53 calcium', [], focus_types=['chemical'])
    assert [entity['id'] for entity in focused['matched_entities']] == ['chemical:calcium']


def test_retrieval_cache_copies_results_and_can_be_bypassed(monkeypatch):
    librarian = LibrarianAgent()
    librarian.is_initialized = True
    calls = []
    def gather(query, limit):
        calls.append(query)
        return {'keyword':[{'id':1,'title':'Bone loss','url':'https://example.org/1'}],
                'semantic':[], 'phrase':[], 'timings':{}}
    monkeypatch.setattr(librarian, 'gather_candidates', gather)
    first = librarian.hybrid_search('bone')
    first['results'][0]['title'] = 'Mutated by caller'
    second = librarian.hybrid_search('bone')
    assert second['metadata']['cache_hit'] is True
    assert second['results'][0]['title'] == 'Bone loss'
    assert len(calls) == 1
    assert librarian.hybrid_search('bone', use_cache=False)['metadata']['cache_hit'] is False
    assert len(calls) == 2


def test_persona_changes_scientific_prompt_before_review(monkeypatch):
    communicator = CommunicatorAgent()
    prompts = []
    def generate(prompt, **kwargs):
        prompts.append(prompt)
        return {'consensus':'Observed bone response [S1].','confidence':'Limited', 'knowledge_gaps':[]}
    monkeypatch.setattr(communicator.llm,'generate_json',generate)
    analysis = {'analysis_method':'AI synthesis','consensus':'Original [S1]',
                'source_publications':[{'abstract':'Observed bone response'}]}
    for persona in PERSONA_OBJECTIVES:
        output = communicator.synthesize_for_persona(analysis, persona, 'bone')
        assert output['persona_synthesis_status'] == 'generated'
        assert PERSONA_OBJECTIVES[persona] in prompts[-1]
    assert len(set(prompts)) == len(PERSONA_OBJECTIVES)
    assert analysis['consensus'] == 'Original [S1]'
    assert QueryRequest(query='bone',persona='Flight Director').persona == 'Flight Director'
    with pytest.raises(ValueError):
        QueryRequest(query='bone',persona='Invented persona')


@pytest.mark.parametrize('policy', ['indexed', 'indexed|refresh_if_stale'])
def test_planner_is_bounded_and_keeps_original_query(monkeypatch, policy):
    planner = ResearchPlanner()
    monkeypatch.setattr(planner.llm,'is_available',lambda:True)
    async def generate(*args, **kwargs):
        return {'queries':['focused TP53','another query'], 'intent':'mechanism',
                'graph_focus':['gene'],'source_policy':policy}
    monkeypatch.setattr(planner.llm,'agenerate_json',generate)
    monkeypatch.setattr('backend.agent_planning.get_settings',lambda:SimpleNamespace(enable_agent_planning=True))
    plan = asyncio.run(planner.plan('original question','Mission Architect'))
    assert plan['queries'] == ['original question','focused TP53']
    assert plan['source_policy'] == 'indexed'
    assert plan['mode'] == ('model_planned' if policy == 'indexed' else 'model_planned_with_policy_fallback')
    with pytest.raises(ValueError):
        ResearchPlan(queries=['x'],graph_focus=['arbitrary_tool'])


def test_identity_gate_cannot_pass_without_verified_sources():
    class Team:
        def emit_log(self,*args):
            pass
        async def audit_and_reflect_async(self,analysis,query):
            return {**analysis,'audit':{'is_grounded':True,'audit_status':'PASSED'}}
    workflow = ChimeraLangGraphWorkflow(Team())
    for sources in [[],[{'identity_verification':{'status':'stale'}}]]:
        state = asyncio.run(workflow.stage_auditor({'query':'bone','analysis':{'source_publications':sources}}))
        assert state['analysis']['audit']['is_grounded'] is False
        assert state['analysis']['audit']['identity_verification'] == 'unverified'


def test_answer_cache_cannot_keep_an_expired_identity_verified():
    now = datetime.now(timezone.utc)
    team = SimpleNamespace(cache_version=12, settings=SimpleNamespace(pubmed_verification_max_age_days=30))
    payload = {'audit':{'is_grounded':True},'persona_synthesis':{'status':'generated'},
               'evidence':[{'identity_verification':{'status':'verified','verified_at':now.isoformat()}}]}
    item = {'_meta':{'cache_version':12,'timestamp':now.isoformat()},'payload':payload}
    validate = lambda: OrchestratorAgent._validated_cached_payload(team,item)
    assert validate() is payload
    item['_meta']['timestamp'] = (now-timedelta(days=2)).isoformat()
    assert validate() is None
    item['_meta']['timestamp'] = now.isoformat()
    payload['evidence'][0]['identity_verification']['verified_at'] = (now-timedelta(days=31)).isoformat()
    assert validate() is None
    payload['evidence'][0]['identity_verification']['verified_at'] = 'invalid timestamp'
    assert validate() is None


def test_quarantined_records_cannot_consume_search_or_graph_slots(tmp_path):
    import csv
    path = tmp_path / 'papers.csv'
    with path.open('w') as f:
        writer = csv.DictWriter(f,fieldnames=['Title','PMID','PMC_ID','Abstract','Link'])
        writer.writeheader()
        writer.writerows([
            {'Title':'Bone density in mice','PMID':'1','Abstract':'microgravity bone density','Link':'https://example.org/1'},
            {'Title':'Mislabelled bone result','PMID':'2','Abstract':'microgravity bone density','Link':'https://example.org/2'},
            {'Title':'Plant root growth','PMID':'3','Abstract':'Plant roots','Link':'https://example.org/3'},
            {'Title':'Microbial biofilms','PMID':'4','Abstract':'Bacteria grow in biofilms','Link':'https://example.org/4'},
        ])
    librarian = LibrarianAgent()
    librarian._pubmed_metadata = {'1':{'title':'Bone density in mice','abstract':'Canonical mouse bone abstract'},
                                  '2':{'title':'An unrelated study'}}
    librarian.load_publications(str(path))
    assert librarian.get_statistics()['quarantined_publications'] == 1
    assert librarian.get_statistics()['bm25_documents'] == 3
    assert [pub['pmid'] for pub in librarian.bm25_search('bone')] == ['1']
    assert librarian.search_publications('mislabelled') == []
    assert librarian.resolve_source_urls({'https://pubmed.ncbi.nlm.nih.gov/1/'})[0]['abstract'] == 'Canonical mouse bone abstract'
    assert librarian.resolve_source_urls({'https://example.org/2'}) == []
    graph = BiologicalKnowledgeGraph();graph.build(librarian.get_all_publications())
    retriever = GraphRetrieval(graph.graph,librarian.get_all_publications())
    found, _ = retriever.search('bone',librarian.get_all_publications())
    assert all(pub['pmid'] != '2' for pub in found)


def test_score_cache_preserves_ranking_and_invalidates_changed_evidence(monkeypatch):
    service = HybridRetrievalService();service.enable_reranking = True
    calls = []
    class Model:
        def predict(self,pairs,**kwargs):
            calls.append(pairs)
            return [float('better' in text) for query,text in pairs]
    monkeypatch.setattr(service,'_get_reranker',lambda:Model())
    papers = [{'url':'https://example.org/a','title':'Bone','abstract':'A study'},
              {'url':'https://example.org/b','title':'Bone','abstract':'A better study'}]
    first, _ = service.retrieve(query='bone',semantic_results=papers,keyword_results=[],phrase_results=[],limit=2)
    second, meta = service.retrieve(query='bone',semantic_results=papers,keyword_results=[],phrase_results=[],limit=2)
    assert [p['url'] for p in first] == [p['url'] for p in second]
    assert meta['reranker_cache_hits'] == 2 and len(calls) == 1
    papers[0]['abstract'] = 'Changed source text'
    service.retrieve(query='bone',semantic_results=papers,keyword_results=[],phrase_results=[],limit=2)
    assert len(calls[-1]) == 1
    _, meta = service.retrieve(query='bone',semantic_results=papers,keyword_results=[],phrase_results=[],limit=2,use_cache=False)
    assert meta['reranker_cache_hits'] == 0 and len(calls[-1]) == 2


def test_quarantined_records_never_reach_the_reranker(monkeypatch):
    service = HybridRetrievalService();service.enable_reranking = True
    seen = []
    class Model:
        def predict(self,pairs,**kwargs):
            seen.extend(text for query,text in pairs)
            return [1.0]*len(pairs)
    monkeypatch.setattr(service,'_get_reranker',lambda:Model())
    docs = [{'url':'https://example.org/bad','title':'WRONG PMID','abstract':'Wrong article','_identity_status':'mismatch'},
            {'url':'https://example.org/good','title':'Correct','abstract':'A real abstract'}]
    result,_ = service.retrieve(query='test',semantic_results=docs,keyword_results=[],phrase_results=[])
    assert len(result) == 1 and all('WRONG PMID' not in text for text in seen)


def test_irrelevant_sources_are_rejected_before_scientific_generation(monkeypatch):
    service = HybridRetrievalService();service.enable_reranking = True
    class Model:
        def predict(self,pairs,**kwargs):
            return [-10.0]*len(pairs)
    monkeypatch.setattr(service,'_get_reranker',lambda:Model())
    results,meta = service.retrieve(query='Chocolate cake recipe',semantic_results=[
        {'title':'Bone loss in mice','abstract':'Mice in spaceflight','url':'https://example.org/bone'}],keyword_results=[],phrase_results=[])
    assert results == [] and meta['relevance_rejections'] == 1
    analyst = AnalystAgent(SimpleNamespace(graph={'subjects':{},'stressors':{}}))
    def unexpected_generation(*args,**kwargs):
        raise AssertionError('No relevant evidence must not generate a scientific finding')
    monkeypatch.setattr(analyst.llm,'generate_json',unexpected_generation)
    analysis = analyst.analyze_query('Chocolate cake recipe',retrieval_result={'results':results,'metadata':meta})
    assert analysis['analysis_method'] == 'No Data'
    assert analysis['evidence'] == []
    assert analysis['retrieval']['rejection_reason']


def test_auditor_quotes_only_selected_server_passages(monkeypatch):
    auditor = AuditorAgent()
    monkeypatch.setattr(auditor.llm,'is_available',lambda:True)
    quote = 'Microgravity reduced bone density in the mice.'
    payload = {'claim_checks':[{'claim_id':'C1','source_id':'S1','supported':True,
                               'evidence_id':'S1:E1','quote':'Invented model text'}]}
    monkeypatch.setattr(auditor.llm,'generate_json',lambda *args,**kwargs:payload)
    result = auditor.audit_and_reflect('bone',{'consensus':'Bone density fell [S1].'},[{'abstract':quote}])
    assert result['is_grounded']
    assert result['claim_checks'][0]['quote'] == quote
    payload['claim_checks'][0]['evidence_id'] = 'S1:E999'
    assert not auditor.audit_and_reflect('bone',{'consensus':'Bone density fell [S1].'},[{'abstract':quote}])['is_grounded']
    payload['claim_checks'][0]['evidence_id'] = 'S2:E1'
    assert not auditor.audit_and_reflect('bone',{'consensus':'Bone density fell [S1].'},[{'abstract':quote},{'abstract':quote}])['is_grounded']


def test_passage_catalog_is_literal_and_bounded():
    excerpt = ' '.join(f'word{i}' for i in range(100))+'.'
    passages, rendered = source_passages([{'abstract':excerpt}])
    assert len(passages)>1 and 'S1:E1' in rendered
    assert all(len(p['quote'].split())<=35 and p['quote'] in excerpt for p in passages.values())


def test_complete_abstract_results_survive_full_text_enrichment(tmp_path,monkeypatch):
    db = tmp_path/'evidence.sqlite3'
    with sqlite3.connect(db) as connection:
        connection.execute('CREATE TABLE full_text(pmcid TEXT PRIMARY KEY,full_text TEXT)')
        connection.execute('INSERT INTO full_text VALUES (?,?)',('PMC123','Supplemental full text about bone results. '*30))
    monkeypatch.setattr('backend.evidence.get_settings',lambda:SimpleNamespace(evidence_db_file=str(db),evidence_excerpt_chars=1800))
    abstract = ('Background information about the experiment. '*25)+'RESULTS: Bone density declined.'
    result = source_excerpt({'pmcid':'PMC123','abstract':abstract},'bone')
    assert abstract in result and len(result)<=1800
