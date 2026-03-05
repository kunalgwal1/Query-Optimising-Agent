"""
AWS Bedrock LLM provider.

Uses the Bedrock **Converse API** — a single, unified API that works across
all foundation models (Claude, Llama, Mistral, Amazon Nova, Cohere, …).
Because boto3 is synchronous, API calls are dispatched via
``asyncio.to_thread`` so the FastAPI event loop is never blocked.

Credentials resolution order (standard AWS chain):
  1. Explicit keys in .env  → AWS_ACCESS_KEY_ID + AWS_SECRET_ACCESS_KEY
  2. Named profile           → AWS_PROFILE
  3. Environment variables   → picked up automatically by boto3
  4. ~/.aws/credentials file → picked up automatically by boto3
  5. EC2/ECS/Lambda IAM role → picked up automatically by boto3
"""

import asyncio
import logging
from typing import Any, Dict, Optional

from fastapi import HTTPException

from llm_base import LLMProvider
from prompts import build_single_query_prompt
from response_parser import _truncate, parse_llm_response

logger = logging.getLogger(__name__)

# Models with a lower max output token limit than the app default (e.g. 8192).
# Requested max_tokens is clamped to this value so Bedrock does not return ValidationException.
BEDROCK_MODEL_MAX_TOKENS: Dict[str, int] = {
    "anthropic.claude-3-haiku-20240307-v1:0": 4096,
}


def _effective_max_tokens(model_id: str, max_tokens: int) -> int:
    """Return min(max_tokens, model_limit) when model has a known cap, else max_tokens."""
    cap = BEDROCK_MODEL_MAX_TOKENS.get(model_id)
    if cap is not None:
        return min(max_tokens, cap)
    return max_tokens


