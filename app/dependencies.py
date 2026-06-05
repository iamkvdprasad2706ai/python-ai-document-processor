"""
FastAPI dependency injection providers.

Contains reusable dependencies for:
  - API key authentication
  - Rate limiter setup
  - Settings injection
"""

from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import APIKeyHeader
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import Settings, get_settings

logger = structlog.get_logger(__name__)

# ── Rate Limiter ───────────────────────────────────────────────────────────────

limiter = Limiter(key_func=get_remote_address)
"""
Global rate limiter instance.

Apply to routes using the @limiter.limit decorator:
    @limiter.limit("10/minute")
    async def my_endpoint(request: Request): ...
"""


# ── API Key Authentication ─────────────────────────────────────────────────────

_api_key_scheme = APIKeyHeader(
    name="X-API-Key",
    description="API key for authenticating requests to this service.",
    auto_error=False,
)


async def verify_api_key(
    request: Request,
    api_key: Annotated[str | None, Depends(_api_key_scheme)] = None,
    settings: Annotated[Settings, Depends(get_settings)] = None,  # type: ignore[assignment]
) -> str:
    """
    Validate the API key from the X-API-Key header.

    Raises:
        HTTPException(401): If API key is missing.
        HTTPException(403): If API key is invalid.

    Returns:
        The validated API key string.
    """
    if api_key is None:
        logger.warning(
            "auth_missing_api_key",
            path=request.url.path,
            client_ip=request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "MISSING_API_KEY",
                "message": f"API key required. Provide it via the '{settings.api_key_header}' header.",
            },
            headers={"WWW-Authenticate": "ApiKey"},
        )

    if api_key != settings.api_key:
        logger.warning(
            "auth_invalid_api_key",
            path=request.url.path,
            client_ip=request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "INVALID_API_KEY",
                "message": "The provided API key is invalid or has been revoked.",
            },
        )

    return api_key


# ── Typed Dependency Aliases ───────────────────────────────────────────────────

# Use these in route function signatures for clean, readable code:
#   async def my_route(settings: SettingsDep, _: AuthDep):
SettingsDep = Annotated[Settings, Depends(get_settings)]
AuthDep = Annotated[str, Depends(verify_api_key)]
