"""
Shared LLM response parsing.

All providers send the same structured prompt that asks for JSON with
`optimized_query` and `reasoning` fields.  This module converts whatever
the model returns (clean JSON, markdown-fenced JSON, or partial text) into
that structured dict so every provider stays DRY.
"""

import json
import logging
import re
from typing import Dict

logger = logging.getLogger(__name__)


def parse_llm_response(raw: str, model_id: str = "") -> Dict[str, str]:
    """
    Parse a raw LLM text into ``{"optimized_query": ..., "reasoning": ...}``.

    Steps
    -----
    1. Strip markdown code fences  (```json … ```)
    2. Isolate the first { … } block when the text has a preamble
    3. json.loads() — happy path
    4. Regex field extraction — fallback for truncated responses
    5. Last-resort error payload so the API never returns an empty body
    """
    tag = f"[{model_id}]" if model_id else "[LLM]"

    # 1. Strip markdown fences
    cleaned = re.sub(r"(?i)```(?:json)?\s*", "", raw)
    cleaned = cleaned.replace("```", "").strip()

    # 2. Isolate first { … } block
    if not cleaned.startswith("{"):
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1].strip()

    # 3. Clean JSON parse
    try:
        node = json.loads(cleaned)
        return {
            "optimized_query": _field_str(node, "optimized_query"),
            "reasoning": _field_str(node, "reasoning"),
        }
    except (json.JSONDecodeError, ValueError):
        pass

    # 4. Regex fallback
    logger.warning(
        "  %s JSON parse failed — attempting regex extraction. Raw snippet: %s",
        tag,
        _truncate(raw, 300),
    )
    optimized_query = _extract_field(raw, "optimized_query")
    reasoning = _extract_field(raw, "reasoning")

    if optimized_query or reasoning:
        return {
            "optimized_query": optimized_query,
            "reasoning": reasoning or "Response was truncated by the model.",
        }

    # 5. Last resort
    return {
        "optimized_query": "(Could not extract query — response may have been cut off)",
        "reasoning": (
            "The model response was malformed or truncated. "
            "Try again or reduce query complexity."
        ),
    }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _extract_field(json_str: str, field_name: str) -> str:
    """Regex extraction for a single JSON string field — handles partial JSON."""
    pattern = re.compile(
        r'"' + re.escape(field_name) + r'"\s*:\s*"((?:[^"\\]|\\.)*)"?',
        re.DOTALL,
    )
    match = pattern.search(json_str)
    if match:
        return (
            match.group(1)
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace('\\"', '"')
            .replace("\\\\", "\\")
        )
    return ""


def _field_str(node: dict, field: str) -> str:
    val = node.get(field)
    return str(val) if val is not None else ""


def _truncate(s: str, max_len: int) -> str:
    if not s:
        return ""
    return s if len(s) <= max_len else s[:max_len] + "…"
