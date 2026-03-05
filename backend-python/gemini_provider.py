"""
Google Gemini LLM provider.

Uses the Gemini REST API directly via httpx (no SDK dependency).
Implements the ``LLMProvider`` contract defined in ``llm_base.py``.
"""

import logging
import re
from typing import Dict

import httpx
from fastapi import HTTPException

from llm_base import LLMProvider
from prompts import build_single_query_prompt
from response_parser import _truncate, parse_llm_response

logger = logging.getLogger(__name__)

_GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent?key={}"
)


class GeminiProvider(LLMProvider):
    """LLM provider backed by the Google Gemini REST API."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key.strip() if api_key else ""

    # ── LLMProvider contract ──────────────────────────────────────────────────

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    async def invoke(self, query: str, model_id: str, max_tokens: int) -> Dict[str, str]:
        if not self.is_configured:
            raise HTTPException(
                status_code=500,
                detail=(
                    "GEMINI_API_KEY is not set.\n"
                    "  • Get a free key at https://aistudio.google.com/app/apikey\n"
                    "  • Add  GEMINI_API_KEY=AIza...  to your .env file"
                ),
            )

        prompt = build_single_query_prompt(query)
        logger.info("  [Gemini] model=%s  prompt=%d chars", model_id, len(prompt))

        raw = await self._call_api(model_id, prompt, max_tokens)
        logger.info("  [Gemini] OK — %d chars received", len(raw))

        result = parse_llm_response(raw, model_id)
        return {**result, "model_used": model_id}

    # ── Private helpers ───────────────────────────────────────────────────────

    async def _call_api(self, model_id: str, prompt: str, max_tokens: int) -> str:
        url = _GEMINI_URL.format(model_id, self._api_key)
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": max_tokens},
        }

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(url, json=payload)

            if response.status_code != 200:
                raise _classify_http_error(response.status_code, response.text, model_id)

            data = response.json()
            candidates = data.get("candidates", [])
            if not candidates:
                raise HTTPException(
                    status_code=500,
                    detail=f"Gemini returned no candidates for model: {model_id}",
                )
            parts = candidates[0].get("content", {}).get("parts", [])
            if not parts:
                raise HTTPException(
                    status_code=500,
                    detail=f"Gemini returned empty parts for model: {model_id}",
                )
            text = parts[0].get("text", "")
            return text.strip() if text else ""

        except HTTPException:
            raise
        except httpx.NetworkError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Network error reaching Gemini API: {exc}",
            )
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Gemini error ({model_id}): {_truncate(str(exc), 300)}",
            )


# ── Module-level helpers (not bound to a provider instance) ──────────────────

def _classify_http_error(status: int, body: str, model_id: str) -> HTTPException:
    upper = (body or "").upper()

    if status == 429 or "RESOURCE_EXHAUSTED" in upper:
        hint = _extract_retry_hint(body)
        return HTTPException(
            status_code=500,
            detail=(
                f"Rate limit exceeded on {model_id}.{hint}\n"
                "Wait a minute and try again. (Free tier has per-minute / per-day limits.)"
            ),
        )
    if status == 404 or "NOT_FOUND" in upper:
        return HTTPException(
            status_code=500,
            detail=(
                f"Model '{model_id}' not found (404).\n"
                "It may be deprecated or unavailable in your region / API-key tier.\n"
                "Try 'gemini-1.5-flash' instead."
            ),
        )
    if status == 403 or "PERMISSION_DENIED" in upper or "API_KEY" in upper:
        return HTTPException(
            status_code=500,
            detail=(
                "Gemini API key is invalid or lacks permission.\n"
                "Check GEMINI_API_KEY in your .env file."
            ),
        )
    return HTTPException(
        status_code=500,
        detail=f"Gemini API error ({model_id}, HTTP {status}): {_truncate(body, 300)}",
    )


def _extract_retry_hint(body: str) -> str:
    if not body:
        return ""
    match = re.search(r"retry[^0-9]*(\d+)", body, re.IGNORECASE)
    return f" Retry after ~{match.group(1)} seconds." if match else ""
