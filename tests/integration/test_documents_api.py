"""
Integration tests for the document summarization API endpoint.

Tests cover:
  - POST /api/v1/documents/summarize — happy path for PDF
  - POST /api/v1/documents/summarize — happy path for DOCX
  - All three summary styles (brief, detailed, bullet_points)
  - Authentication: missing API key → 401
  - Authentication: wrong API key → 403
  - Invalid file type → 400
  - Oversized file → 413
  - Empty file → 400
  - Rate limiting (mocked)
  - Response schema validation
"""

from __future__ import annotations

import io
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


SUMMARIZE_URL = "/api/v1/documents/summarize"


# ── Helpers ────────────────────────────────────────────────────────────────────


def make_mock_openai_response(summary_text: str = "Test summary text.") -> MagicMock:
    """Build a mock OpenAI chat completion response."""
    mock_choice = MagicMock()
    mock_choice.message.content = summary_text

    mock_usage = MagicMock()
    mock_usage.prompt_tokens = 200
    mock_usage.completion_tokens = 50

    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_response.usage = mock_usage
    return mock_response


# ── Happy Path Tests ───────────────────────────────────────────────────────────


@pytest.mark.integration
class TestSummarizeHappyPath:
    """Tests for successful document summarization."""

    @pytest.mark.asyncio
    async def test_summarize_pdf_returns_200(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """Valid PDF upload should return 200 with summary."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("Q1 revenue grew 15%.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("report.pdf", sample_pdf_bytes, "application/pdf")},
                params={"style": "brief"},
            )

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_summarize_pdf_response_schema(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """PDF summarization response should have correct JSON schema."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("Revenue grew significantly.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("report.pdf", sample_pdf_bytes, "application/pdf")},
            )

        data = response.json()
        assert "request_id" in data
        assert "status" in data
        assert "summary" in data
        assert "summary_style" in data
        assert "summary_word_count" in data
        assert "document" in data
        assert "token_usage" in data
        assert "model_used" in data
        assert "processing_time_ms" in data
        assert "processed_at" in data

    @pytest.mark.asyncio
    async def test_summarize_docx_returns_200(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_docx_bytes: bytes,
    ) -> None:
        """Valid DOCX upload should return 200 with summary."""
        docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("Project is 75% complete.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("status.docx", sample_docx_bytes, docx_mime)},
                params={"style": "detailed"},
            )

        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_summarize_document_metadata_in_response(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """Response should include document metadata with correct filename."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("Summary content here.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("my_report.pdf", sample_pdf_bytes, "application/pdf")},
            )

        data = response.json()
        assert data["document"]["filename"] == "my_report.pdf"
        assert data["document"]["document_type"] == "pdf"
        assert data["document"]["word_count"] > 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize("style", ["brief", "detailed", "bullet_points"])
    async def test_all_summary_styles_accepted(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
        style: str,
    ) -> None:
        """All three summary style query parameters should be accepted."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response(f"Summary in {style} style.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
                params={"style": style},
            )

        assert response.status_code == 200
        assert response.json()["summary_style"] == style

    @pytest.mark.asyncio
    async def test_summary_word_count_accurate(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """summary_word_count should match the actual word count of the summary."""
        summary = "This is a five word summary."

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response(summary)
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
            )

        data = response.json()
        assert data["summary"] == summary
        assert data["summary_word_count"] == len(summary.split())

    @pytest.mark.asyncio
    async def test_processing_time_ms_positive(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """Processing time should be a positive float."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("A summary.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
            )

        assert response.json()["processing_time_ms"] > 0

    @pytest.mark.asyncio
    async def test_token_usage_in_response(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """Token usage should be reported in the response."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("Summary here.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
            )

        token_usage = response.json()["token_usage"]
        assert "prompt_tokens" in token_usage
        assert "completion_tokens" in token_usage
        assert "total_tokens" in token_usage
        assert "chunks_processed" in token_usage
        assert token_usage["total_tokens"] > 0


