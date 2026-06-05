"""
FastAPI application entry point.

Configures:
  - Structured logging
  - CORS middleware
  - Request logging middleware
  - Rate limiting (slowapi)
  - Global exception handlers
  - API routers
  - OpenAPI / Swagger documentation (custom schema + security scheme)
  - Lifespan startup/shutdown hooks
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import structlog
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, RedirectResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.config import get_settings
from app.dependencies import limiter
from app.middleware.logging_middleware import RequestLoggingMiddleware, configure_logging
from app.routers import documents, health

logger = structlog.get_logger(__name__)


# ── Lifespan ───────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application startup and shutdown lifecycle hook."""
    settings = get_settings()

    # Configure logging before anything else
    configure_logging(
        log_level=settings.log_level,
        is_production=settings.is_production,
    )

    logger.info(
        "application_starting",
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )

    # Configure Application Insights if connection string is provided
    if settings.applicationinsights_connection_string:
        try:
            from opencensus.ext.azure import metrics_exporter  # noqa: F401
            logger.info("application_insights_configured")
        except ImportError:
            logger.warning("application_insights_import_failed")

    logger.info("application_started")

    yield  # Application runs here

    logger.info("application_shutting_down")


# ── FastAPI Application ────────────────────────────────────────────────────────


def create_app() -> FastAPI:
    """
    Application factory — creates and configures the FastAPI instance.

    Using a factory function enables easy testing with different settings.
    """
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="""
## Python AI Document Processor

A **production-ready REST API** that accepts PDF and Word documents, extracts their content,
and returns AI-generated summaries powered by **Azure OpenAI (GPT-4o)**.

---

## 🔐 Authentication

All `/api/v1/*` endpoints require an API key passed via the **`X-API-Key`** header.

**How to authenticate in Swagger UI:**
1. Click the **🔓 Authorize** button (top-right of this page)
2. Enter your API key in the `ApiKeyHeader` field
3. Click **Authorize** → all subsequent requests will include the header automatically

---

## 📄 Supported Document Formats

| Format | Extension | Notes |
|--------|-----------|-------|
| PDF    | `.pdf`    | Multi-page, text-based. Scanned/image-only PDFs may return limited text. |
| Word   | `.docx`   | Paragraphs, tables, and headings are all extracted. |

**Maximum file size:** 50 MB (configurable)

---

## 🤖 Summary Styles

| Style          | Output |
|----------------|--------|
| `brief`        | 1–3 concise paragraphs covering the key points |
| `detailed`     | Structured sections: Overview, Key Points, Details, Conclusions |
| `bullet_points`| 5–15 actionable bullet points |

---

## ⚡ Large Document Handling

Documents exceeding the token limit are automatically processed using a **Map-Reduce** strategy:

1. The document is split into token-bounded chunks (with overlap)
2. Each chunk is summarized independently (in parallel)
3. The chunk summaries are combined into a final coherent summary

---

## 🚀 Quick Start

```bash
curl -X POST "https://your-service.azurecontainerapps.io/api/v1/documents/summarize?style=brief" \\
  -H "X-API-Key: your-api-key" \\
  -H "accept: application/json" \\
  -F "file=@report.pdf"
```

---

## 📊 Response Fields

Every successful response includes:
- `request_id` — Unique UUID for distributed tracing
- `summary` — The AI-generated summary text
- `document` — Metadata: filename, page count, word count, author
- `token_usage` — Prompt + completion tokens consumed (for cost tracking)
- `processing_time_ms` — End-to-end latency in milliseconds
        """,
        contact={
            "name": "AI Document Processor Team",
            "email": "support@yourdomain.com",
            "url": "https://github.com/your-org/python-ai-document-processor",
        },
        license_info={
            "name": "MIT License",
            "url": "https://opensource.org/licenses/MIT",
        },
        openapi_tags=[
            {
                "name": "Documents",
                "description": (
                    "Upload PDF or DOCX documents and receive AI-generated summaries. "
                    "Requires `X-API-Key` header authentication."
                ),
                "externalDocs": {
                    "description": "Supported formats",
                    "url": "https://github.com/your-org/python-ai-document-processor#supported-document-formats",
                },
            },
            {
                "name": "Health",
                "description": (
                    "Liveness and readiness probes for container orchestrators (Azure Container Apps). "
                    "No authentication required."
                ),
            },
        ],
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
        # ── Swagger UI customisation ──────────────────────────────────────────
        swagger_ui_parameters={
            # Enable "Try it out" by default on all endpoints
            "tryItOutEnabled": True,
            # Show request duration after each call
            "displayRequestDuration": True,
            # Show a filter box to search operations
            "filter": True,
            # Expand models section by 2 levels
            "defaultModelsExpandDepth": 2,
            "defaultModelExpandDepth": 3,
            # Persist the Authorize dialog token between browser sessions
            "persistAuthorization": True,
            # Syntax highlight theme
            "syntaxHighlight.theme": "monokai",
            # Collapse all operations initially (show only tag groups)
            "docExpansion": "list",
            # Show the request/response schemas sorted alphabetically
            "operationsSorter": "alpha",
        },
    )

    # ── Attach custom OpenAPI schema (adds ApiKeyHeader security scheme) ────
    _attach_custom_openapi(app)

    # ── Rate Limiter State ─────────────────────────────────────────────────
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
    app.add_middleware(SlowAPIMiddleware)

    # ── CORS Middleware ────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    # ── Request Logging Middleware ─────────────────────────────────────────
    app.add_middleware(
        RequestLoggingMiddleware,
        exclude_paths=["/health", "/readiness", "/metrics"],
    )

    # ── Global Exception Handlers ──────────────────────────────────────────
    app.add_exception_handler(HTTPException, _http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _unhandled_exception_handler)

    # ── Routers ────────────────────────────────────────────────────────────
    app.include_router(health.router)
    app.include_router(documents.router)

    # ── Convenience redirect: / → /docs ───────────────────────────────────
    @app.get("/", include_in_schema=False)
    async def root_redirect() -> RedirectResponse:
        """Redirect root to Swagger UI."""
        return RedirectResponse(url="/docs")

    return app


