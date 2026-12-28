"""Process-safe request limiting with an optional Redis backend."""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from typing import DefaultDict, List

from fastapi import HTTPException, Request

logger = logging.getLogger("chimera.rate_limit")


class RateLimiter:
    """Use Redis when configured; keep a bounded local fallback for development."""

    def __init__(self, redis_url: str = "", production: bool = False):
        self.redis_url = redis_url.strip()
        self.production = production
        self._redis = None
        self._redis_error: Exception | None = None
        self._lock = threading.Lock()
        self._local: DefaultDict[str, List[float]] = defaultdict(list)

        if self.redis_url:
            try:
                import redis

                self._redis = redis.Redis.from_url(self.redis_url, decode_responses=True, socket_connect_timeout=3, socket_timeout=3)
            except Exception as exc:
                self._redis_error = exc
                logger.error("Redis rate limiting could not be initialized: %s", exc)

    @property
    def backend(self) -> str:
        if self._redis is not None:
            return "redis"
        if self.redis_url and self._redis_error:
            return "unavailable"
        return "process-local"

    def enforce(self, scope: str, request: Request, limit: int, window_seconds: int = 60) -> None:
        client_host = request.client.host if request.client else "unknown"
        key = f"{scope}:{client_host}"

        if self._redis is not None:
            try:
                redis_key = f"chimera:rate:{key}"
                count = self._redis.eval(
                    "local n = redis.call('INCR', KEYS[1]); "
                    "if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]); end; return n",
                    1, redis_key, window_seconds,
                )
                if int(count) > limit:
                    raise HTTPException(status_code=429, detail="Too many requests; retry later")
                return
            except HTTPException:
                raise
            except Exception as exc:
                logger.error("Redis rate limiting failed: %s", exc)
                if self.production:
                    raise HTTPException(status_code=503, detail="Rate limiting service unavailable") from exc

        if self.production and self.redis_url and self._redis is None:
            raise HTTPException(status_code=503, detail="Rate limiting service unavailable")

        now = time.monotonic()
        with self._lock:
            recent = [stamp for stamp in self._local[key] if now - stamp < window_seconds]
            if len(recent) >= limit:
                raise HTTPException(status_code=429, detail="Too many requests; retry later")
            recent.append(now)
            self._local[key] = recent

            # Prevent the fallback dictionary from growing forever in a long-lived dev process.
            if len(self._local) > 1000:
                self._local = defaultdict(
                    list,
                    {name: stamps for name, stamps in self._local.items() if stamps and now - stamps[-1] < window_seconds},
                )
