import json
import logging
import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from bedrock_provider import BedrockProvider
from bigquery_validator import validate_query
from gemini_provider import GeminiProvider
from llm_registry import get_all_models, get_default_model_id
from llm_router import LLMRouter
from models import (
    ErrorResponse,
    HealthResponse,
    OptimizeRequest,
    OptimizeResponse,
    ProviderStatus,
    ValidateRequest,
    ValidateResponse,
)

# ── Load .env from this file's directory ──────────────────────────────────────
load_dotenv(dotenv_path=Path(__file__).parent / ".env")

# ── Gemini config ─────────────────────────────────────────────────────────────
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MAX_TOKENS: int = int(os.getenv("GEMINI_MAX_TOKENS", "8192"))

# ── AWS Bedrock config ────────────────────────────────────────────────────────
AWS_REGION: str = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_SESSION_TOKEN: str = os.getenv("AWS_SESSION_TOKEN", "")
AWS_PROFILE: str = os.getenv("AWS_PROFILE", "")


def _parse_bedrock_inference_profiles() -> dict:
    """Parse BEDROCK_INFERENCE_PROFILES JSON from env. Returns {} if unset or invalid."""
    raw = os.getenv("BEDROCK_INFERENCE_PROFILES", "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            logging.getLogger(__name__).warning(
                "BEDROCK_INFERENCE_PROFILES must be a JSON object; ignoring"
            )
            return {}
        return {str(k): str(v) for k, v in data.items()}
    except json.JSONDecodeError as e:
        logging.getLogger(__name__).warning(
            "BEDROCK_INFERENCE_PROFILES invalid JSON: %s; ignoring", e
        )
        return {}

# ── App config ────────────────────────────────────────────────────────────────
DEFAULT_MODEL_ID: str = os.getenv("DEFAULT_MODEL", get_default_model_id())
MAX_TOKENS: int = GEMINI_MAX_TOKENS   # shared token budget for all providers
PORT: int = int(os.getenv("PORT", "8000"))
HOST: str = os.getenv("HOST", "0.0.0.0")
FRONTEND_DIR: str = os.getenv("FRONTEND_DIR", "../frontend")

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-5s  %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)

# ── Build providers ───────────────────────────────────────────────────────────
_gemini_provider = GeminiProvider(api_key=GEMINI_API_KEY)

_bedrock_provider = BedrockProvider(
    region=AWS_REGION,
    access_key_id=AWS_ACCESS_KEY_ID or None,
    secret_access_key=AWS_SECRET_ACCESS_KEY or None,
    session_token=AWS_SESSION_TOKEN or None,
    profile_name=AWS_PROFILE or None,
    inference_profile_overrides=_parse_bedrock_inference_profiles(),
)

# ── Wire up the router ────────────────────────────────────────────────────────
_llm_router = LLMRouter(
    providers={
        "gemini": _gemini_provider,
        "bedrock": _bedrock_provider,
    }
)

# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(
    title="Query Optimization Agent",
    version="3.0.0",
    description=(
        "BigQuery SQL optimizer powered by Google Gemini and AWS Bedrock models."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=3600,
)

_frontend_path = Path(FRONTEND_DIR).resolve()
if _frontend_path.is_dir():
    app.mount("/static", StaticFiles(directory=str(_frontend_path)), name="static")
    logger.info("  [Static] Serving /static/** from: %s", _frontend_path)
else:
    logger.warning("  [Static] Frontend directory not found: %s", _frontend_path)


# ── Exception handlers ────────────────────────────────────────────────────────

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(detail=exc.detail).model_dump(),
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.error("  [UNHANDLED] %s", exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(detail=f"Unexpected error: {exc}").model_dump(),
    )


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def serve_frontend():
    index_file = _frontend_path / "index.html"
    if index_file.is_file():
        return FileResponse(str(index_file), media_type="text/html")
    return JSONResponse(
        content={"message": "Frontend not found. API is running.", "status": "ok"}
    )


@app.get("/health", response_model=HealthResponse)
async def health_check():
    all_models = get_all_models()
    return HealthResponse(
        status="healthy",
        default_model=DEFAULT_MODEL_ID,
        available_models=[m.id for m in all_models],
        model_display_names={m.id: m.display_name for m in all_models},
        providers={
            "gemini": ProviderStatus(configured=_gemini_provider.is_configured),
            "bedrock": ProviderStatus(
                configured=bool(
                    (AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY) or AWS_PROFILE
                )
            ),
        },
    )


@app.post("/api/optimize", response_model=OptimizeResponse)
async def optimize_query(body: OptimizeRequest):
    query = body.query.strip()
    model_id = (body.model_override or "").strip() or DEFAULT_MODEL_ID

    logger.info("")
    logger.info(">" * 60)
    logger.info("  /api/optimize  model=%s  query_len=%d", model_id, len(query))
    logger.info(">" * 60)

    result = await _llm_router.invoke(
        query=query,
        model_id=model_id,
        max_tokens=MAX_TOKENS,
    )

    logger.info("  [OK] Optimization complete via %s", result.get("model_used"))

    return OptimizeResponse(
        status="success",
        optimized_query=result.get("optimized_query", ""),
        reasoning=result.get("reasoning", ""),
        model_used=result.get("model_used", model_id),
    )


@app.post("/api/validate", response_model=ValidateResponse)
async def validate_query_endpoint(body: ValidateRequest):
    logger.info("  /api/validate triggered")
    error_message, error_type = validate_query(body.query.strip())

    if error_message is not None:
        return ValidateResponse(valid=False, error=error_message, error_type=error_type)
    return ValidateResponse(valid=True)


# ── Entrypoint ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logger.info("=" * 60)
    logger.info("  Query Optimization Agent  v3.0  (FastAPI)")
    logger.info("  Host           : %s", HOST)
    logger.info("  Port           : %d", PORT)
    logger.info("  Default model  : %s", DEFAULT_MODEL_ID)
    logger.info("  Gemini key     : %s", "set" if GEMINI_API_KEY else "NOT SET")
    logger.info("  AWS region     : %s", AWS_REGION)
    logger.info("  AWS keys       : %s", "set" if AWS_ACCESS_KEY_ID else "NOT SET (env/role)")
    logger.info("  AWS profile    : %s", AWS_PROFILE or "—")
    logger.info("  Frontend       : %s", _frontend_path)
    logger.info("=" * 60)
    uvicorn.run(app, host=HOST, port=PORT)
