"""
Central application configuration.
"""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Project Chimera"
    app_env: str = "development"
    debug: bool = False

    # Never ship a reusable signing key. Development gets a process-local key;
    # production must provide SECRET_KEY explicitly.
    secret_key: str = ""
    access_token_expire_minutes: int = 60

    database_url: str = "sqlite:///./backend/project_chimera.db"
    auto_create_db_schema: bool = True
    redis_url: str = ""
    workflow_checkpointer: str = "none"

    llm_provider: str = "omniroute"
    omniroute_base_url: str = "http://localhost:20128/v1"
    omniroute_api_key: str = ""
    omniroute_model: str = "auto/best-chat"
    omniroute_timeout_seconds: int = 30
    llm_max_output_tokens: int = 1800
    llm_json_mode: bool = False
    query_timeout_seconds: int = 600
    enable_ollama_fallback: bool = True
    max_concurrent_queries: int = 1

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "qwen3:4b-instruct"
    ollama_timeout_seconds: int = 150
    ollama_num_ctx: int = 8192
    ollama_think: bool = False
    evidence_source_limit: int = 6
    evidence_excerpt_chars: int = 1800
    torch_num_threads: int = 2

    embedding_device: str = "cpu"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    enable_semantic_search: bool = True
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    enable_reranking: bool = True
    reranker_candidate_limit: int = 20
    reranker_max_length: int = 256
    reranker_score_cache_size: int = 2048
    # Calibrated for the bundled MS MARCO reranker; custom models need recalibration.
    reranker_min_score: float | None = -5.0
    retrieval_cache_size: int = 128
    graph_max_expansions: int = 32
    enable_agent_planning: bool = True
    pubmed_cache_file: str = "data/pubmed_records.sqlite3"
    allow_live_pubmed_verification: bool = True
    pubmed_verification_max_age_days: int = 30
    pubmed_timeout_seconds: int = 12

    # Knowledge graph and sparse retrieval backends
    knowledge_graph_backend: str = "networkx"
    neo4j_sync_on_build: bool = False
    neo4j_database: str = ""

    query_cache_file: str = "data/query_cache.json"
    nasa_cache_file: str = "data/nasa_cache.json"
    faiss_index_dir: str = "data/faiss_index_broad"
    publication_csv_file: str = "data/SB_publication_expanded.csv"
    evidence_db_file: str = "data/evidence.sqlite3"
    full_text_cache_file: str = "data/pmc_full_text_cache.json"
    dataset_json_file: str = "data/osdr_datasets.json"

    allow_live_nasa_fetch: bool = False
    nasa_fetch_timeout_seconds: int = 10
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    max_query_length: int = 2000
    max_chat_message_length: int = 4000

    # Langfuse Observability Settings
    enable_langfuse: bool = True
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_base_url: str = "https://cloud.langfuse.com"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def query_cache_path(self) -> Path:
        return Path(self.query_cache_file)

    @property
    def nasa_cache_path(self) -> Path:
        return Path(self.nasa_cache_file)

    @property
    def faiss_index_path(self) -> Path:
        return Path(self.faiss_index_dir)

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    if settings.database_url.startswith("postgres://"):
        settings.database_url = settings.database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif settings.database_url.startswith("postgresql://"):
        settings.database_url = settings.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    if not settings.secret_key:
        if settings.is_production:
            raise RuntimeError("SECRET_KEY must be set in production")
        settings.secret_key = secrets.token_urlsafe(48)
    if settings.cors_origins.strip() == "*" and settings.is_production:
        raise RuntimeError("CORS_ORIGINS must be an explicit allowlist in production")
    if settings.is_production and settings.auto_create_db_schema:
        raise RuntimeError("AUTO_CREATE_DB_SCHEMA must be false in production; run database migrations explicitly")
    if settings.is_production and not settings.redis_url.strip():
        raise RuntimeError("REDIS_URL must be set in production for shared rate limiting and query caching")
    if settings.is_production and settings.workflow_checkpointer.lower() != "postgres":
        raise RuntimeError("WORKFLOW_CHECKPOINTER must be postgres in production for durable workflow state")
    return settings
