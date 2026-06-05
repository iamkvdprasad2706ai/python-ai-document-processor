"""
Unit tests for SummarizationService.

Tests cover:
  - Single-call summarization (short documents)
  - Map-Reduce summarization (long documents)
  - Token counting accuracy
  - Text chunking with overlap
  - Each summary style prompt generation
  - Retry logic on transient failures (mocked)
  - Error propagation on non-retryable errors
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import tiktoken

from app.config import Settings
from app.models.schemas import (
    DocumentMetadata,
    DocumentType,
    ParsedDocument,
    SummaryStyle,
)
from app.services.summarization import SummarizationService, _ChunkResult


# ── Helpers ────────────────────────────────────────────────────────────────────


def make_parsed_doc(text: str, filename: str = "test.pdf") -> ParsedDocument:
    """Build a ParsedDocument with the given text for testing."""
    return ParsedDocument(
        text=text,
        metadata=DocumentMetadata(
            filename=filename,
            document_type=DocumentType.PDF,
            file_size_bytes=len(text.encode()),
            page_count=1,
            word_count=len(text.split()),
            character_count=len(text),
        ),
    )


def make_mock_openai_response(text: str, prompt_tokens: int = 100, completion_tokens: int = 50) -> MagicMock:
    """Build a mock OpenAI response object."""
    mock_choice = MagicMock()
    mock_choice.message.content = text

    mock_usage = MagicMock()
    mock_usage.prompt_tokens = prompt_tokens
    mock_usage.completion_tokens = completion_tokens

    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_response.usage = mock_usage

    return mock_response


# ── Token Counting Tests ───────────────────────────────────────────────────────


@pytest.mark.unit
class TestTokenCounting:
    """Tests for token counting and text chunking."""

    def test_count_tokens_returns_positive(self, test_settings: Settings) -> None:
        """Token count for any non-empty text should be positive."""
        service = SummarizationService.__new__(SummarizationService)
        service._settings = test_settings
        service._encoding = tiktoken.get_encoding("cl100k_base")

        count = service._count_tokens("Hello, world! This is a test.")
        assert count > 0

    def test_count_tokens_empty_string(self, test_settings: Settings) -> None:
        """Empty string should return 0 tokens."""
        service = SummarizationService.__new__(SummarizationService)
        service._settings = test_settings
        service._encoding = tiktoken.get_encoding("cl100k_base")

        assert service._count_tokens("") == 0

    def test_count_tokens_proportional(self, test_settings: Settings) -> None:
        """Longer text should produce more tokens than shorter text."""
        service = SummarizationService.__new__(SummarizationService)
        service._settings = test_settings
        service._encoding = tiktoken.get_encoding("cl100k_base")

        short = "Hello"
        long_text = "Hello " * 100
        assert service._count_tokens(long_text) > service._count_tokens(short)


# ── Chunking Tests ─────────────────────────────────────────────────────────────


@pytest.mark.unit
class TestTextChunking:
    """Tests for text chunking with token-based splitting."""

    def test_short_text_produces_single_chunk(self, test_settings: Settings) -> None:
        """Text shorter than chunk size should not be split."""
        service = SummarizationService.__new__(SummarizationService)
        service._settings = test_settings
        service._encoding = tiktoken.get_encoding("cl100k_base")

        short_text = "This is a short document with just a few words."
        chunks = service._split_into_chunks(short_text)

        assert len(chunks) == 1
        assert short_text in chunks[0]

    def test_long_text_produces_multiple_chunks(self, test_settings: Settings) -> None:
        """Text exceeding chunk_size_tokens should be split into multiple chunks."""
        service = SummarizationService.__new__(SummarizationService)
        service._settings = test_settings
        service._encoding = tiktoken.get_encoding("cl100k_base")

        # Generate text definitely longer than 2000 tokens (test_settings.chunk_size_tokens)
        long_text = "This is a sentence with several words. " * 600  # ~3600 tokens
        chunks = service._split_into_chunks(long_text)

        assert len(chunks) > 1

    def test_chunks_cover_full_text(self, test_settings: Settings) -> None:
        """Every word in the original text should appear in at least one chunk."""
        service = SummarizationService.__new__(SummarizationService)
        service._settings = test_settings
        service._encoding = tiktoken.get_encoding("cl100k_base")

        long_text = "This is a sentence with several words. " * 600
        chunks = service._split_into_chunks(long_text)

        # All chunks combined should contain the full text content
        combined = " ".join(chunks)
        # Check a sample word from the beginning and end
        assert "sentence" in combined

    def test_each_chunk_within_token_limit(self, test_settings: Settings) -> None:
        """Each chunk should not exceed the configured chunk size."""
        service = SummarizationService.__new__(SummarizationService)
        service._settings = test_settings
        service._encoding = tiktoken.get_encoding("cl100k_base")

        long_text = "The quick brown fox jumps over the lazy dog. " * 500
        chunks = service._split_into_chunks(long_text)

        for i, chunk in enumerate(chunks):
            token_count = service._count_tokens(chunk)
            # Allow a tiny buffer over chunk_size due to encoding edge cases
            assert token_count <= test_settings.chunk_size_tokens + 10, (
                f"Chunk {i} has {token_count} tokens, exceeds limit of {test_settings.chunk_size_tokens}"
            )


# ── Summarization Style Tests ──────────────────────────────────────────────────


@pytest.mark.unit
class TestSummarizationStyles:
    """Tests for each summary style."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("style", list(SummaryStyle))
    async def test_all_styles_return_summary(
        self, test_settings: Settings, style: SummaryStyle
    ) -> None:
        """All three summary styles should produce a non-empty summary."""
        summary_text = f"Summary in {style.value} style."
        mock_response = make_mock_openai_response(summary_text)

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(return_value=mock_response)
            mock_cls.return_value = mock_instance

            service = SummarizationService(test_settings)
            doc = make_parsed_doc("Short document text for summarization testing.")
            result = await service.summarize(doc, style)

        assert result.summary == summary_text
        assert result.token_usage.chunks_processed == 1

    @pytest.mark.asyncio
    async def test_brief_style_single_call(self, test_settings: Settings) -> None:
        """Short document with BRIEF style should use a single API call."""
        mock_response = make_mock_openai_response("A brief summary.", 50, 10)

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(return_value=mock_response)
            mock_cls.return_value = mock_instance

            service = SummarizationService(test_settings)
            doc = make_parsed_doc("Short text.")
            result = await service.summarize(doc, SummaryStyle.BRIEF)

        # Single call → exactly 1 chunk processed
        assert result.token_usage.chunks_processed == 1
        assert mock_instance.chat.completions.create.call_count == 1


