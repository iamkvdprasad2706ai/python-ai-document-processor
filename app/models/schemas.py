"""
Pydantic v2 request/response schemas.

All API contracts are defined here with full type safety,
validation rules, and OpenAPI documentation metadata.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, Field, field_validator


# ── Enums ──────────────────────────────────────────────────────────────────────


class SummaryStyle(str, Enum):
    """Supported summary output styles."""

    BRIEF = "brief"
    DETAILED = "detailed"
    BULLET_POINTS = "bullet_points"


class DocumentType(str, Enum):
    """Supported document file types."""

    PDF = "pdf"
    DOCX = "docx"


class ProcessingStatus(str, Enum):
    """Status of document processing."""

    SUCCESS = "success"
    PARTIAL = "partial"   # Summarized but some pages failed
    FAILED = "failed"


# ── Document Metadata ──────────────────────────────────────────────────────────


class DocumentMetadata(BaseModel):
    """Metadata extracted from the processed document."""

    filename: Annotated[str, Field(description="Original uploaded filename")]
    document_type: Annotated[DocumentType, Field(description="Type of document (pdf/docx)")]
    file_size_bytes: Annotated[int, Field(ge=0, description="File size in bytes")]
    page_count: Annotated[int, Field(ge=0, description="Number of pages or sections")]
    word_count: Annotated[int, Field(ge=0, description="Approximate word count")]
    character_count: Annotated[int, Field(ge=0, description="Total character count")]
    author: Annotated[str | None, Field(default=None, description="Document author if available")]
    title: Annotated[str | None, Field(default=None, description="Document title if available")]
    created_at: Annotated[
        datetime | None, Field(default=None, description="Document creation timestamp")
    ]


# ── Token Usage ────────────────────────────────────────────────────────────────


class TokenUsage(BaseModel):
    """LLM token consumption for cost tracking."""

    prompt_tokens: Annotated[int, Field(ge=0, description="Tokens used in the prompt(s)")]
    completion_tokens: Annotated[
        int, Field(ge=0, description="Tokens generated in completion(s)")
    ]
    total_tokens: Annotated[int, Field(ge=0, description="Total tokens consumed")]
    chunks_processed: Annotated[
        int, Field(ge=1, description="Number of chunks processed (map-reduce)")
    ]


# ── Summarization Response ─────────────────────────────────────────────────────


class SummarizationResponse(BaseModel):
    """Successful document summarization response."""

    request_id: Annotated[str, Field(description="Unique request identifier for tracing")]
    status: Annotated[ProcessingStatus, Field(description="Processing result status")]
    summary: Annotated[str, Field(min_length=1, description="Generated document summary")]
    summary_style: Annotated[SummaryStyle, Field(description="Style of summary generated")]
    summary_word_count: Annotated[int, Field(ge=0, description="Word count of the summary")]
    document: Annotated[DocumentMetadata, Field(description="Extracted document metadata")]
    token_usage: Annotated[TokenUsage, Field(description="LLM token consumption details")]
    model_used: Annotated[str, Field(description="Azure OpenAI model/deployment used")]
    processing_time_ms: Annotated[
        float, Field(ge=0, description="Total processing time in milliseconds")
    ]
    processed_at: Annotated[
        datetime, Field(description="UTC timestamp when processing completed")
    ]

    model_config = {
        "json_schema_extra": {
            "example": {
                "request_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "success",
                "summary": "This document describes the quarterly financial results...",
                "summary_style": "brief",
                "summary_word_count": 150,
                "document": {
                    "filename": "Q1_Report.pdf",
                    "document_type": "pdf",
                    "file_size_bytes": 204800,
                    "page_count": 12,
                    "word_count": 4500,
                    "character_count": 28000,
                    "author": "Finance Team",
                    "title": "Q1 Financial Report 2024",
                    "created_at": "2024-04-01T09:00:00Z",
                },
                "token_usage": {
                    "prompt_tokens": 4200,
                    "completion_tokens": 350,
                    "total_tokens": 4550,
                    "chunks_processed": 2,
                },
                "model_used": "gpt-4o",
                "processing_time_ms": 3420.5,
                "processed_at": "2024-04-15T14:30:00Z",
            }
        }
    }


# ── Health Responses ───────────────────────────────────────────────────────────


class ServiceStatus(str, Enum):
    """Health status of a service component."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class ComponentHealth(BaseModel):
    """Health status of an individual service component."""

    status: ServiceStatus
    latency_ms: float | None = None
    detail: str | None = None


class HealthResponse(BaseModel):
    """Liveness probe response."""

    status: Annotated[ServiceStatus, Field(description="Overall service health")]
    service: Annotated[str, Field(description="Service name")]
    version: Annotated[str, Field(description="Application version")]
    environment: Annotated[str, Field(description="Deployment environment")]
    timestamp: Annotated[datetime, Field(description="UTC timestamp of health check")]


class ReadinessResponse(BaseModel):
    """Readiness probe response including dependency checks."""

    status: Annotated[ServiceStatus, Field(description="Overall readiness status")]
    service: Annotated[str, Field(description="Service name")]
    version: Annotated[str, Field(description="Application version")]
    timestamp: Annotated[datetime, Field(description="UTC timestamp of readiness check")]
    components: Annotated[
        dict[str, ComponentHealth], Field(description="Health of individual dependencies")
    ]


class InfoResponse(BaseModel):
    """API information response."""

    name: str
    version: str
    environment: str
    allowed_file_types: list[str]
    max_file_size_mb: int
    rate_limit_per_minute: int
    supported_summary_styles: list[str]


# ── Error Responses ────────────────────────────────────────────────────────────


class ErrorDetail(BaseModel):
    """Structured error detail."""

    code: Annotated[str, Field(description="Machine-readable error code")]
    message: Annotated[str, Field(description="Human-readable error message")]
    field: Annotated[str | None, Field(default=None, description="Field that caused the error")]


class ErrorResponse(BaseModel):
    """Standardized error response body."""

    request_id: Annotated[str, Field(description="Request ID for tracing")]
    status_code: Annotated[int, Field(description="HTTP status code")]
    error: Annotated[str, Field(description="Error category")]
    details: Annotated[list[ErrorDetail], Field(description="Detailed error information")]
    timestamp: Annotated[datetime, Field(description="UTC timestamp of error")]

    model_config = {
        "json_schema_extra": {
            "example": {
                "request_id": "550e8400-e29b-41d4-a716-446655440000",
                "status_code": 422,
                "error": "VALIDATION_ERROR",
                "details": [
                    {
                        "code": "INVALID_FILE_TYPE",
                        "message": "Only .pdf and .docx files are supported",
                        "field": "file",
                    }
                ],
                "timestamp": "2024-04-15T14:30:00Z",
            }
        }
    }


# ── Internal / Service Layer Models ───────────────────────────────────────────


class ParsedDocument(BaseModel):
    """Internal model representing text extracted from a document."""

    text: Annotated[str, Field(description="Full extracted text content")]
    metadata: Annotated[DocumentMetadata, Field(description="Document metadata")]

    @field_validator("text")
    @classmethod
    def text_must_not_be_empty(cls, v: str) -> str:
        """Ensure extracted text is not blank."""
        stripped = v.strip()
        if not stripped:
            raise ValueError("Extracted document text is empty — document may be image-only")
        return stripped