# ── Custom OpenAPI Schema ──────────────────────────────────────────────────────


def _attach_custom_openapi(app: FastAPI) -> None:
    """
    Replace the default OpenAPI schema generator with a custom one that adds:

    1. ApiKeyHeader security scheme — makes the Authorize button appear in Swagger UI
    2. Security requirement on all /api/v1/* routes — padlock icon per endpoint
    3. Servers block — shows the correct base URL in Swagger UI
    4. x-logo extension — custom branding in ReDoc
    """

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema  # type: ignore[return-value]

        settings = get_settings()

        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            contact=app.contact,
            license_info=app.license_info,
            tags=app.openapi_tags,
            routes=app.routes,
        )

        # ── 1. Security scheme definition ──────────────────────────────────
        schema.setdefault("components", {})
        schema["components"]["securitySchemes"] = {
            "ApiKeyHeader": {
                "type": "apiKey",
                "in": "header",
                "name": "X-API-Key",
                "description": (
                    "**API Key Authentication**\n\n"
                    "Pass your API key in the `X-API-Key` HTTP header.\n\n"
                    "```\n"
                    "X-API-Key: your-secret-api-key\n"
                    "```\n\n"
                    "Contact your administrator if you need an API key."
                ),
            }
        }

        # ── 2. Apply security requirement to protected routes ───────────────
        _PUBLIC_PATHS = {"/health", "/readiness", "/api/v1/info", "/", "/docs", "/redoc"}

        for path, path_item in schema.get("paths", {}).items():
            if path in _PUBLIC_PATHS:
                continue
            for method_data in path_item.values():
                if isinstance(method_data, dict):
                    method_data["security"] = [{"ApiKeyHeader": []}]

        # ── 3. Servers block ───────────────────────────────────────────────
        schema["servers"] = [
            {
                "url": "/",
                "description": "Current server",
            },
            {
                "url": "https://your-service.azurecontainerapps.io",
                "description": "Azure Container Apps (Production)",
            },
        ]

        # ── 4. x-logo for ReDoc branding ──────────────────────────────────
        schema.setdefault("info", {})
        schema["info"]["x-logo"] = {
            "url": "https://fastapi.tiangolo.com/img/logo-margin/logo-teal.png",
            "altText": "Python AI Document Processor",
        }

        app.openapi_schema = schema
        return schema  # type: ignore[return-value]

    app.openapi = custom_openapi  # type: ignore[method-assign]


# ── Exception Handlers ─────────────────────────────────────────────────────────


async def _http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handle FastAPI HTTP exceptions with standardized error format."""
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    detail = exc.detail

    if isinstance(detail, dict):
        details = [detail]
    elif isinstance(detail, list):
        details = detail
    else:
        details = [{"code": "HTTP_ERROR", "message": str(detail)}]

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "request_id": request_id,
            "status_code": exc.status_code,
            "error": _status_to_error_name(exc.status_code),
            "details": details,
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        },
        headers=exc.headers,
    )


async def _validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handle Pydantic validation errors with field-level details."""
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    details = [
        {
            "code": "VALIDATION_ERROR",
            "message": " → ".join(str(loc) for loc in error["loc"]) + f": {error['msg']}",
            "field": ".".join(str(loc) for loc in error["loc"]),
        }
        for error in exc.errors()
    ]

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "request_id": request_id,
            "status_code": 422,
            "error": "VALIDATION_ERROR",
            "details": details,
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        },
    )


async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all for unexpected exceptions — logs and returns 500."""
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    logger.error(
        "unhandled_exception",
        request_id=request_id,
        path=request.url.path,
        error=str(exc),
        exc_info=True,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "request_id": request_id,
            "status_code": 500,
            "error": "INTERNAL_SERVER_ERROR",
            "details": [
                {
                    "code": "UNEXPECTED_ERROR",
                    "message": (
                        "An unexpected error occurred. Our team has been notified. "
                        f"Please reference request ID: {request_id}"
                    ),
                }
            ],
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        },
    )


def _status_to_error_name(status_code: int) -> str:
    """Map HTTP status code to a readable error category name."""
    mapping = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        413: "PAYLOAD_TOO_LARGE",
        422: "UNPROCESSABLE_ENTITY",
        429: "RATE_LIMIT_EXCEEDED",
        500: "INTERNAL_SERVER_ERROR",
        502: "BAD_GATEWAY",
        503: "SERVICE_UNAVAILABLE",
    }
    return mapping.get(status_code, "HTTP_ERROR")


# ── WSGI/ASGI Entry Point ──────────────────────────────────────────────────────

app = create_app()

if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )
