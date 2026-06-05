"""
pytest configuration and shared fixtures.

Provides:
  - Async test client (httpx.AsyncClient wrapping the FastAPI app)
  - Mock Settings with test-safe values
  - Sample PDF and DOCX bytes for upload tests
  - Mocked Azure OpenAI client
"""

from __future__ import annotations

import io
import os
from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch

# ── Set test environment variables BEFORE any app imports ─────────────────────
# This ensures pydantic-settings reads them when Settings() is instantiated.
os.environ.setdefault("API_KEY", "test-api-key-12345")
os.environ.setdefault("AZURE_OPENAI_ENDPOINT", "https://test-openai.openai.azure.com/")
os.environ.setdefault("AZURE_OPENAI_API_KEY", "test-key")
os.environ.setdefault("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")
os.environ.setdefault("MAX_FILE_SIZE_MB", "10")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "100")
os.environ.setdefault("CHUNK_SIZE_TOKENS", "2000")
os.environ.setdefault("CHUNK_OVERLAP_TOKENS", "50")
os.environ.setdefault("APP_ENV", "development")

import fitz  # noqa: E402  (must come after env vars are set)
import pytest
import pytest_asyncio
from docx import Document as DocxDocument
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.config import Settings, get_settings


# ── Test Settings Fixture ──────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    """Return test-safe Settings read from the env vars set above."""
    get_settings.cache_clear()
    return get_settings()


# ── FastAPI Test App ───────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def test_app(test_settings: Settings) -> FastAPI:
    """Create a FastAPI test instance with injected test settings."""
    from app.config import get_settings
    from app.main import create_app

    # Override the settings dependency with test settings
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    return app


@pytest_asyncio.fixture
async def client(test_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Async HTTP test client for the FastAPI application."""
    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as ac:
        yield ac


@pytest.fixture
def auth_headers() -> dict[str, str]:
    """Valid authentication headers for API requests."""
    return {"X-API-Key": "test-api-key-12345"}


# ── Sample Document Fixtures ───────────────────────────────────────────────────


@pytest.fixture(scope="session")
def sample_pdf_bytes() -> bytes:
    """Generate a minimal valid PDF with text content using PyMuPDF."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4 size
    page.insert_text(
        (72, 100),
        (
            "Quarterly Financial Report - Q1 2024\n\n"
            "Executive Summary\n"
            "This report presents the financial performance for Q1 2024. "
            "Revenue increased by 15% year-over-year to $4.2 million. "
            "Operating expenses decreased by 8% due to efficiency improvements.\n\n"
            "Key Highlights\n"
            "- Total Revenue: $4.2 million (+15% YoY)\n"
            "- Net Profit: $850,000 (+22% YoY)\n"
            "- Customer Growth: 1,200 new customers\n"
            "- Market Share: Increased from 12% to 14%\n\n"
            "Conclusion\n"
            "The company is on track to meet annual targets. "
            "Q2 outlook remains positive with projected 12% growth."
        ),
        fontsize=12,
        fontname="helv",
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture(scope="session")
def sample_docx_bytes() -> bytes:
    """Generate a minimal valid DOCX with text content using python-docx."""
    doc = DocxDocument()
    doc.add_heading("Project Status Report - March 2024", level=1)
    doc.add_paragraph(
        "This report summarizes the current status of Project Alpha, "
        "including progress made, challenges encountered, and next steps."
    )
    doc.add_heading("Progress Update", level=2)
    doc.add_paragraph(
        "The development team has completed 75% of the planned features. "
        "All core functionality is implemented and undergoing testing."
    )
    doc.add_heading("Challenges", level=2)
    doc.add_paragraph(
        "Integration with the third-party payment system has caused delays. "
        "The team is working closely with the vendor to resolve compatibility issues."
    )
    doc.add_heading("Next Steps", level=2)
    doc.add_paragraph(
        "Complete remaining 25% of features by end of month. "
        "Begin user acceptance testing in week 3. "
        "Target production deployment on April 15, 2024."
    )
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


@pytest.fixture(scope="session")
def empty_pdf_bytes() -> bytes:
    """Generate a PDF with no text content (image-only)."""
    doc = fitz.open()
    doc.new_page(width=595, height=842)  # Empty page
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture(scope="session")
def oversized_content() -> bytes:
    """Generate bytes exceeding the max file size limit (>10MB for tests)."""
    return b"A" * (11 * 1024 * 1024)  # 11MB


@pytest.fixture(scope="session")
def corrupted_pdf_bytes() -> bytes:
    """Return bytes that look like a PDF header but are corrupt."""
    return b"%PDF-1.4\n% Corrupt document - no valid content"


# ── Mock Azure OpenAI ──────────────────────────────────────────────────────────


@pytest.fixture
def mock_openai_response() -> MagicMock:
    """Mock a successful Azure OpenAI chat completion response."""
    mock_choice = MagicMock()
    mock_choice.message.content = (
        "This document presents the Q1 2024 financial results showing strong growth. "
        "Revenue increased 15% to $4.2 million while net profit grew 22% to $850,000. "
        "The company is on track to meet its annual targets with positive Q2 outlook."
    )

    mock_usage = MagicMock()
    mock_usage.prompt_tokens = 350
    mock_usage.completion_tokens = 65

    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_response.usage = mock_usage

    return mock_response


@pytest.fixture
def mock_openai_client(mock_openai_response: MagicMock) -> MagicMock:
    """Mock the AsyncAzureOpenAI client's chat.completions.create method."""
    with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
        mock_instance = MagicMock()
        mock_instance.chat.completions.create = AsyncMock(return_value=mock_openai_response)
        mock_cls.return_value = mock_instance
        yield mock_instance