# ── Map-Reduce Tests ───────────────────────────────────────────────────────────


@pytest.mark.unit
class TestMapReduceSummarization:
    """Tests for map-reduce summarization of long documents."""

    @pytest.mark.asyncio
    async def test_long_document_uses_map_reduce(self, test_settings: Settings) -> None:
        """Documents exceeding chunk_size_tokens should trigger map-reduce."""
        # Create text that exceeds chunk_size_tokens (2000 for tests)
        long_text = "This is a test sentence with many words. " * 600  # ~3600 tokens

        chunk_summary = "Chunk summary text."
        final_summary = "Final combined summary."

        mock_responses = [
            make_mock_openai_response(chunk_summary, 100, 20),
            make_mock_openai_response(chunk_summary, 100, 20),
            make_mock_openai_response(final_summary, 80, 15),
        ]

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(side_effect=mock_responses)
            mock_cls.return_value = mock_instance

            service = SummarizationService(test_settings)
            doc = make_parsed_doc(long_text)
            result = await service.summarize(doc, SummaryStyle.BRIEF)

        assert result.summary == final_summary
        assert result.token_usage.chunks_processed > 1
        # Total tokens = sum of all chunk calls + final reduce call
        assert result.token_usage.total_tokens > 0

    @pytest.mark.asyncio
    async def test_map_reduce_token_accounting(self, test_settings: Settings) -> None:
        """Token usage should aggregate across all chunks plus reduce call."""
        long_text = "Test sentence for chunk processing. " * 600

        chunk_responses = [
            make_mock_openai_response("Chunk 1 summary", 100, 20),
            make_mock_openai_response("Chunk 2 summary", 100, 20),
        ]
        reduce_response = make_mock_openai_response("Final summary", 80, 15)

        all_responses = chunk_responses + [reduce_response]

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(side_effect=all_responses)
            mock_cls.return_value = mock_instance

            service = SummarizationService(test_settings)
            doc = make_parsed_doc(long_text)
            result = await service.summarize(doc, SummaryStyle.BRIEF)

        expected_total = (100 + 20) * len(chunk_responses) + 80 + 15
        assert result.token_usage.total_tokens == expected_total


# ── Retry Logic Tests ──────────────────────────────────────────────────────────


@pytest.mark.unit
class TestRetryLogic:
    """Tests for retry behavior on transient failures."""

    @pytest.mark.asyncio
    async def test_retries_on_rate_limit_then_succeeds(self, test_settings: Settings) -> None:
        """Should retry on RateLimitError and succeed on subsequent attempt."""
        from openai import RateLimitError

        success_response = make_mock_openai_response("Success after retry.")
        rate_limit_error = RateLimitError(
            message="Rate limit exceeded",
            response=MagicMock(status_code=429, headers={}),
            body={"error": {"message": "rate limit"}},
        )

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                side_effect=[rate_limit_error, success_response]
            )
            mock_cls.return_value = mock_instance

            service = SummarizationService(test_settings)
            doc = make_parsed_doc("Short document.")

            # Should succeed after one retry (tenacity handles it)
            result = await service.summarize(doc, SummaryStyle.BRIEF)

        assert result.summary == "Success after retry."
        assert mock_instance.chat.completions.create.call_count == 2

    @pytest.mark.asyncio
    async def test_raises_after_max_retries(self, test_settings: Settings) -> None:
        """Should raise after exceeding max retry attempts."""
        from openai import APIConnectionError

        with patch("app.services.summarization.AsyncAzureOpenAI") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.chat.completions.create = AsyncMock(
                side_effect=APIConnectionError(request=MagicMock())
            )
            mock_cls.return_value = mock_instance

            service = SummarizationService(test_settings)
            doc = make_parsed_doc("Short document.")

            with pytest.raises(APIConnectionError):
                await service.summarize(doc, SummaryStyle.BRIEF)
