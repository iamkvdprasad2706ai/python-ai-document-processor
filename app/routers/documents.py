"""
Document summarization API router.

Endpoint:
    POST /api/v1/documents/summarize
        - Accepts multipart/form-data with file + optional summary_style
        - Validates file type and size
        - Extracts text via DocumentParser
        - Generates summary via SummarizationService
        - Returns structured SummarizationResponse JSON
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import JSONResponse

from app.config import Settings
from app.dependencies import AuthDep, SettingsDep
from app.models.schemas import ProcessingStatus, SummarizationResponse, SummaryStyle
from app.services.document_parser import DocumentParser
from app.services.summarization import SummarizationService

logger = structlog.get_logger(__name__)

router = APIRouter(
    prefix="/api/v1/documents",
    tags=["Documents"],
    dependencies=[Depends(AuthDep)],  # All routes require API key
)


@router.post(
    "/summarize",
    response_model=SummarizationResponse,
    status_code=status.HTTP_200_OK,
    summary="Summarize Document",
    description="""
Upload a PDF or DOCX document and receive an AI-generated summary.

**Supported file types:** `.pdf`, `.docx`

**Summary styles:**
- `brief` — 1-3 concise paragraphs covering the main points
- `detailed` — Structured summary with Overview, Key Points, Details, and Conclusions sections
- `bullet_points` — 5-15 bullet points extracting key information

**Large documents:** Files exceeding the chunk token threshold are automatically processed 
using a **Map-Reduce** strategy — the document is split into sections, each summarized 
independently, then combined into a final coherent summary.

**Authentication:** Include your API key in the `X-API-Key` header.
    """,
    responses={
        200: {"description": "Document successfully summarized"},
        400: {"description": "Invalid file type or empty file"},
        401: {"description": "Missing API key"},
        403: {"description": "Invalid API key"},
        413: {"description": "File exceeds maximum size limit"},
        422: {"description": "Document cannot be parsed (corrupted or unsupported format)"},
        429: {"description": "Rate limit exceeded"},
        502: {"description": "Azure OpenAI service unavailable"},
    },
)
async def summarize_document(
    file: UploadFile = File(
        ...,
        description="PDF or DOCX document to summarize (max 50MB)",
    ),
    summary_style: SummaryStyle = Query(
        default=SummaryStyle.BRIEF,
        description="Style of summary to generate",
        alias="style",
    ),
    settings: Settings = Depends(SettingsDep),
) -> SummarizationResponse:
    """
    Summarize an uploaded PDF or DOCX document using Azure OpenAI.
    """
    request_id = str(uuid.uuid4())
    processing_start = time.monotonic()

    structlog.contextvars.bind_contextvars(
        request_id=request_id,
        filename=file.filename,
        summary_style=summary_style,
    )

    logger.info("summarize_request_received", filename=file.filename, style=summary_style)

    # ── Step 1: Parse the document ─────────────────────────────────────────
    parser = DocumentParser(settings)
    parsed_doc = await parser.parse(file)

    logger.info(
        "document_parsed",
        word_count=parsed_doc.metadata.word_count,
        page_count=parsed_doc.metadata.page_count,
    )

    # ── Step 2: Summarize via Azure OpenAI ─────────────────────────────────
    summarizer = SummarizationService(settings)

    try:
        summary_result = await summarizer.summarize(parsed_doc, summary_style)
    except Exception as exc:
        logger.error("summarization_failed", error=str(exc), exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={
                "request_id": request_id,
                "status_code": 502,
                "error": "AI_SERVICE_ERROR",
                "details": [
                    {
                        "code": "OPENAI_UNAVAILABLE",
                        "message": (
                            "Failed to generate summary. "
                            "Azure OpenAI service may be temporarily unavailable. "
                            "Please retry in a few moments."
                        ),
                    }
                ],
                "timestamp": datetime.now(tz=timezone.utc).isoformat(),
            },
        )

    total_ms = (time.monotonic() - processing_start) * 1000

    # ── Step 3: Build and return the response ──────────────────────────────
    response = SummarizationResponse(
        request_id=request_id,
        status=ProcessingStatus.SUCCESS,
        summary=summary_result.summary,
        summary_style=summary_style,
        summary_word_count=len(summary_result.summary.split()),
        document=parsed_doc.metadata,
        token_usage=summary_result.token_usage,
        model_used=summary_result.model_used,
        processing_time_ms=round(total_ms, 2),
        processed_at=datetime.now(tz=timezone.utc),
    )

    logger.info(
        "summarize_request_completed",
        processing_time_ms=round(total_ms, 2),
        total_tokens=summary_result.token_usage.total_tokens,
        summary_words=response.summary_word_count,
    )

    return response
