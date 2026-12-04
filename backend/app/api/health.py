from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter

from app.config import get_settings
from app.schemas.detection import HealthResponse
from app.services.model_registry import get_model_registry

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    configuration_error = settings.supabase_configuration_error
    return HealthResponse(
        status="online",
        version="0.1.0",
        checked_at=datetime.now(UTC).isoformat(),
        supabase_configured=configuration_error is None,
        supabase_configuration_error=configuration_error,
        evidence_storage_configured=bool(settings.evidence_bucket),
        models=get_model_registry().health(),
    )
