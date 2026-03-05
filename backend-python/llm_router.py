"""
LLM Router — dispatches an optimize request to the correct provider.

The router is built once at startup in ``main.py`` with a dict of
``{provider_key: LLMProvider}`` instances.  At call time it looks up
the right provider from the registry and delegates to it.
"""

import logging
from typing import Dict

from fastapi import HTTPException

from llm_base import LLMProvider
from llm_registry import get_provider_for_model

logger = logging.getLogger(__name__)


class LLMRouter:
    """
    Routes ``(query, model_id)`` pairs to the correct ``LLMProvider``.

    Parameters
    ----------
    providers : mapping of provider-key → LLMProvider instance,
                e.g. ``{"gemini": GeminiProvider(...), "bedrock": BedrockProvider(...)}``
    """

    def __init__(self, providers: Dict[str, LLMProvider]) -> None:
        self._providers = providers

    async def invoke(
        self,
        query: str,
        model_id: str,
        max_tokens: int,
    ) -> Dict[str, str]:
        """
        Look up the provider for ``model_id`` and call its ``invoke`` method.

        Raises
        ------
        HTTPException(400) if the required provider is not registered.
        """
        provider_key = get_provider_for_model(model_id)
        provider = self._providers.get(provider_key)

        if provider is None:
            available = list(self._providers.keys())
            raise HTTPException(
                status_code=400,
                detail=(
                    f"No provider registered for key '{provider_key}' "
                    f"(model: '{model_id}'). "
                    f"Registered providers: {available}"
                ),
            )

        logger.info(
            "  [Router] model=%s  provider=%s",
            model_id,
            provider_key,
        )
        return await provider.invoke(query, model_id, max_tokens)
