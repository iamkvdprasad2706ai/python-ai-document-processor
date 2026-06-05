"""
Unit tests for DocumentParser service.

Tests cover:
  - Valid PDF text extraction
  - Valid DOCX text extraction (paragraphs + tables)
  - File type validation (unsupported extensions)
  - File size validation (oversized files)
  - Empty file rejection
  - Corrupted PDF handling
  - Corrupted DOCX handling
  - Metadata extraction (word count, page count, author)
"""

from __future__ import annotations

import io
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException, UploadFile

from app.config import Settings
from app.models.schemas import DocumentType
from app.services.document_parser import DocumentParser


# ── Helpers ────────────────────────────────────────────────────────────────────


def make_upload_file(
    content: bytes,
    filename: str,
    content_type: str = "application/octet-stream",
) -> UploadFile:
    """Create a mock UploadFile for testing."""
    mock_file = MagicMock(spec=UploadFile)
    mock_file.filename = filename
    mock_file.content_type = content_type
    mock_file.read = AsyncMock(return_value=content)
    return mock_file


# ── PDF Tests ──────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestPDFParsing:
    """Tests for PDF document parsing."""

    @pytest.mark.asyncio
    async def test_valid_pdf_extracts_text(
        self, test_settings: Settings, sample_pdf_bytes: bytes
    ) -> None:
        """PDF with valid text content should be parsed successfully."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(sample_pdf_bytes, "report.pdf", "application/pdf")

        parsed = await parser.parse(upload)

        assert parsed.text.strip()
        assert "Revenue" in parsed.text or "financial" in parsed.text.lower()
        assert parsed.metadata.filename == "report.pdf"
        assert parsed.metadata.document_type == DocumentType.PDF
        assert parsed.metadata.word_count > 0
        assert parsed.metadata.character_count > 0
        assert parsed.metadata.file_size_bytes == len(sample_pdf_bytes)

    @pytest.mark.asyncio
    async def test_valid_pdf_page_count(
        self, test_settings: Settings, sample_pdf_bytes: bytes
    ) -> None:
        """PDF page count should be extracted correctly."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(sample_pdf_bytes, "report.pdf", "application/pdf")

        parsed = await parser.parse(upload)

        assert parsed.metadata.page_count >= 1

    @pytest.mark.asyncio
    async def test_corrupted_pdf_raises_422(
        self, test_settings: Settings, corrupted_pdf_bytes: bytes
    ) -> None:
        """Corrupted PDF should raise 422 Unprocessable Entity."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(corrupted_pdf_bytes, "corrupt.pdf", "application/pdf")

        with pytest.raises(HTTPException) as exc_info:
            await parser.parse(upload)

        assert exc_info.value.status_code == 422
        assert exc_info.value.detail["code"] == "PDF_PARSE_ERROR"

    @pytest.mark.asyncio
    async def test_empty_pdf_pages_returns_empty_text_error(
        self, test_settings: Settings, empty_pdf_bytes: bytes
    ) -> None:
        """PDF with no text (image-only) should raise validation error."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(empty_pdf_bytes, "empty.pdf", "application/pdf")

        with pytest.raises(Exception):
            # ParsedDocument validator will reject empty text
            await parser.parse(upload)


