"""Bounded model generation with explicit, credential-isolated provider failover."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Optional

import httpx

from backend.config import get_settings
from backend.telemetry import trace_async_agent


def _clean_json_text(text: str) -> str:
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start >= 0 and end > start else text.strip()


class OSSLLMClient:
    # Shared by analyst, reviewer, auditor and chat; status reflects actual generation.
    _health: dict[str, dict[str, Any]] = {}

    def __init__(self):
        settings = get_settings()
        self.provider = settings.llm_provider.lower()
        self.omniroute_url = settings.omniroute_base_url.rstrip("/")
        self.omniroute_key = settings.omniroute_api_key
        self.omniroute_model = settings.omniroute_model
        self.ollama_url = settings.ollama_base_url.rstrip("/")
        self.ollama_model = settings.ollama_chat_model
        self.timeout = max(1, settings.ollama_timeout_seconds if self.provider == "ollama" else settings.omniroute_timeout_seconds)
        self.num_ctx = settings.ollama_num_ctx
        self.think = settings.ollama_think
        self.max_tokens = settings.llm_max_output_tokens
        self.json_mode = settings.llm_json_mode
        self.enable_fallback = settings.enable_ollama_fallback
        self._active_provider: Optional[str] = None
        self.last_metrics: dict[str, Any] = {}

    def _providers(self) -> list[str]:
        if self.provider == "ollama":
            return ["ollama"]
        return ["omniroute", "ollama"] if self.enable_fallback else ["omniroute"]

    def _key(self, provider: str) -> str:
        return f"{provider}:{self.omniroute_url if provider == 'omniroute' else self.ollama_url}:{self.omniroute_model if provider == 'omniroute' else self.ollama_model}"

    def is_available(self) -> bool:
        """Configuration/circuit check; never make network calls on stats requests."""
        return any(self._health.get(self._key(p), {}).get("retry_after", 0) <= time.time() for p in self._providers())

    def get_status(self) -> dict[str, Any]:
        health = next((self._health[self._key(p)] for p in self._providers()
                       if self._health.get(self._key(p), {}).get("generation_verified")), {})
        provider = health.get("provider", self._active_provider or self._providers()[0])
        return {
            "provider": provider,
            "model": self.omniroute_model if provider == "omniroute" else self.ollama_model,
            "available": bool(health),
            "configured": True,
            "availability_basis": "successful_generation" if health else "not_verified",
            "generation_verified": bool(health),
            "last_generation_at": health.get("last_generation_at"),
            "last_generation_metrics": health.get("metrics", {}),
            "last_generation_error": next((self._health.get(self._key(p), {}).get("last_generation_error") for p in self._providers() if self._health.get(self._key(p), {}).get("last_generation_error")), None),
        }

    async def _request(self, provider: str, prompt: str, system_prompt: Optional[str], temperature: float, expect_json: bool) -> str:
        self.last_metrics = {}
        timeout = httpx.Timeout(self.timeout, connect=min(5, self.timeout))
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            if provider == "omniroute":
                messages = ([{"role": "system", "content": system_prompt}] if system_prompt else [])
                messages.append({"role": "user", "content": prompt})
                payload = {"model": self.omniroute_model, "messages": messages,
                           "temperature": temperature, "stream": False, "max_tokens": self.max_tokens}
                if expect_json and self.json_mode:
                    payload["response_format"] = {"type": "json_object"}
                headers = {"Authorization": f"Bearer {self.omniroute_key}"} if self.omniroute_key else {}
                response = await client.post(f"{self.omniroute_url}/chat/completions", headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                usage = data.get('usage') or {}
                self.last_metrics = {key:usage[name] for key,name in [('input_tokens','prompt_tokens'),('output_tokens','completion_tokens')]
                                     if isinstance(usage.get(name),(int,float)) and usage[name] >= 0}
                if data["choices"][0].get("finish_reason") == "length":
                    raise ValueError("Model output exceeded its token budget")
                text = data["choices"][0]["message"]["content"]
            else:
                payload = {"model": self.ollama_model, "prompt": prompt, "stream": False,
                           "think": self.think, "keep_alive": "10m",
                           "options": {"temperature": temperature, "num_predict": self.max_tokens, "num_ctx": self.num_ctx}}
                if system_prompt:
                    payload["system"] = system_prompt
                if expect_json:
                    payload["format"] = "json"
                response = await client.post(f"{self.ollama_url}/api/generate", json=payload)
                response.raise_for_status()
                data = response.json()
                self.last_metrics = self.ollama_metrics(data)
                if data.get("done_reason") == "length":
                    raise ValueError("Model output exceeded its token budget")
                text = data.get("response", "")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Model returned empty text")
            if expect_json and not isinstance(json.loads(_clean_json_text(text)), dict):
                raise ValueError("Expected a JSON object")
            return text.strip()

    @staticmethod
    def ollama_metrics(data: dict[str, Any]) -> dict[str, Any]:
        """Capture provider-reported timings and counts, never prompt/response text."""
        metrics = {}
        fields = {'input_tokens':'prompt_eval_count','cached_input_tokens':'prompt_eval_cached_count',
                  'output_tokens':'eval_count','model_load_ms':'load_duration',
                  'prompt_eval_ms':'prompt_eval_duration','generation_ms':'eval_duration',
                  'total_ms':'total_duration'}
        for target, source in fields.items():
            value = data.get(source)
            if isinstance(value,(int,float)) and not isinstance(value,bool) and value >= 0:
                metrics[target] = round(value/1_000_000,3) if target.endswith('_ms') else int(value)
        return metrics

    @trace_async_agent("llm_generation", as_type="generation")
    async def agenerate(self, prompt: str, *, system_prompt: Optional[str] = None,
                        temperature: float = 0.1, expect_json: bool = False,
                        max_retries: int = 1) -> str:
        errors = []
        for provider in self._providers():
            key = self._key(provider)
            if self._health.get(key, {}).get("retry_after", 0) > time.time():
                errors.append(f"{provider}: temporarily unavailable")
                continue
            try:
                # A wall-clock deadline also bounds slow/trickling response bodies.
                async def attempt():
                    for retry in range(min(max(max_retries, 0), 2) + 1):
                        try:
                            return await self._request(provider, prompt, system_prompt, temperature, expect_json)
                        except httpx.HTTPStatusError as exc:
                            if exc.response.status_code not in {429, 502, 503, 504} or retry >= min(max(max_retries, 0), 2):
                                raise
                            try:
                                delay = float(exc.response.headers.get("Retry-After", "1"))
                            except ValueError:
                                delay = 1.0
                            await asyncio.sleep(min(max(delay, 0.1), 3.0))
                text = await asyncio.wait_for(attempt(), timeout=self.timeout)
                self._active_provider = provider
                self._health[key] = {"provider": provider, "generation_verified": True,
                                     "last_generation_at": time.time(), "retry_after": 0,
                                     "metrics":dict(self.last_metrics)}
                return text
            except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as exc:
                # Never expose request URLs, tokens or provider response bodies to users.
                reason = "deadline exceeded" if isinstance(exc, TimeoutError) else (f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__)
                self._health[key] = {"provider": provider, "generation_verified": False,
                                     "last_generation_error": reason, "retry_after": time.time() + 15}
                errors.append(f"{provider}: {reason}")
        raise RuntimeError("Generation unavailable (" + "; ".join(errors) + ")")

    async def agenerate_json(self, prompt: str, **kwargs: Any) -> dict[str, Any]:
        return json.loads(_clean_json_text(await self.agenerate(prompt, expect_json=True, **kwargs)))

    def generate(self, prompt: str, **kwargs: Any) -> str:
        # Agent sync methods execute in a worker; async routes use agenerate directly.
        return asyncio.run(self.agenerate(prompt, **kwargs))

    def generate_json(self, prompt: str, **kwargs: Any) -> dict[str, Any]:
        return json.loads(_clean_json_text(self.generate(prompt, expect_json=True, **kwargs)))
