"""
Telemetry, Distributed Tracing & Observability Service for Project Chimera.
Powered by Langfuse v4 (OpenTelemetry Native).
"""
from __future__ import annotations

import contextvars
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional
from functools import wraps

from dotenv import load_dotenv

load_dotenv()

from backend.config import get_settings

logger = logging.getLogger("chimera.telemetry")

# ContextVar for request-scoped trace isolation
_current_trace_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("current_trace_id", default=None)
_current_session_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("current_session_id", default=None)

class TelemetryManager:
    """Manages Langfuse tracing, span generation, and quality metric scoring."""

    _instance: Optional[TelemetryManager] = None

    def __new__(cls) -> TelemetryManager:
        if cls._instance is None:
            cls._instance = super(TelemetryManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if getattr(self, "_initialized", False):
            return

        settings = get_settings()
        self.enabled = getattr(settings, "enable_langfuse", True) and os.getenv("ENABLE_LANGFUSE", "true").lower() in ("true", "1")
        self.public_key = os.getenv("LANGFUSE_PUBLIC_KEY") or getattr(settings, "langfuse_public_key", "")
        self.secret_key = os.getenv("LANGFUSE_SECRET_KEY") or getattr(settings, "langfuse_secret_key", "")
        self.host = os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST") or getattr(settings, "langfuse_host", "https://cloud.langfuse.com")
        
        self.client = None
        self._langchain_handler_cls = None
        self._flush_lock = threading.Lock()
        self._flush_in_flight = False
        self._flush_thread: Optional[threading.Thread] = None

        if self.enabled and self.public_key and self.secret_key:
            try:
                from langfuse import Langfuse
                self.client = Langfuse(
                    public_key=self.public_key,
                    secret_key=self.secret_key,
                    host=self.host,
                )
                if self.client.auth_check():
                    logger.info("Langfuse Observability initialized and authenticated successfully.")
                else:
                    logger.warning("Langfuse auth check returned False. Telemetry will run in degraded mode.")
                
                try:
                    from langfuse.langchain import CallbackHandler
                    self._langchain_handler_cls = CallbackHandler
                except Exception as cb_err:
                    logger.warning("Langfuse CallbackHandler not available: %s", cb_err)
            except Exception as exc:
                logger.error("Failed to initialize Langfuse client: %s", exc)
                self.client = None
        else:
            logger.info("Langfuse Observability is disabled or credentials missing.")

        self._initialized = True

    def get_trace_id(self) -> Optional[str]:
        """Get the current request-scoped trace ID."""
        return _current_trace_id.get()

    def set_trace_id(self, trace_id: str) -> None:
        """Set the current request-scoped trace ID."""
        _current_trace_id.set(trace_id)

    def set_session_id(self, session_id: str) -> None:
        """Set the current session ID."""
        _current_session_id.set(session_id)

    def get_session_id(self) -> Optional[str]:
        """Get current session ID."""
        return _current_session_id.get()

    def create_langchain_callback(self, trace_context: Optional[Any] = None) -> Optional[Any]:
        """Return a Langfuse CallbackHandler for LangChain / LangGraph execution."""
        if not self.client or not self._langchain_handler_cls:
            return None
        try:
            return self._langchain_handler_cls(trace_context=trace_context)
        except Exception as err:
            logger.warning("Could not instantiate Langfuse CallbackHandler: %s", err)
            return None

    def record_score(
        self,
        name: str,
        value: float | str,
        trace_id: Optional[str] = None,
        comment: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        data_type: Optional[str] = None,
    ) -> None:
        """Log an evaluation or feedback score to Langfuse."""
        if not self.client:
            return
        tid = trace_id or self.get_trace_id()
        if not tid:
            return
        try:
            self.client.create_score(
                name=name,
                value=float(value) if isinstance(value, (int, float)) else str(value),
                trace_id=tid,
                session_id=self.get_session_id(),
                comment=comment,
                metadata=metadata,
            )
        except Exception as exc:
            logger.warning("Failed to record score '%s' in Langfuse: %s", name, exc)

    def flush(self, wait: bool = False) -> None:
        """Flush pending spans without blocking normal application work.

        Langfuse is optional observability. A slow or unavailable telemetry
        endpoint must not delay a user query, so request-path flushes run in a
        single daemon thread. Shutdown may request a short bounded wait.
        """
        if not self.client:
            return

        with self._flush_lock:
            if self._flush_in_flight:
                flush_thread = self._flush_thread
            else:
                self._flush_in_flight = True

                def _flush_worker() -> None:
                    try:
                        self.client.flush()
                    except Exception as err:
                        logger.warning("Langfuse flush error: %s", err)
                    finally:
                        with self._flush_lock:
                            self._flush_in_flight = False
                            self._flush_thread = None

                flush_thread = threading.Thread(
                    target=_flush_worker,
                    name="chimera-telemetry-flush",
                    daemon=True,
                )
                self._flush_thread = flush_thread
                flush_thread.start()

        if wait and flush_thread is not None:
            try:
                timeout = min(
                    max(float(os.getenv("LANGFUSE_FLUSH_TIMEOUT_SECONDS", "2")), 0.1),
                    10.0,
                )
            except ValueError:
                timeout = 2.0
            flush_thread.join(timeout=timeout)


# Global singleton instance
telemetry = TelemetryManager()


def trace_agent(agent_name: str, as_type: str = "agent"):
    """
    Decorator to wrap agent executions in a Langfuse observation span.
    Safe: falls back to normal execution if Langfuse is unavailable.
    """
    def decorator(func: Callable):
        if not telemetry.client:
            return func
        try:
            from langfuse import observe
            @observe(name=agent_name, as_type=as_type)
            @wraps(func)
            def wrapper(*args, **kwargs):
                return func(*args, **kwargs)
            return wrapper
        except Exception:
            @wraps(func)
            def fallback_wrapper(*args, **kwargs):
                return func(*args, **kwargs)
            return fallback_wrapper
    return decorator


def trace_async_agent(agent_name: str, as_type: str = "agent"):
    """
    Decorator to wrap async agent executions in a Langfuse observation span.
    """
    def decorator(func: Callable):
        if not telemetry.client:
            return func
        try:
            from langfuse import observe
            @observe(name=agent_name, as_type=as_type)
            @wraps(func)
            async def wrapper(*args, **kwargs):
                return await func(*args, **kwargs)
            return wrapper
        except Exception:
            @wraps(func)
            async def fallback_wrapper(*args, **kwargs):
                return await func(*args, **kwargs)
            return fallback_wrapper
    return decorator