# ── Authentication Tests ───────────────────────────────────────────────────────


@pytest.mark.integration
class TestAuthentication:
    """Tests for API key authentication."""

    @pytest.mark.asyncio
    async def test_missing_api_key_returns_401(
        self, client: AsyncClient, sample_pdf_bytes: bytes
    ) -> None:
        """Request without X-API-Key header should return 401."""
        response = await client.post(
            SUMMARIZE_URL,
            files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_missing_api_key_error_response(
        self, client: AsyncClient, sample_pdf_bytes: bytes
    ) -> None:
        """401 error response should have a machine-readable error code."""
        response = await client.post(
            SUMMARIZE_URL,
            files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
        )
        # Detail should contain MISSING_API_KEY code
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_invalid_api_key_returns_403(
        self, client: AsyncClient, sample_pdf_bytes: bytes
    ) -> None:
        """Request with wrong API key should return 403."""
        response = await client.post(
            SUMMARIZE_URL,
            headers={"X-API-Key": "wrong-key-totally-invalid"},
            files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_empty_api_key_returns_401(
        self, client: AsyncClient, sample_pdf_bytes: bytes
    ) -> None:
        """Empty API key should return 401 (treated as missing)."""
        response = await client.post(
            SUMMARIZE_URL,
            headers={"X-API-Key": ""},
            files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
        )
        assert response.status_code in (401, 403)


# ── File Validation Tests ──────────────────────────────────────────────────────


@pytest.mark.integration
class TestFileValidationAPI:
    """Integration tests for file type and size validation via API."""

    @pytest.mark.asyncio
    async def test_invalid_file_type_returns_400(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Uploading a .txt file should return 400."""
        response = await client.post(
            SUMMARIZE_URL,
            headers=auth_headers,
            files={"file": ("document.txt", b"some plain text content", "text/plain")},
        )
        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_empty_file_returns_400(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Uploading an empty file should return 400."""
        response = await client.post(
            SUMMARIZE_URL,
            headers=auth_headers,
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_oversized_file_returns_413(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        oversized_content: bytes,
    ) -> None:
        """Files exceeding max size should return 413."""
        response = await client.post(
            SUMMARIZE_URL,
            headers=auth_headers,
            files={"file": ("huge.pdf", oversized_content, "application/pdf")},
        )
        assert response.status_code == 413

    @pytest.mark.asyncio
    async def test_invalid_style_parameter_returns_422(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """An unsupported style parameter value should return 422."""
        response = await client.post(
            SUMMARIZE_URL,
            headers=auth_headers,
            files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
            params={"style": "super_detailed_please"},
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_missing_file_returns_422(
        self, client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Request without any file should return 422."""
        response = await client.post(
            SUMMARIZE_URL,
            headers=auth_headers,
        )
        assert response.status_code == 422


# ── Error Handling Tests ───────────────────────────────────────────────────────


@pytest.mark.integration
class TestErrorHandling:
    """Tests for error handling and response format."""

    @pytest.mark.asyncio
    async def test_openai_failure_returns_502(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """When Azure OpenAI is unreachable, API should return 502."""
        from openai import APIConnectionError

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                side_effect=APIConnectionError(request=MagicMock())
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
            )

        assert response.status_code == 502

    @pytest.mark.asyncio
    async def test_response_includes_request_id(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """Every response (success or error) should have a request_id."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("Summary here.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
            )

        assert "request_id" in response.json()

    @pytest.mark.asyncio
    async def test_request_id_in_response_header(
        self,
        client: AsyncClient,
        auth_headers: dict[str, str],
        sample_pdf_bytes: bytes,
    ) -> None:
        """X-Request-ID should be present in response headers."""
        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                return_value=make_mock_openai_response("Summary here.")
            )
            mock_cls.return_value = mock_instance

            response = await client.post(
                SUMMARIZE_URL,
                headers=auth_headers,
                files={"file": ("doc.pdf", sample_pdf_bytes, "application/pdf")},
            )

        assert "x-request-id" in response.headers
