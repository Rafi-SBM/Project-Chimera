"""Workspace contracts: domains, datasets, feedback, follow-ups, and request errors."""
import json
import uuid

import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend.agents.analyst import AnalystAgent
from backend.agents.communicator import CommunicatorAgent
from backend.agents.nasa_data_sources import NASADataSourceManager
from backend.catalog import CATEGORY_KEYWORDS, matches_category, metadata_values, search_datasets
from backend.database import Base, ResearchFeedback, SessionLocal, engine

TITLES = [
    'Neuronal changes after spaceflight', 'Neurovestibular adaptation in astronauts', 'Bone loss in mice',
    'Titanium implants in rabbits', 'Radiation response of Arabidopsis roots', 'Cytokine release in crews',
]
DATASETS = [
    {'accession': 'OSD-1', 'title': 'Bone loss in flight mice', 'organism': 'Mus musculus', 'description': 'Femur RNA.'},
    {'accession': 'OSD-10', 'title': 'Drosophila immunity', 'organism': 'Drosophila melanogaster', 'description': 'Infection in microgravity.'},
    {'accession': 'OSD-20', 'title': 'Microbial survey', 'organism': "['Not Applicable', 'Mus musculus']", 'description': 'Swabs collected in the cabin.'},
]


@pytest.fixture
def client(monkeypatch):
    Base.metadata.create_all(engine)
    publications = [{'id': i, 'title': title, 'year': '2024', 'url': f'https://example.org/{i}', 'abstract': ''} for i, title in enumerate(TITLES)]
    monkeypatch.setattr(main, 'ensure_orchestrator_initialized', lambda: None)
    monkeypatch.setattr(main.orchestrator, 'is_initialized', True)
    monkeypatch.setattr(main.orchestrator.librarian, 'publications_cache', publications)
    monkeypatch.setattr(main.orchestrator.librarian, 'get_all_publications', lambda: publications)
    monkeypatch.setattr(main.orchestrator.librarian, '_domains', None)
    monkeypatch.setitem(main.orchestrator.nasa_data.sources['biological_physical'], 'data', DATASETS)
    monkeypatch.setattr(main._rate_limiter, 'enforce', lambda *args: None)
    with_client = TestClient(main.app)
    yield with_client


def sign_up(client):
    email = f'{uuid.uuid4().hex}@example.org'
    token = client.post('/auth/register', json={'email': email, 'password': 'StrongPassword123!'}).json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def test_domain_counts_equal_their_publication_lists(client):
    counts = {item['name']: item['count'] for item in client.get('/api/categories').json()['categories']}
    assert counts['Neuroscience'] == 2
    for name in CATEGORY_KEYWORDS:
        assert client.get(f'/api/categories/{name}/publications').json()['total'] == counts.get(name, 0)


def test_unknown_domain_is_reported_and_word_fragments_do_not_match(client):
    assert client.get('/api/categories/Astrology/publications').status_code == 404
    assert not matches_category('Titanium implants in rabbits', 'Plant Biology')


def test_source_catalog_reports_the_publication_collection(client):
    assert client.get('/api/sources').json()['sources']['pmc']['count'] == len(TITLES)


def test_dataset_browser_searches_filters_and_pages(client):
    assert client.get('/api/datasets', params={'page_size': 2}).json()['total'] == 3
    assert len(client.get('/api/datasets', params={'page_size': 2, 'page': 2}).json()['items']) == 1
    assert [item['accession'] for item in client.get('/api/datasets', params={'query': 'mice bone'}).json()['items']] == ['OSD-1']
    assert [item['accession'] for item in client.get('/api/datasets', params={'query': 'OSD-1'}).json()['items']] == ['OSD-1']
    filtered = client.get('/api/datasets', params={'organism': 'Mus musculus'}).json()
    assert filtered['total'] == 2
    assert {'name': 'Mus musculus', 'count': 2} in filtered['organisms']
    assert client.get('/api/datasets', params={'query': 'in the'}).json()['total'] == 0


def test_osdr_lists_stored_as_text_are_readable():
    assert metadata_values("['Not Applicable', 'Mus musculus']") == ['Mus musculus']
    assert metadata_values('Spaceflight; Infection') == ['Spaceflight', 'Infection']
    assert metadata_values(None) == []


def test_nasa_agent_ignores_common_words():
    manager = NASADataSourceManager()
    manager.sources = {'biological_physical': {'data': DATASETS}}
    found = manager.search_dynamic_sources('How does microgravity affect bone loss in mice?')
    assert [item['accession'] for item in found] == ['OSD-1']
    assert manager.search_dynamic_sources('Give me a chocolate cake recipe in the oven') == []
    assert search_datasets(DATASETS, 'how does the') == []


def test_feedback_is_stored_without_langfuse_and_can_be_revised(client):
    trace = uuid.uuid4().hex
    assert client.post('/api/feedback', json={'trace_id': trace, 'score': 1, 'query': 'bone', 'persona': 'Manager'}).status_code == 200
    assert client.post('/api/feedback', json={'trace_id': trace, 'score': 0, 'comment': ' Missing doses '}).status_code == 200
    with SessionLocal() as db:
        rows = db.query(ResearchFeedback).filter(ResearchFeedback.trace_id == trace).all()
    assert [(row.score, row.comment, row.user_id) for row in rows] == [(0, 'Missing doses', None)]
    assert client.post('/api/feedback', json={'trace_id': trace, 'score': 2}).status_code == 422


def test_feedback_belongs_to_the_reader_who_wrote_it(client):
    trace = uuid.uuid4().hex
    assert client.post('/api/feedback', json={'trace_id': trace, 'score': 1}, headers=sign_up(client)).status_code == 200
    assert client.post('/api/feedback', json={'trace_id': trace, 'score': 0}).status_code == 409