# ── DOCX Tests ─────────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestDOCXParsing:
    """Tests for DOCX document parsing."""

    @pytest.mark.asyncio
    async def test_valid_docx_extracts_text(
        self, test_settings: Settings, sample_docx_bytes: bytes
    ) -> None:
        """DOCX with valid content should be parsed successfully."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(
            sample_docx_bytes,
            "status.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

        parsed = await parser.parse(upload)

        assert parsed.text.strip()
        assert "Project" in parsed.text or "report" in parsed.text.lower()
        assert parsed.metadata.filename == "status.docx"
        assert parsed.metadata.document_type == DocumentType.DOCX
        assert parsed.metadata.word_count > 0

    @pytest.mark.asyncio
    async def test_docx_extracts_headings(
        self, test_settings: Settings, sample_docx_bytes: bytes
    ) -> None:
        """Heading text should be included in DOCX extraction."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(sample_docx_bytes, "status.docx")

        parsed = await parser.parse(upload)

        assert "Project Status Report" in parsed.text

    @pytest.mark.asyncio
    async def test_docx_with_table_extracts_table_content(
        self, test_settings: Settings
    ) -> None:
        """Tables in DOCX should have their text extracted."""
        import io

        from docx import Document

        doc = Document()
        doc.add_heading("Report with Table", level=1)
        table = doc.add_table(rows=2, cols=3)
        table.rows[0].cells[0].text = "Department"
        table.rows[0].cells[1].text = "Budget"
        table.rows[0].cells[2].text = "Spent"
        table.rows[1].cells[0].text = "Engineering"
        table.rows[1].cells[1].text = "$500,000"
        table.rows[1].cells[2].text = "$420,000"

        buf = io.BytesIO()
        doc.save(buf)
        docx_bytes = buf.getvalue()

        parser = DocumentParser(test_settings)
        upload = make_upload_file(docx_bytes, "table_report.docx")

        parsed = await parser.parse(upload)

        assert "Department" in parsed.text or "Engineering" in parsed.text

    @pytest.mark.asyncio
    async def test_corrupted_docx_raises_422(self, test_settings: Settings) -> None:
        """Corrupted DOCX bytes should raise 422."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(b"Not a valid DOCX file content", "corrupt.docx")

        with pytest.raises(HTTPException) as exc_info:
            await parser.parse(upload)

        assert exc_info.value.status_code == 422
        assert "DOCX_PARSE_ERROR" in exc_info.value.detail["code"]


# ── File Validation Tests ──────────────────────────────────────────────────────


@pytest.mark.unit
class TestFileValidation:
    """Tests for file type and size validation."""

    @pytest.mark.asyncio
    async def test_unsupported_extension_raises_400(self, test_settings: Settings) -> None:
        """Files with unsupported extensions should be rejected with 400."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(b"some content", "document.txt", "text/plain")

        with pytest.raises(HTTPException) as exc_info:
            await parser.parse(upload)

        assert exc_info.value.status_code == 400
        assert exc_info.value.detail["code"] == "INVALID_FILE_TYPE"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("extension", [".xlsx", ".pptx", ".csv", ".jpg", ".png", ".zip"])
    async def test_various_unsupported_extensions(
        self, test_settings: Settings, extension: str
    ) -> None:
        """Various unsupported file types should all be rejected."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(b"content", f"file{extension}")

        with pytest.raises(HTTPException) as exc_info:
            await parser.parse(upload)

        assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_empty_file_raises_400(self, test_settings: Settings) -> None:
        """Zero-byte files should be rejected with 400."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(b"", "empty.pdf", "application/pdf")

        with pytest.raises(HTTPException) as exc_info:
            await parser.parse(upload)

        assert exc_info.value.status_code == 400
        assert exc_info.value.detail["code"] == "EMPTY_FILE"

    @pytest.mark.asyncio
    async def test_oversized_file_raises_413(
        self, test_settings: Settings, oversized_content: bytes
    ) -> None:
        """Files exceeding max size should be rejected with 413."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(oversized_content, "huge.pdf", "application/pdf")

        with pytest.raises(HTTPException) as exc_info:
            await parser.parse(upload)

        assert exc_info.value.status_code == 413
        assert exc_info.value.detail["code"] == "FILE_TOO_LARGE"

    @pytest.mark.asyncio
    async def test_unknown_content_type_warns_but_proceeds(
        self, test_settings: Settings, sample_pdf_bytes: bytes
    ) -> None:
        """Unexpected MIME type should log warning but not block valid file."""
        parser = DocumentParser(test_settings)
        # Browser might send wrong MIME type — still process by extension
        upload = make_upload_file(
            sample_pdf_bytes, "report.pdf", "application/octet-stream"
        )

        # Should not raise — extension takes precedence
        parsed = await parser.parse(upload)
        assert parsed.metadata.document_type == DocumentType.PDF


# ── Metadata Tests ─────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestMetadataExtraction:
    """Tests for document metadata extraction."""

    @pytest.mark.asyncio
    async def test_word_count_accuracy(
        self, test_settings: Settings, sample_pdf_bytes: bytes
    ) -> None:
        """Word count should be a positive integer."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(sample_pdf_bytes, "report.pdf")

        parsed = await parser.parse(upload)

        # Rough sanity check: our sample PDF has ~100+ words
        assert parsed.metadata.word_count >= 50

    @pytest.mark.asyncio
    async def test_file_size_bytes_accuracy(
        self, test_settings: Settings, sample_pdf_bytes: bytes
    ) -> None:
        """File size in bytes should match the actual content length."""
        parser = DocumentParser(test_settings)
        upload = make_upload_file(sample_pdf_bytes, "report.pdf")

        parsed = await parser.parse(upload)

        assert parsed.metadata.file_size_bytes == len(sample_pdf_bytes)
