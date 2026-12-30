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

# Process-wide circuit breaker: if a model exhausts retries (503/404/timeouts), demote it to the end
# of the chain for the remainder of the process so subsequent calls don't waste minutes re-hitting it.
_DEGRADED_MODELS: set[str] = set()


class GeminiClient:
    """Zero-dependency-bloat REST client for Google AI Studio Gemini free tier."""

    def __init__(
        self,
        api_key: str | None = None,
        primary_model: str | None = None,
        fallback_model: str | None = None,
        max_retries_per_model: int = 3,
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
        healthy: list[str] = []
        degraded: list[str] = []
        for m in chain:
            if m and m not in seen:
                seen.add(m)
                if m in _DEGRADED_MODELS:
                    degraded.append(m)
                else:
                    healthy.append(m)
        return healthy + degraded

    def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.7,
        json_mode: bool = False,
        timeout: int = 50,
        skip_models: set[str] | None = None,
        max_output_tokens: int = 12288,
    ) -> str:
        text, _ = self.generate_text_with_model(
            prompt=prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            json_mode=json_mode,
            timeout=timeout,
            skip_models=skip_models,
            max_output_tokens=max_output_tokens,
        )
        return text

    def generate_text_with_model(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.7,
        json_mode: bool = False,
        timeout: int = 50,
        skip_models: set[str] | None = None,
        max_output_tokens: int = 12288,
    ) -> tuple[str, str]:
        if not self.api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Add your free Google AI Studio key to GitHub Secrets."
            )

        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            },
        }
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"

        last_error: Exception | None = None
        skipped = skip_models or set()

        for model in self._model_chain():
            if model in skipped:
                continue
            url = GEMINI_ENDPOINT.format(model=model)
            timeout_failures = 0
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
                        finish_reason = str(candidates[0].get("finishReason") or "")
                        parts = candidates[0].get("content", {}).get("parts", [])
                        text = "".join(p.get("text", "") for p in parts).strip()
                        if not text:
                            raise RuntimeError(f"Blank Gemini text from {model}")
                        if finish_reason == "MAX_TOKENS" and json_mode:
                            print(
                                f"[gemini] Model '{model}' hit MAX_TOKENS in JSON mode; "
                                f"attempting repair or fallback if truncated."
                            )
                        _DEGRADED_MODELS.discard(model)
                        return text, model

                    # Model unavailable / deprecated -> immediately move to fallback model
                    if resp.status_code in (400, 404):
                        print(
                            f"[gemini] Model '{model}' returned HTTP {resp.status_code}; "
                            f"demoting and falling back to next model."
                        )
                        _DEGRADED_MODELS.add(model)
                        last_error = RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:300]}")
                        break

                    # Free-tier rate limit or transient server overload -> bounded exponential backoff
                    if resp.status_code in (429, 500, 502, 503, 504):
                        retry_after = resp.headers.get("Retry-After")
                        sleep_s = (
                            min(20.0, float(retry_after))
                            if retry_after and retry_after.isdigit()
                            else min(15.0, (2.0 ** attempt) + 1.5)
                        )
                        print(
                            f"[gemini] Model '{model}' HTTP {resp.status_code} "
                            f"(attempt {attempt}/{self.max_retries_per_model}); "
                            f"sleeping {sleep_s:.1f}s..."
                        )
                        last_error = RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:300]}")
                        if attempt < self.max_retries_per_model:
                            time.sleep(sleep_s)
                            continue
                        _DEGRADED_MODELS.add(model)
                        print(f"[gemini] Demoting overloaded model '{model}' for rest of this run.")
                        break

                    raise RuntimeError(f"{model} HTTP {resp.status_code}: {resp.text[:400]}")
                except requests.RequestException as exc:
                    timeout_failures += 1
                    last_error = exc
                    if timeout_failures >= 2:
                        _DEGRADED_MODELS.add(model)
                        print(
                            f"[gemini] Model '{model}' failed {timeout_failures} network/timeout attempts ({exc}); "
                            f"demoting and failing over to next model immediately."
                        )
                        break
                    sleep_s = min(10.0, (2.0 ** attempt) + 1.0)
                    print(
                        f"[gemini] Network error on '{model}' (attempt {attempt}): {exc}; "
                        f"retrying in {sleep_s:.1f}s..."
                    )
                    time.sleep(sleep_s)

        raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")

    def generate_json(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.6,
        max_json_attempts: int = 3,
    ) -> Any:
        last_exc: Exception | None = None
        skipped_models: set[str] = set()
        strict_suffix = (
            "\n\nCRITICAL JSON RULE: Output STRICT RFC-8259 JSON ONLY. "
            "Every key and string MUST use double quotes, escape internal double quotes as \\\", "
            "and include ZERO trailing commas or comments."
        )

        for json_try in range(1, max_json_attempts + 1):
            cur_prompt = prompt if json_try == 1 else (prompt + strict_suffix)
            cur_temp = temperature if json_try == 1 else max(0.25, temperature - 0.18 * (json_try - 1))
            raw, used_model = self.generate_text_with_model(
                prompt=cur_prompt,
                system_instruction=system_instruction,
                temperature=cur_temp,
                json_mode=True,
                skip_models=skipped_models if len(skipped_models) < len(self._model_chain()) else set(),
            )
            try:
                return parse_json_safely(raw)
            except json.JSONDecodeError as exc:
                last_exc = exc
                print(
                    f"[gemini] Malformed JSON from '{used_model}' (attempt {json_try}/{max_json_attempts}): "
                    f"{exc}. Retrying with stricter JSON instructions and fallback model..."
                )
                skipped_models.add(used_model)
                time.sleep(1.5)

        raise RuntimeError(f"Gemini returned invalid JSON after {max_json_attempts} attempts: {last_exc}")


def _repair_common_json_glitches(text: str) -> str:
    """Repair common LLM JSON glitches (trailing commas, smart quotes, JS comments)."""
    s = text.strip()
    # Replace curly quotes that occasionally sneak into keys/delimiters
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    # Remove single-line // comments that are not inside URLs (http:// or https://)
    s = re.sub(r"(?<!:)\/\/[^\n]*", "", s)
    # Remove trailing commas before closing '}' or ']'
    s = re.sub(r",\s*([}\]])", r"\1", s)
    return s


def parse_json_safely(raw: str) -> Any:
    """Strip markdown fences, auto-repair common LLM JSON glitches, and parse JSON reliably."""
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()

    candidates: list[str] = [cleaned]

    start_obj = cleaned.find("{")
    start_arr = cleaned.find("[")
    starts = [i for i in (start_obj, start_arr) if i != -1]
    if starts:
        start = min(starts)
        end = cleaned.rfind("}" if cleaned[start] == "{" else "]")
        if end != -1 and end > start:
            candidates.append(cleaned[start : end + 1])

    last_err: json.JSONDecodeError | None = None
    for cand in candidates:
        for attempt_str in (cand, _repair_common_json_glitches(cand)):
            try:
                return json.loads(attempt_str, strict=False)
            except json.JSONDecodeError as exc:
                last_err = exc

    if last_err is not None:
        raise last_err
    raise json.JSONDecodeError("Unable to parse JSON response", cleaned, 0)