def test_stream_rejects_bad_requests_with_an_http_status(client, monkeypatch):
    async def unexpected(**kwargs):
        raise AssertionError('Rejected requests must not start research')
    monkeypatch.setattr(main.orchestrator, 'process_query', unexpected)
    expired = client.get('/query/stream', params={'question': 'bone'}, headers={'Authorization': 'Bearer expired'})
    assert expired.status_code == 401
    assert 'sign in again' in expired.json()['detail']
    assert client.get('/query/stream', params={'question': '   '}).status_code == 422


def analysis(**values):
    return {'highlighted_concepts': ['microgravity', 'bone', 'mice'], 'knowledge_gaps': [], **values}


@pytest.mark.parametrize('persona', ['Research Scientist', 'Mission Architect', 'Flight Director', 'Executive Leader', 'Manager'])
def test_follow_ups_stand_alone(persona):
    questions = CommunicatorAgent().generate_follow_ups(analysis(), persona, 'How does microgravity affect bone loss in mice?')
    assert len(questions) == 3
    assert all('bone' in text and 'microgravity' in text and 'mice' in text for text in questions)


def test_follow_ups_use_written_gaps_and_skip_unanswerable_questions():
    communicator = CommunicatorAgent()
    gap = 'Does bone recover fully after 30 days on the ground?'
    questions = communicator.generate_follow_ups(analysis(knowledge_gaps=[gap + ' [S1]', gap[:-1] + ' [S2]?']), 'Manager', 'bone')
    assert questions[0] == gap
    assert sum('recover fully' in text for text in questions) == 1
    assert communicator.generate_follow_ups(analysis(analysis_method='No Data'), 'Manager', 'cake') == []
    unknown = communicator.generate_follow_ups({'highlighted_concepts': [], 'knowledge_gaps': []}, 'Manager', 'Tardigrade survival?')
    assert all('Tardigrade survival' in text for text in unknown)


def test_concepts_are_unique_ordered_and_whole_words():
    concepts = {'Bone', 'bone', 'microgravity', 'Rat', 'Mice', 'mice'}
    assert AnalystAgent.order_concepts('Rate of bone loss: microgravity and mice', concepts) == ['bone', 'microgravity', 'mice']


def test_compact_bm25_scores_match_the_reference_implementation():
    import numpy as np
    from rank_bm25 import BM25Okapi
    from backend.sparse_index import SparseBM25
    corpus = [text.lower().split() for text in [
        'bone loss in mice during flight', 'bone density and bone strength', 'plant roots in orbit',
        'mice in flight in orbit', 'radiation dose in cells',
    ]]
    compact, reference = SparseBM25(corpus), BM25Okapi(corpus)
    for query in ['bone mice', 'bone bone loss', 'in', 'unknown words', '']:
        np.testing.assert_allclose(compact.get_scores(query.split()), reference.get_scores(query.split()), rtol=1e-12)


def test_chat_sources_keep_the_numbering_of_the_brief(client):
    urls = ['https://example.org/4', 'https://example.org/0', 'https://unknown.example/', 'https://example.org/2']
    resolved = main.orchestrator.librarian.resolve_source_urls(urls)
    assert [pub['id'] for pub in resolved] == [4, 0, 2]


def test_dataset_counts_agree_after_a_live_refresh(client):
    shown = client.get('/api/datasets').json()['total']
    sources = client.get('/api/sources').json()['sources']
    assert sources['osdr']['count'] == sources['genelab']['count'] == shown
    assert client.get('/api/stats').json()['dataset_records'] == shown


def test_startup_names_the_missing_local_model():
    from scripts.check_local_model import missing_model_message
    assert missing_model_message('omniroute', 'qwen3:4b-instruct', None) is None
    assert missing_model_message('ollama', 'qwen3:4b-instruct', ['qwen3:4b-instruct']) is None
    assert missing_model_message('ollama', 'mistral', ['mistral:latest']) is None
    assert 'setup_ollama.sh qwen3:4b-instruct' in missing_model_message('ollama', 'qwen3:4b-instruct', ['other:1b'])
    assert 'not reachable' in missing_model_message('ollama', 'qwen3:4b-instruct', None)


def test_refreshed_listings_survive_a_restart(tmp_path):
    def manager():
        restarted = NASADataSourceManager()
        restarted.cache_file = str(tmp_path / 'nasa.json')
        restarted.sources['biological_physical']['data'] = [{'accession': 'OSD-1', 'title': 'Full title'}, {'accession': 'OSD-9', 'title': 'New in snapshot'}]
        return restarted
    saved = {'data': [{'accession': 'OSD-1', 'title': 'OSD-1'}, {'accession': 'OSD-2', 'title': 'OSD-2'}], 'status': 'success', 'last_fetch': '2026-12-01T10:00:00'}
    (tmp_path / 'nasa.json').write_text(json.dumps({'sources': {'biological_physical': saved, 'taskbook': {'data': [], 'status': 'error_403', 'last_fetch': None}}, 'stats': {'last_update': '2026-12-01T10:00:00'}}))
    restarted = manager()
    restarted.restore_saved_listings()
    source = restarted.sources['biological_physical']
    assert [(item['accession'], item['title']) for item in source['data']] == [('OSD-1', 'Full title'), ('OSD-2', 'OSD-2'), ('OSD-9', 'New in snapshot')]
    assert source['status'] == 'cached' and restarted.stats['last_update'].year == 2026
    assert restarted.sources['taskbook']['status'] == 'not_fetched'
    (tmp_path / 'nasa.json').write_text('{broken')
    damaged = manager()
    damaged.restore_saved_listings()
    assert len(damaged.sources['biological_physical']['data']) == 2 and damaged.stats['last_update'] is None
