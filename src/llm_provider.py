"""Provider-agnostic LLM client supporting local Ollama and optional free cloud APIs, with streaming."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import json
from typing import Protocol
import requests


class LLMProviderError(RuntimeError):
    """Raised when an LLM backend cannot be reached or returns an error."""


class LLMClient(Protocol):
    """Minimal interface shared by all LLM providers."""

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> str:
        """Send chat messages and return assistant reply text."""
        ...

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
        """Stream assistant reply chunks in real time."""
        ...


@dataclass
class OllamaProvider:
    """Local Ollama REST client (default, 100% free & offline)."""

    model: str = "qwen2.5:3b"
    base_url: str = "http://localhost:11434"
    timeout_seconds: int = 120

    def _clean_url(self) -> str:
        return self.base_url.rstrip("/")

    @staticmethod
    def check_status(base_url: str = "http://localhost:11434") -> tuple[bool, list[str], str]:
        """Check whether Ollama is reachable and list locally installed model names."""
        url = f"{base_url.rstrip('/')}/api/tags"
        try:
            resp = requests.get(url, timeout=3)
            resp.raise_for_status()
            data = resp.json()
            models = [m["name"] for m in data.get("models", []) if "name" in m]
            return True, models, "Ollama is running locally."
        except requests.RequestException as exc:
            return False, [], f"Ollama not reachable at {base_url} ({exc.__class__.__name__})."

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> str:
        chunks = list(self.stream_chat(messages, temperature=temperature))
        content = "".join(chunks).strip()
        if not content:
            raise LLMProviderError("Ollama returned an empty response.")
        return content

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
        url = f"{self._clean_url()}/api/chat"
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature},
        }
        try:
            with requests.post(url, json=payload, stream=True, timeout=self.timeout_seconds) as resp:
                if resp.status_code == 404:
                    raise LLMProviderError(
                        f"Ollama model '{self.model}' was not found locally. Run: ollama pull {self.model}"
                    )
                resp.raise_for_status()
                emitted = False
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if not raw_line:
                        continue
                    data = json.loads(raw_line)
                    token = data.get("message", {}).get("content", "")
                    if token:
                        emitted = True
                        yield token
                    if data.get("done"):
                        break
                if not emitted:
                    raise LLMProviderError("Ollama returned an empty response.")
        except requests.ConnectionError as exc:
            raise LLMProviderError(
                f"Could not connect to Ollama at {self.base_url}. Make sure Ollama is installed and running."
            ) from exc
        except requests.RequestException as exc:
            raise LLMProviderError(f"Ollama request failed: {exc}") from exc


@dataclass
class GeminiProvider:
    """Google Gemini REST client (free tier via Google AI Studio API key)."""

    api_key: str
    model: str = "gemini-2.5-flash"
    timeout_seconds: int = 90

    def _build_payload(self, messages: list[dict[str, str]], temperature: float) -> dict[str, object]:
        system_parts: list[str] = []
        contents: list[dict[str, object]] = []
        for msg in messages:
            role = msg["role"]
            text = msg["content"]
            if role == "system":
                system_parts.append(text)
            else:
                gemini_role = "model" if role == "assistant" else "user"
                contents.append({"role": gemini_role, "parts": [{"text": text}]})

        payload: dict[str, object] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        return payload

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> str:
        content = "".join(self.stream_chat(messages, temperature=temperature)).strip()
        if not content:
            raise LLMProviderError("Gemini returned an empty response.")
        return content

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
        if not self.api_key:
            raise LLMProviderError("GEMINI_API_KEY is missing.")

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:streamGenerateContent"
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = self._build_payload(messages, temperature)
        try:
            with requests.post(
                url,
                headers=headers,
                params={"alt": "sse"},
                json=payload,
                stream=True,
                timeout=self.timeout_seconds,
            ) as resp:
                resp.raise_for_status()
                emitted = False
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if not raw_line or not raw_line.startswith("data:"):
                        continue
                    data_str = raw_line[len("data:"):].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    data = json.loads(data_str)
                    candidates = data.get("candidates", [])
                    if not candidates:
                        continue
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text = "".join(p.get("text", "") for p in parts)
                    if text:
                        emitted = True
                        yield text
                if not emitted:
                    raise LLMProviderError("Gemini returned an empty response.")
        except requests.RequestException as exc:
            raise LLMProviderError(f"Gemini request failed: {exc}") from exc


@dataclass
class GroqProvider:
    """Groq OpenAI-compatible REST client (free tier)."""

    api_key: str
    model: str = "llama-3.3-70b-versatile"
    timeout_seconds: int = 90

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> str:
        content = "".join(self.stream_chat(messages, temperature=temperature)).strip()
        if not content:
            raise LLMProviderError("Groq returned an empty response.")
        return content

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[str]:
        if not self.api_key:
            raise LLMProviderError("GROQ_API_KEY is missing.")

        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        try:
            with requests.post(url, headers=headers, json=payload, stream=True, timeout=self.timeout_seconds) as resp:
                resp.raise_for_status()
                emitted = False
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if not raw_line or not raw_line.startswith("data:"):
                        continue
                    data_str = raw_line[len("data:"):].strip()
                    if data_str == "[DONE]":
                        break
                    data = json.loads(data_str)
                    choices = data.get("choices", [])
                    if not choices:
                        continue
                    token = choices[0].get("delta", {}).get("content", "")
                    if token:
                        emitted = True
                        yield token
                if not emitted:
                    raise LLMProviderError("Groq returned an empty response.")
        except requests.RequestException as exc:
            raise LLMProviderError(f"Groq request failed: {exc}") from exc


def create_llm_client(
    provider: str,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str = "http://localhost:11434",
) -> LLMClient | None:
    """Create an LLM client for the selected provider, or None for 'offline' mode."""
    normalized = (provider or "offline").strip().lower()
    if normalized == "offline":
        return None
    if normalized == "ollama":
        return OllamaProvider(model=model or "qwen2.5:3b", base_url=base_url)
    if normalized == "gemini":
        return GeminiProvider(api_key=api_key or "", model=model or "gemini-2.5-flash")
    if normalized == "groq":
        return GroqProvider(api_key=api_key or "", model=model or "llama-3.3-70b-versatile")
    raise ValueError(f"Unsupported provider: {provider}")
