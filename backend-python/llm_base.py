"""
Abstract base class that every LLM provider must implement.

Adding a new provider
---------------------
1. Create a new file, e.g. ``openai_provider.py``.
2. Subclass ``LLMProvider`` and implement ``invoke`` and ``is_configured``.
3. Register the provider in ``llm_registry.py`` (set ``provider="openai"`` on
   the relevant ModelEntry rows).
4. Instantiate it in ``main.py`` and pass it to ``LLMRouter``.
"""

from abc import ABC, abstractmethod
from typing import Dict


class LLMProvider(ABC):
    """
    Contract that all LLM provider implementations must satisfy.

    ``invoke`` is the single entry-point: it receives the raw SQL query,
    the exact model ID to call, and the token budget, and returns a
    standardised result dict.
    """

    @abstractmethod
    async def invoke(
        self,
        query: str,
        model_id: str,
        max_tokens: int,
    ) -> Dict[str, str]:
        """
        Optimise ``query`` using the specified model.

        Returns
        -------
        dict with keys:
            ``optimized_query`` – rewritten SQL string
            ``reasoning``       – bullet-point explanation of changes
            ``model_used``      – the exact model ID that answered
        """

    @property
    @abstractmethod
    def is_configured(self) -> bool:
        """
        ``True`` when the provider has the credentials / API keys it needs
        to make a successful API call.  Used by the ``/health`` endpoint.
        """
