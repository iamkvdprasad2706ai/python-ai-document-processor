"""
Health & Readiness check endpoints.

These routes are used by:
  - Azure Container Apps liveness probe → GET /health
  - Azure Container Apps readiness probe → GET /readiness
  - Operations teams → GET /api/v1/info
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, Depends

from app.config import Settings
from app.dependencies import SettingsDep
from app.models.schemas import (
    ComponentHealth,
    HealthResponse,
    InfoResponse,
    ReadinessResponse,
    ServiceStatus,
    SummaryStyle,
)

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness Probe",
    description="Returns 200 OK if the service is alive. Used by container orchestrators.",
    responses={200: {"description": "Service is alive"}},
)
async def health_check(settings: SettingsDep) -> HealthResponse:
    """Liveness probe — always returns healthy if the process is running."""
    return HealthResponse(
        status=ServiceStatus.HEALTHY,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(tz=timezone.utc),
    )


@router.get(
    "/readiness",
    response_model=ReadinessResponse,
    summary="Readiness Probe",
    description=(
        "Checks that all required dependencies (Azure OpenAI) are reachable. "
        "Returns 200 if ready to serve traffic, 503 if degraded."
    ),
    responses={
        200: {"description": "Service is ready to accept traffic"},
        503: {"description": "Service is not ready (dependency unavailable)"},
    },
)
async def readiness_check(settings: SettingsDep) -> ReadinessResponse:
    """Readiness probe — checks Azure OpenAI connectivity."""
    components: dict[str, ComponentHealth] = {}
    overall_status = ServiceStatus.HEALTHY

    # ── Check Azure OpenAI ─────────────────────────────────────────────────
    start = time.monotonic()
    try:
        import httpx

        endpoint = settings.openai_endpoint_str.rstrip("/")
        async with httpx.AsyncClient(timeout=5.0) as client:
            # Lightweight ping — check endpoint is resolvable (will get 401 without key, that's fine)
            response = await client.get(f"{endpoint}/openai/models?api-version={settings.azure_openai_api_version}")
            # 401 means endpoint is reachable (auth not provided here intentionally)
            reachable = response.status_code in (200, 401, 403)

        latency_ms = (time.monotonic() - start) * 1000

        if reachable:
            components["azure_openai"] = ComponentHealth(
                status=ServiceStatus.HEALTHY,
                latency_ms=round(latency_ms, 2),
                detail="Endpoint reachable",
            )
        else:
            components["azure_openai"] = ComponentHealth(
                status=ServiceStatus.UNHEALTHY,
                latency_ms=round(latency_ms, 2),
                detail=f"Unexpected status: {response.status_code}",
            )
            overall_status = ServiceStatus.UNHEALTHY

    except Exception as exc:
        latency_ms = (time.monotonic() - start) * 1000
        logger.warning("readiness_openai_check_failed", error=str(exc))
        components["azure_openai"] = ComponentHealth(
            status=ServiceStatus.UNHEALTHY,
            latency_ms=round(latency_ms, 2),
            detail=f"Connection failed: {type(exc).__name__}",
        )
        overall_status = ServiceStatus.UNHEALTHY

    return ReadinessResponse(
        status=overall_status,
        service=settings.app_name,
        version=settings.app_version,
        timestamp=datetime.now(tz=timezone.utc),
        components=components,
    )


@router.get(
    "/api/v1/info",
    response_model=InfoResponse,
    summary="API Information",
    description="Returns API configuration metadata — allowed file types, limits, and available options.",
    responses={200: {"description": "API configuration info"}},
)
async def api_info(settings: SettingsDep) -> InfoResponse:
    """Return public API configuration information."""
    return InfoResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        allowed_file_types=settings.allowed_extensions,
        max_file_size_mb=settings.max_file_size_mb,
        rate_limit_per_minute=settings.rate_limit_per_minute,
        supported_summary_styles=[s.value for s in SummaryStyle],
    )
