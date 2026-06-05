"""
Structured JSON logging middleware using structlog.

Adds request-level context (request_id, method, path, status, duration)
to every log line. Integrates with Azure Application Insights when configured.
"""

from __future__ import annotations

import time
import uuid
from typing import Callable

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

logger = structlog.get_logger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    ASGI middleware that logs every request/response with structured JSON.

    Adds the following fields to each log entry:
        - request_id: Unique UUID per request (also injected as response header)
        - method: HTTP method
        - path: Request path
        - query_string: URL query parameters
        - status_code: HTTP response status
        - duration_ms: Processing time in milliseconds
        - client_ip: Remote client IP address
        - user_agent: Client User-Agent string
    """

    def __init__(self, app: ASGIApp, *, exclude_paths: list[str] | None = None) -> None:
        super().__init__(app)
        self.exclude_paths = exclude_paths or ["/health", "/readiness", "/metrics"]

    async def dispatch(self, request: Request, call_next: Callable) -> Response:  # type: ignore[type-arg]
        # Skip logging for excluded paths (health probes, metrics)
        if request.url.path in self.exclude_paths:
            return await call_next(request)  # type: ignore[return-value]

        request_id = str(uuid.uuid4())
        start_time = time.monotonic()

        # Bind request context to all log messages in this request's scope
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            query_string=str(request.url.query),
            client_ip=self._get_client_ip(request),
            user_agent=request.headers.get("user-agent", "unknown"),
        )

        logger.info("request_started")

        try:
            response: Response = await call_next(request)  # type: ignore[assignment]
        except Exception as exc:
            duration_ms = (time.monotonic() - start_time) * 1000
            logger.error(
                "request_failed_unhandled",
                duration_ms=round(duration_ms, 2),
                error=str(exc),
                exc_info=True,
            )
            raise

        duration_ms = (time.monotonic() - start_time) * 1000

        log_fn = logger.warning if response.status_code >= 400 else logger.info
        log_fn(
            "request_completed",
            status_code=response.status_code,
            duration_ms=round(duration_ms, 2),
        )

        # Inject request ID into response headers for client-side tracing
        response.headers["X-Request-ID"] = request_id

        return response

    @staticmethod
    def _get_client_ip(request: Request) -> str:
        """Extract real client IP, respecting X-Forwarded-For from load balancers."""
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        if request.client:
            return request.client.host
        return "unknown"


def configure_logging(log_level: str = "INFO", is_production: bool = False) -> None:
    """
    Configure structlog for structured JSON logging.

    In production: outputs JSON to stdout (ingested by Azure Monitor).
    In development: outputs human-readable colored console format.
    """
    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
    ]

    if is_production:
        # JSON output for Azure Monitor / Log Analytics
        structlog.configure(
            processors=[
                *shared_processors,
                structlog.processors.dict_tracebacks,
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(
                getattr(__import__("logging"), log_level)
            ),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(),
            cache_logger_on_first_use=True,
        )
    else:
        # Pretty console output for development
        structlog.configure(
            processors=[
                *shared_processors,
                structlog.dev.ConsoleRenderer(colors=True),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(
                getattr(__import__("logging"), log_level)
            ),
            context_class=dict,
            logger_factory=structlog.PrintLoggerFactory(),
            cache_logger_on_first_use=True,
        )