class BedrockProvider(LLMProvider):
    """
    LLM provider backed by the AWS Bedrock Converse API.

    Parameters
    ----------
    region                    : AWS region, e.g. ``"us-east-1"``
    access_key_id             : explicit AWS access key (optional — see credentials chain above)
    secret_access_key        : explicit AWS secret key (optional)
    session_token            : temporary session token for STS / assumed-role credentials
    profile_name             : named AWS profile from ~/.aws/credentials (optional)
    inference_profile_overrides : optional map of registry model_id → inference profile ID or ARN.
                                 Use when a model requires an inference profile (e.g. Sonnet/Opus
                                 on-demand). Key = model ID from registry, value = your profile ID/ARN.
    """

    def __init__(
        self,
        region: str,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        session_token: Optional[str] = None,
        profile_name: Optional[str] = None,
        inference_profile_overrides: Optional[Dict[str, str]] = None,
    ) -> None:
        self._region = region or "us-east-1"
        self._access_key_id = access_key_id or None
        self._secret_access_key = secret_access_key or None
        self._session_token = session_token or None
        self._profile_name = profile_name or None
        self._inference_profile_overrides = inference_profile_overrides or {}
        self._client: Optional[Any] = None  # lazy-init boto3 client

    # ── LLMProvider contract ──────────────────────────────────────────────────

    @property
    def is_configured(self) -> bool:
        """
        ``True`` when we have explicit keys, a named profile, or boto3 can
        resolve credentials on its own (env vars / IAM role / ~/.aws).
        We can't know for sure without making a real call, so we consider it
        configured when *any* credential hint is present.
        """
        return bool(
            (self._access_key_id and self._secret_access_key)
            or self._profile_name
        )

    async def invoke(self, query: str, model_id: str, max_tokens: int) -> Dict[str, str]:
        prompt = build_single_query_prompt(query)
        logger.info("  [Bedrock] model=%s  prompt=%d chars", model_id, len(prompt))

        raw = await asyncio.to_thread(self._call_api_sync, model_id, prompt, max_tokens)
        logger.info("  [Bedrock] OK — %d chars from %s", len(raw), model_id)

        result = parse_llm_response(raw, model_id)
        return {**result, "model_used": model_id}

    # ── Private helpers ───────────────────────────────────────────────────────

    def _get_client(self) -> Any:
        """Lazily creates and caches the boto3 bedrock-runtime client."""
        if self._client is not None:
            return self._client

        try:
            import boto3
        except ImportError as exc:
            raise HTTPException(
                status_code=500,
                detail=(
                    "boto3 is not installed.\n"
                    "Run: pip install boto3  (or: pip install -r requirements.txt)"
                ),
            ) from exc

        client_kwargs: Dict[str, Any] = {"region_name": self._region}

        if self._access_key_id and self._secret_access_key:
            client_kwargs["aws_access_key_id"] = self._access_key_id
            client_kwargs["aws_secret_access_key"] = self._secret_access_key
            if self._session_token:
                client_kwargs["aws_session_token"] = self._session_token

        if self._profile_name:
            import boto3
            session = boto3.Session(profile_name=self._profile_name)
            self._client = session.client("bedrock-runtime", **client_kwargs)
        else:
            self._client = boto3.client("bedrock-runtime", **client_kwargs)

        return self._client

    def _call_api_sync(self, model_id: str, prompt: str, max_tokens: int) -> str:
        """
        Synchronous Bedrock Converse call.
        Runs inside ``asyncio.to_thread`` — must not use ``await``.
        """
        effective = _effective_max_tokens(model_id, max_tokens)
        if effective != max_tokens:
            logger.debug(
                "  [Bedrock] model=%s  max_tokens capped %d -> %d",
                model_id, max_tokens, effective,
            )
        invoke_model_id = self._inference_profile_overrides.get(model_id, model_id)
        if invoke_model_id != model_id:
            logger.info(
                "  [Bedrock] using inference profile for %s  profile=%s",
                model_id, _truncate(invoke_model_id, 60),
            )
        try:
            client = self._get_client()
            response = client.converse(
                modelId=invoke_model_id,
                messages=[
                    {"role": "user", "content": [{"text": prompt}]}
                ],
                inferenceConfig={
                    "maxTokens": effective,
                    "temperature": 0.1,
                },
            )
            content = (
                response.get("output", {})
                .get("message", {})
                .get("content", [])
            )
            if not content:
                raise HTTPException(
                    status_code=500,
                    detail=f"Bedrock returned an empty response for model: {model_id}",
                )
            text = content[0].get("text", "")
            return text.strip() if text else ""

        except HTTPException:
            raise
        except Exception as exc:
            self._raise_classified_error(exc, model_id)

    def _raise_classified_error(self, exc: Exception, model_id: str) -> None:
        """Converts a boto3 / botocore exception into an informative HTTPException."""
        error_code = ""
        error_msg = str(exc)

        if hasattr(exc, "response"):
            error = exc.response.get("Error", {})
            error_code = error.get("Code", "")
            error_msg = error.get("Message", error_msg)

        logger.error(
            "  [Bedrock] error code=%s  msg=%s",
            error_code,
            _truncate(error_msg, 200),
        )

        if error_code in ("AccessDeniedException", "UnauthorizedException"):
            raise HTTPException(
                status_code=500,
                detail=(
                    "AWS credentials are invalid or lack 'bedrock:InvokeModel' permission.\n"
                    "Check AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY in your .env file,\n"
                    "or verify the IAM policy attached to your user / role."
                ),
            )
        if error_code == "ResourceNotFoundException":
            raise HTTPException(
                status_code=500,
                detail=(
                    f"Bedrock model '{model_id}' not found or not enabled.\n"
                    "Request model access at:\n"
                    "  https://console.aws.amazon.com/bedrock/home#/modelaccess"
                ),
            )
        if error_code == "ThrottlingException":
            raise HTTPException(
                status_code=500,
                detail=(
                    f"Bedrock rate limit exceeded for '{model_id}'.\n"
                    "Please wait a moment and try again."
                ),
            )
        if error_code == "ValidationException":
            raise HTTPException(
                status_code=500,
                detail=(
                    f"Bedrock validation error for '{model_id}':\n"
                    f"{_truncate(error_msg, 300)}"
                ),
            )
        if "EndpointConnectionError" in error_code or "Could not connect" in error_msg:
            raise HTTPException(
                status_code=500,
                detail=(
                    f"Cannot connect to AWS Bedrock in region '{self._region}'.\n"
                    "Verify AWS_REGION in your .env and your network connectivity."
                ),
            )
        raise HTTPException(
            status_code=500,
            detail=f"Bedrock error ({model_id}): {_truncate(error_msg, 300)}",
        )
