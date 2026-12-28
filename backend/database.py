"""
Database setup for user authentication and memory storage.
Modern SQLAlchemy 2.0 type-annotated models.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import create_engine, Float, Integer, String, DateTime, Text, JSON, ForeignKey, Index, inspect
from sqlalchemy.orm import declarative_base, sessionmaker, Mapped, mapped_column

from backend.config import get_settings

settings = get_settings()
SQLALCHEMY_DATABASE_URL = settings.database_url

if settings.is_sqlite:
    db_path = SQLALCHEMY_DATABASE_URL.replace("sqlite:///", "", 1)
    if db_path:
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False} if settings.is_sqlite else {},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


class User(Base):
    """User model for authentication"""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    # Auto-learned preferences
    preferred_persona: Mapped[Optional[str]] = mapped_column(String, default="Research Scientist")
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    persona_usage: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)
    favorite_topics: Mapped[Any] = mapped_column(JSON, default=dict)
    last_active: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class ChatSession(Base):
    """Store chat sessions with LangChain memory"""
    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # LangChain memory storage
    conversation_history: Mapped[List[Any]] = mapped_column(JSON, default=list)
    context: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict)


class UserPreference(Base):
    """Track user queries and interactions for auto-learning"""
    __tablename__ = "user_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    persona_used: Mapped[str] = mapped_column(String, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    topics_mentioned: Mapped[Any] = mapped_column(JSON, default=list)


class ResearchFeedback(Base):
    """One reader rating per research run"""
    __tablename__ = "research_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    query: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    persona: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


# Create all tables
def init_db():
    if settings.is_production and settings.is_sqlite:
        raise RuntimeError("SQLite is not supported in production; configure DATABASE_URL for PostgreSQL")
    if settings.is_production or not settings.auto_create_db_schema:
        required_tables = set(Base.metadata.tables)
        existing_tables = set(inspect(engine).get_table_names())
        missing_tables = sorted(required_tables - existing_tables)
        if missing_tables:
            raise RuntimeError(
                "Database schema is incomplete. Run `alembic upgrade head` before starting the application. "
                f"Missing tables: {', '.join(missing_tables)}"
            )
        return
    Base.metadata.create_all(bind=engine)


def get_db():
    """Dependency for database sessions"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
