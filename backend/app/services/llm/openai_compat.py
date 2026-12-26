"""OpenAI-compatible chat completions client (OpenAI, Groq, OpenRouter, vLLM...)."""
from __future__ import annotations

import httpx

from app.core.http import get_http_client
from app.services.llm.base import LLMError, LLMProvider


class OpenAICompatibleLLM(LLMProvider):
    name = "openai_compatible"

    def __init__(self, api_key: str, base_url: str, model: str, temperature: float = 0.2) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature

    def complete(
        self,
        *,
        system: str,
        user: str,
        json_mode: bool = False,
        max_tokens: int = 1500,
    ) -> str:
        payload: dict[str, object] = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = get_http_client().post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=180,
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc
        if response.status_code >= 300:
            raise LLMError(f"LLM error {response.status_code}: {response.text[:300]}")
        try:
            data = response.json()
            choice = data["choices"][0]
            if choice.get("finish_reason") in {"length", "content_filter"}:
                raise LLMError("The provider returned an incomplete response.")
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise LLMError("The provider returned no text.")
            return content
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMError("The LLM response has an unexpected format.") from exc
