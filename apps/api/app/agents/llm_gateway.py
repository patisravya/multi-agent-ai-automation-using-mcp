"""Model Gateway supporting NVIDIA NIM (Nemotron), Google Gemini, and clearly labeled dev mock mode."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings, get_settings


@dataclass
class LLMResponse:
    content: str
    provider: str
    model_name: str
    tokens_used: int
    is_mock: bool
    latency_ms: int


class LLMGateway:
    """Unified async LLM gateway for NVIDIA NIM, Gemini, and deterministic mock fallback."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def generate(
        self,
        *,
        provider: str,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        json_mode: bool = False,
        force_mock: bool = False,
        mock_payload: dict[str, Any] | str | None = None,
    ) -> LLMResponse:
        started = time.perf_counter()

        if not force_mock and provider == "nvidia_nim" and self.settings.NVIDIA_API_KEY:
            return await self._call_nvidia_nim(
                model_name=model_name or self.settings.NVIDIA_DEFAULT_MODEL,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
                json_mode=json_mode,
                started=started,
            )

        if not force_mock and provider == "gemini" and self.settings.GEMINI_API_KEY:
            return await self._call_gemini(
                model_name=model_name or self.settings.GEMINI_DEFAULT_MODEL,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
                json_mode=json_mode,
                started=started,
            )

        # Clearly labeled development mock adapter when API keys are absent
        elapsed = int((time.perf_counter() - started) * 1000)
        if mock_payload is not None:
            content = mock_payload if isinstance(mock_payload, str) else json.dumps(mock_payload)
        else:
            content = json.dumps(
                {
                    "mode": "development_mock",
                    "summary": f"Mocked {provider} response for request.",
                    "notes": "Configure NVIDIA_API_KEY or GEMINI_API_KEY for live inference.",
                }
            )
        approx_tokens = max(24, (len(system_prompt) + len(user_prompt) + len(content)) // 4)
        return LLMResponse(
            content=content,
            provider=f"{provider}:mock",
            model_name=model_name,
            tokens_used=approx_tokens,
            is_mock=True,
            latency_ms=elapsed,
        )

    async def _call_nvidia_nim(
        self,
        *,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        json_mode: bool,
        started: float,
    ) -> LLMResponse:
        url = f"{self.settings.NVIDIA_NIM_BASE_URL.rstrip('/')}/chat/completions"
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": 1024,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.settings.NVIDIA_API_KEY}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        elapsed = int((time.perf_counter() - started) * 1000)
        content = data["choices"][0]["message"]["content"]
        tokens = int(data.get("usage", {}).get("total_tokens", 0))
        return LLMResponse(
            content=content,
            provider="nvidia_nim",
            model_name=model_name,
            tokens_used=tokens,
            is_mock=False,
            latency_ms=elapsed,
        )

    async def _call_gemini(
        self,
        *,
        model_name: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        json_mode: bool,
        started: float,
    ) -> LLMResponse:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        )
        gen_config: dict[str, Any] = {"temperature": temperature, "maxOutputTokens": 1024}
        if json_mode:
            gen_config["responseMimeType"] = "application/json"

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, params={"key": self.settings.GEMINI_API_KEY}, json=payload)
            resp.raise_for_status()
            data = resp.json()

        elapsed = int((time.perf_counter() - started) * 1000)
        candidates = data.get("candidates", [])
        parts = candidates[0]["content"]["parts"] if candidates else []
        content = "".join(p.get("text", "") for p in parts)
        usage = data.get("usageMetadata", {})
        tokens = int(usage.get("totalTokenCount", 0))
        return LLMResponse(
            content=content,
            provider="gemini",
            model_name=model_name,
            tokens_used=tokens,
            is_mock=False,
            latency_ms=elapsed,
        )
