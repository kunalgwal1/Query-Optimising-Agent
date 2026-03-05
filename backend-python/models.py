from typing import Dict, List, Optional

from pydantic import BaseModel, field_validator


class OptimizeRequest(BaseModel):
    query: str
    model_override: Optional[str] = None

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("query field must not be empty")
        return v


class OptimizeResponse(BaseModel):
    status: str
    optimized_query: str
    reasoning: str
    model_used: str


class ValidateRequest(BaseModel):
    query: str

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("query field must not be empty")
        return v


class ValidateResponse(BaseModel):
    valid: bool
    error: Optional[str] = None
    # "syntax" = SQL/parse error  |  "forbidden" = dangerous keyword
    error_type: Optional[str] = None


class ProviderStatus(BaseModel):
    """Reported per-provider in the health endpoint."""
    configured: bool


class HealthResponse(BaseModel):
    status: str
    default_model: str
    available_models: List[str]           # ordered list of model IDs
    model_display_names: Dict[str, str]   # model_id → human-readable label
    providers: Dict[str, ProviderStatus]  # provider_key → status


class ErrorResponse(BaseModel):
    detail: str
