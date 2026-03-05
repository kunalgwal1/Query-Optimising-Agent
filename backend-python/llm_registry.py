"""
Central model registry — THE single place to add, remove, or re-order models.

How to add a new model
----------------------
1. Append a ``ModelEntry`` to ``REGISTRY`` below.
2. Set ``provider`` to the provider key you registered in ``main.py``
   (e.g. ``"gemini"``, ``"bedrock"``).
3. Restart the backend — the model will appear in the frontend dropdown
   automatically.  No other file needs to change.

Provider keys currently in use
-------------------------------
  "gemini"  — Google Gemini REST API (requires GEMINI_API_KEY in .env)
  "bedrock" — AWS Bedrock Converse API (requires AWS credentials in .env)
"""


# How to add any future model (30 seconds)
# Open backend-python/llm_registry.py and append one line to REGISTRY:
# ModelEntry(    id="mistral.mistral-large-2402-v1:0",    display_name="Mistral Large (Bedrock)",    provider="bedrock",),
# Restart → model appears in the dropdown automatically. No other file changes needed.
# > To add a completely new provider (e.g. OpenAI): subclass LLMProvider in a new file, instantiate it in main.py, pass it to LLMRouter, and tag registry entries with provider="openai". That's the full contract.

from dataclasses import dataclass
from typing import List, Optional


@dataclass(frozen=True)
class ModelEntry:
    id: str           # exact model ID sent to the provider API
    display_name: str # human-readable label shown in the UI dropdown
    provider: str     # must match a key in LLMRouter._providers
    is_default: bool = False  # mark exactly one entry True


# ─────────────────────────────────────────────────────────────────────────────
#  REGISTRY  ← add / remove / reorder models here
# ─────────────────────────────────────────────────────────────────────────────

REGISTRY: List[ModelEntry] = [

    # ── Google Gemini ─────────────────────────────────────────────────────────
    ModelEntry(
        id="gemini-2.0-flash",
        display_name="Gemini 2.0 Flash",
        provider="gemini",
        is_default=True,          # ← change to switch the backend default
    ),
    ModelEntry(
        id="gemini-flash-latest",
        display_name="Gemini Flash (latest)",
        provider="gemini",
    ),
    ModelEntry(
        id="gemini-2.0-flash-lite",
        display_name="Gemini 2.0 Flash Lite",
        provider="gemini",
    ),
    ModelEntry(
        id="gemini-2.5-flash",
        display_name="Gemini 2.5 Flash",
        provider="gemini",
    ),
    ModelEntry(
        id="google.gemma-3-12b-it",
        display_name="Google Gemma 3 12B (Bedrock)",
        provider="bedrock",
    ),

    # ── AWS Bedrock — Anthropic Claude ────────────────────────────────────────
    ModelEntry(
        id="anthropic.claude-sonnet-4-6",
        display_name="Claude Sonnet 4.6 (Bedrock)",
        provider="bedrock",
    ),
    ModelEntry(
        id="anthropic.claude-3-5-haiku-20241022-v1:0",
        display_name="Claude 3.5 Haiku (Bedrock)",
        provider="bedrock",
    ),
    ModelEntry(
        id="anthropic.claude-3-haiku-20240307-v1:0",
        display_name="Claude 3 Haiku (Bedrock)",
        provider="bedrock",
    ),
    

    # ── AWS Bedrock — Meta Llama ───────────────────────────────────────────────
    ModelEntry(
        id="meta.llama3-70b-instruct-v1:0",
        display_name="Llama 3 70B Instruct (Bedrock)",
        provider="bedrock",
    ),

    # ── AWS Bedrock — Amazon Nova ─────────────────────────────────────────────
    ModelEntry(
        id="amazon.nova-pro-v1:0",
        display_name="Amazon Nova Pro (Bedrock)",
        provider="bedrock",
    ),
    ModelEntry(
        id="amazon.nova-lite-v1:0",
        display_name="Amazon Nova Lite (Bedrock)",
        provider="bedrock",
    ),

    # ── Add more models here ───────────────────────────────────────────────────
    # ModelEntry(
    #     id="mistral.mistral-large-2402-v1:0",
    #     display_name="Mistral Large (Bedrock)",
    #     provider="bedrock",
    # ),
]

# ─────────────────────────────────────────────────────────────────────────────
#  Registry API — used by main.py and llm_router.py; do not modify
# ─────────────────────────────────────────────────────────────────────────────

def get_all_models() -> List[ModelEntry]:
    """Return all registered models in declaration order."""
    return list(REGISTRY)


def get_default_model_id() -> str:
    """Return the ID of the model marked ``is_default=True``, or the first."""
    for m in REGISTRY:
        if m.is_default:
            return m.id
    return REGISTRY[0].id if REGISTRY else ""


def get_model_entry(model_id: str) -> Optional[ModelEntry]:
    """Look up a ModelEntry by its exact ID.  Returns ``None`` if not found."""
    return next((m for m in REGISTRY if m.id == model_id), None)


def get_provider_for_model(model_id: str) -> str:
    """
    Return the provider key for ``model_id``.

    Falls back to ``"gemini"`` for any unrecognised ID so legacy
    model_override values keep working during a migration.
    """
    entry = get_model_entry(model_id)
    return entry.provider if entry else "gemini"
