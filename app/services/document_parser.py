"""
Document Parsing Service.

Handles text extraction from:
  - PDF files using PyMuPDF (fitz)  — handles multi-page, metadata, tables
  - DOCX files using python-docx    — handles paragraphs, tables, headers

All parsing is synchronous but wrapped in async-compatible interface.
File validation (type, size) is enforced before parsing begins.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import fitz  # PyMuPDF
import structlog
from docx import Document as DocxDocument
from docx.oxml.ns import qn
from fastapi import HTTPException, UploadFile, status

from app.config import Settings
from app.models.schemas import DocumentMetadata, DocumentType, ParsedDocument

logger = structlog.get_logger(__name__)

# ── MIME type → extension mapping for validation ───────────────────────────────
ALLOWED_MIME_TYPES: dict[str, DocumentType] = {
    "application/pdf": DocumentType.PDF,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": DocumentType.DOCX,
    "application/msword": DocumentType.DOCX,
}

EXTENSION_TO_TYPE: dict[str, DocumentType] = {
    ".pdf": DocumentType.PDF,
    ".docx": DocumentType.DOCX,
}


@dataclass
class RawDocument:
    """Internal container for uploaded document bytes."""

    filename: str
    content: bytes
    content_type: str
    doc_type: DocumentType


class DocumentParser:
    """
    Service class that validates and parses uploaded documents.

    Usage:
        parser = DocumentParser(settings)
        parsed = await parser.parse(upload_file)
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def parse(self, upload_file: UploadFile) -> ParsedDocument:
        """
        Validate and parse an uploaded file into a ParsedDocument.

        Args:
            upload_file: FastAPI UploadFile object.

        Returns:
            ParsedDocument with extracted text and metadata.

        Raises:
            HTTPException(400): If file type, size, or content is invalid.
            HTTPException(422): If the document cannot be parsed (e.g. corrupted).
        """
        raw = await self._validate_and_read(upload_file)

        logger.info(
            "document_parsing_started",
            filename=raw.filename,
            doc_type=raw.doc_type,
            size_bytes=len(raw.content),
        )

        if raw.doc_type == DocumentType.PDF:
            parsed = self._parse_pdf(raw)
        else:
            parsed = self._parse_docx(raw)

        logger.info(
            "document_parsing_completed",
            filename=raw.filename,
            word_count=parsed.metadata.word_count,
            page_count=parsed.metadata.page_count,
        )
        return parsed

    # ── Validation ─────────────────────────────────────────────────────────

    async def _validate_and_read(self, upload_file: UploadFile) -> RawDocument:
        """Read file bytes and validate type + size constraints."""
        filename = upload_file.filename or "unknown"
        suffix = Path(filename).suffix.lower()

        # 1. Validate extension
        if suffix not in EXTENSION_TO_TYPE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "INVALID_FILE_TYPE",
                    "message": (
                        f"File type '{suffix}' is not supported. "
                        f"Allowed types: {', '.join(EXTENSION_TO_TYPE.keys())}"
                    ),
                    "field": "file",
                },
            )

        doc_type = EXTENSION_TO_TYPE[suffix]

        # 2. Read file content
        content = await upload_file.read()

        # 3. Validate file size
        if len(content) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "EMPTY_FILE", "message": "Uploaded file is empty.", "field": "file"},
            )

        if len(content) > self._settings.max_file_size_bytes:
            max_mb = self._settings.max_file_size_mb
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail={
                    "code": "FILE_TOO_LARGE",
                    "message": f"File exceeds maximum size of {max_mb}MB.",
                    "field": "file",
                },
            )

        # 4. Validate MIME type (secondary check)
        content_type = upload_file.content_type or ""
        if content_type and content_type not in ALLOWED_MIME_TYPES:
            # Warn but don't reject — browsers sometimes send wrong MIME types
            logger.warning(
                "unexpected_mime_type",
                filename=filename,
                content_type=content_type,
                expected_for=doc_type,
            )

        return RawDocument(
            filename=filename,
            content=content,
            content_type=content_type,
            doc_type=doc_type,
        )

    # ── PDF Parsing ────────────────────────────────────────────────────────

    def _parse_pdf(self, raw: RawDocument) -> ParsedDocument:
        """Extract text and metadata from a PDF document using PyMuPDF."""
        try:
            doc = fitz.open(stream=raw.content, filetype="pdf")
        except Exception as exc:
            logger.error("pdf_open_failed", filename=raw.filename, error=str(exc))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "PDF_PARSE_ERROR",
                    "message": f"Could not open PDF file. It may be corrupted or password-protected. Detail: {exc}",
                    "field": "file",
                },
            ) from exc

        try:
            # Extract text from all pages
            text_parts: list[str] = []
            for page in doc:
                page_text = page.get_text("text")  # type: ignore[attr-defined]
                if page_text.strip():
                    text_parts.append(page_text)

            full_text = "\n\n".join(text_parts)

            # Extract PDF metadata
            pdf_metadata = doc.metadata or {}
            page_count = doc.page_count

        finally:
            doc.close()

        metadata = DocumentMetadata(
            filename=raw.filename,
            document_type=DocumentType.PDF,
            file_size_bytes=len(raw.content),
            page_count=page_count,
            word_count=self._count_words(full_text),
            character_count=len(full_text),
            author=pdf_metadata.get("author") or None,
            title=pdf_metadata.get("title") or None,
            created_at=self._parse_pdf_date(pdf_metadata.get("creationDate")),
        )

        return ParsedDocument(text=full_text, metadata=metadata)

    @staticmethod
    def _parse_pdf_date(date_str: str | None) -> datetime | None:
        """Parse PDF date string format: D:YYYYMMDDHHmmSSOHH'mm'."""
        if not date_str:
            return None
        try:
            # Remove "D:" prefix and timezone info
            clean = re.sub(r"^D:", "", date_str).split("+")[0].split("-")[0]
            clean = clean.rstrip("Z").rstrip("'")
            return datetime.strptime(clean[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except (ValueError, IndexError):
            return None

    # ── DOCX Parsing ───────────────────────────────────────────────────────

    def _parse_docx(self, raw: RawDocument) -> ParsedDocument:
        """Extract text and metadata from a DOCX document using python-docx."""
        try:
            doc = DocxDocument(io.BytesIO(raw.content))
        except Exception as exc:
            logger.error("docx_open_failed", filename=raw.filename, error=str(exc))
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "DOCX_PARSE_ERROR",
                    "message": f"Could not open DOCX file. It may be corrupted. Detail: {exc}",
                    "field": "file",
                },
            ) from exc

        text_parts: list[str] = []

        # Extract paragraph text (including headers)
        for para in doc.paragraphs:
            if para.text.strip():
                text_parts.append(para.text)

        # Extract text from all tables
        for table in doc.tables:
            for row in table.rows:
                row_texts = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_texts:
                    text_parts.append(" | ".join(row_texts))

        full_text = "\n".join(text_parts)

        # Extract core document properties
        core_props = doc.core_properties
        author = core_props.author or None
        title = core_props.title or None
        created_at: datetime | None = None
        if core_props.created:
            created_at = core_props.created
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)

        # Count pages via XML (not always accurate, best effort)
        page_count = self._count_docx_pages(doc)

        metadata = DocumentMetadata(
            filename=raw.filename,
            document_type=DocumentType.DOCX,
            file_size_bytes=len(raw.content),
            page_count=page_count,
            word_count=self._count_words(full_text),
            character_count=len(full_text),
            author=author,
            title=title,
            created_at=created_at,
        )

        return ParsedDocument(text=full_text, metadata=metadata)

    @staticmethod
    def _count_docx_pages(doc: DocxDocument) -> int:
        """Estimate page count from DOCX XML properties (best effort)."""
        try:
            settings_element = doc.element.body.xmlbody  # type: ignore[attr-defined]
        except AttributeError:
            pass

        # Try to find page count in document settings
        try:
            body = doc.element.body
            for child in body.iter():
                tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                if tag == "numPages":
                    return int(child.text or "1")
        except Exception:
            pass

        # Fallback: estimate from word count
        word_count = sum(len(p.text.split()) for p in doc.paragraphs)
        return max(1, word_count // 300)  # ~300 words per page

    # ── Utilities ──────────────────────────────────────────────────────────

    @staticmethod
    def _count_words(text: str) -> int:
        """Count words in extracted text."""
        return len(text.split())
