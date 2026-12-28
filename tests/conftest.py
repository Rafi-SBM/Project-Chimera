"""All tests use isolated storage and make no external calls by default."""
import os
from pathlib import Path
import tempfile

TEST_DIR = Path(tempfile.mkdtemp(prefix='chimera-tests-'))
os.environ.update({
    'APP_ENV': 'development', 'SECRET_KEY': 'isolated-test-key-not-for-production',
    'DATABASE_URL': 'sqlite:///' + str(TEST_DIR / 'test.db'),
    'AUTO_CREATE_DB_SCHEMA': 'true', 'REDIS_URL': '', 'WORKFLOW_CHECKPOINTER': 'none',
    'LLM_PROVIDER': 'omniroute', 'OMNIROUTE_BASE_URL': 'http://127.0.0.1:9/v1', 'OMNIROUTE_API_KEY': '',
    'ENABLE_LANGFUSE': 'false', 'ENABLE_SEMANTIC_SEARCH': 'false', 'ENABLE_RERANKING': 'false',
    'ALLOW_LIVE_PUBMED_VERIFICATION': 'false', 'ENABLE_AGENT_PLANNING': 'false',
    'PUBMED_CACHE_FILE': str(TEST_DIR / 'pubmed.sqlite3'),
    'ALLOW_LIVE_NASA_FETCH': 'false', 'NASA_CACHE_FILE': str(TEST_DIR / 'nasa_cache.json'), 'QUERY_CACHE_FILE': str(TEST_DIR / 'cache.json'),
})
