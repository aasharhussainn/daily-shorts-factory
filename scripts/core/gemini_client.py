"""Free Google AI Studio Gemini REST client with automatic fallback and rate-limit backoff."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import requests

from scripts.core.config import env_str

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

DEFAULT_PRIMARY_MODEL = "gemini-3.8-flash"
DEFAULT_FALLBACK_MODEL = "gemini-3.5-flash-lite"
SECONDARY_SAFE_FALLBACKS = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]


class GeminiClient:
    """Zero-dependency-bloat REST client for Google AI Studio Gemini free tier."""

    def __init__(
        self,
        api_key: str | None = None,
        primary_model: str | None = None,
        fallback_model: str | None = None,
        max_retries_per_model: int = 4,
    ) -> None:
        self.api_key = api_key or env_str("GEMINI_API_KEY")
        self.primary_model = primary_model or env_str("GEMINI_MODEL", DEFAULT_PRIMARY_MODEL)
        self.fallback_model = fallback_model or env_str(
            "GEMINI_FALLBACK_MODEL", DEFAULT_FALLBACK_MODEL
        )
        self.max_retries_per_model = max_retries_per_model

    def _model_chain(self) -> list[str]:
        chain = [self.primary_model, self.fallback_model, *SECONDARY_SAFE_FALLBACKS]
        seen: set[str] = set()
        ordered: list[str] = []
        for m in chain:
            if m and m not in seen:
                seen.add(m)
                ordered.append(m)
        return ordered

    def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.7,
        json_mode: bool = False,
        timeout: int = 90,
    ) -> str:
        if not self.api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Add your free Google AI Studio key to GitHub Secrets."
            )

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": 4096,
            },
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"

        last_error: Exception | None = None

        for model in self._model_chain():
            url = GEMINI_ENDPOINT.format(model=model)
            for attempt in range(1, self.max_retries_per_model + 1):
                try:
                    resp = requests.post(
                        url,
                        params={"key": self.api_key},
                        json=payload,
                        timeout=timeout,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        candidates = data.get("candidates") or []
                        if not candidates:
                            raise RuntimeError(f"Empty Gemini candidates from {model}: {data}")
                        parts = candidates[0].get("content", {}).get("parts", [])
                        text = "".join(p.get("text", "") for p in parts).strip()
                        if not text:
                            raise RuntimeError(f"Blank Gemini text from {model}")
                        return text

                    # Model unavailable / deprecated -> immediately move to fallback model
                    if resp.status_code in (400, 404):
                        print(
                            f"[gemini] Model '{model}' returned HTTP {resp.status_code}; "
                            f"falling back to next model."
                        )
                        last_error = RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:300]}")
                        break

                    # Free-tier rate limit or transient server overload -> exponential backoff
                    if resp.status_code in (429, 500, 502, 503, 504):
                        retry_after = resp.headers.get("Retry-After")
                        sleep_s = (
                            float(retry_after)
                            if retry_after and retry_after.isdigit()
                            else min(45.0, (2.2 ** attempt) + 1.5)
                        )
                        print(
                            f"[gemini] Model '{model}' HTTP {resp.status_code} "
                            f"(attempt {attempt}/{self.max_retries_per_model}); "
                            f"sleeping {sleep_s:.1f}s..."
                        )
                        last_error = RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:300]}")
                        time.sleep(sleep_s)
                        continue

                    raise RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:400]}")
                except requests.RequestException as exc:
                    sleep_s = min(30.0, (2.0 ** attempt) + 1.0)
                    print(
                        f"[gemini] Network error on '{model}' (attempt {attempt}): {exc}; "
                        f"retrying in {sleep_s:.1f}s..."
                    )
                    last_error = exc
                    time.sleep(sleep_s)

        raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")

    def generate_json(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.6,
    ) -> Any:
        raw = self.generate_text(
            prompt=prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            json_mode=True,
        )
        return parse_json_safely(raw)


def parse_json_safely(raw: str) -> Any:
    """Strip markdown fences if present and parse JSON reliably."""
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Fallback: locate first '{' or '[' and matching closing bracket
        start_obj = cleaned.find("{")
        start_arr = cleaned.find("[")
        starts = [i for i in (start_obj, start_arr) if i != -1]
        if not starts:
            raise
        start = min(starts)
        end = cleaned.rfind("}" if cleaned[start] == "{" else "]")
        if end == -1:
            raise
        return json.loads(cleaned[start : end + 1])
