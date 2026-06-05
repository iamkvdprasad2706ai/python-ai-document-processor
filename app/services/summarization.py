"""
Azure OpenAI Summarization Service.

Implements document summarization using Azure OpenAI with:
  - Map-Reduce strategy for large documents exceeding token limits
  - Three summary styles: brief, detailed, bullet_points
  - Token-accurate chunking via tiktoken
  - Exponential backoff retry logic via tenacity
  - Full token usage tracking for cost monitoring
"""

from __future__ import annotations

import asyncio
import textwrap
import time
from dataclasses import dataclass

import structlog
import tiktoken
from openai import AsyncAzureOpenAI, APIConnectionError, APITimeoutError, RateLimitError
from tenacity import (
    AsyncRetrying,
    before_sleep_log,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import Settings
from app.models.schemas import ParsedDocument, SummaryStyle, TokenUsage

logger = structlog.get_logger(__name__)

# ── Prompt Templates ───────────────────────────────────────────────────────────

STYLE_PROMPTS: dict[SummaryStyle, str] = {
    SummaryStyle.BRIEF: textwrap.dedent("""\
        You are an expert document analyst. Summarize the following document text in 1-3 concise paragraphs.
        Focus on the most important points, key findings, and main conclusions.
        Write in a clear, professional tone. Do not include unnecessary details or filler text.
        
        Document text:
        {text}
        
        Concise summary:"""),
    SummaryStyle.DETAILED: textwrap.dedent("""\
        You are an expert document analyst. Provide a comprehensive, structured summary of the following document.
        
        Structure your response with these sections (use markdown headings):
        ## Overview
        Brief description of the document's purpose and scope.
        
        ## Key Points
        The most important information, findings, or arguments presented.
        
        ## Details
        Important supporting details, data, and context.
        
        ## Conclusions
        Main conclusions, recommendations, or next steps (if present).
        
        Document text:
        {text}
        
        Detailed structured summary:"""),
    SummaryStyle.BULLET_POINTS: textwrap.dedent("""\
        You are an expert document analyst. Extract and summarize the key information from the following document.
        
        Format your response as a bulleted list with clear, actionable points.
        - Group related points together
        - Use sub-bullets for important details
        - Keep each point concise but informative
        - Include at least 5-10 bullet points
        
        Document text:
        {text}
        
        Key points:"""),
}

CHUNK_COMBINE_PROMPT: dict[SummaryStyle, str] = {
    SummaryStyle.BRIEF: textwrap.dedent("""\
        You are an expert document analyst. The following are partial summaries of different sections of a large document.
        Combine them into a single, coherent {style} summary in 1-3 paragraphs.
        
        Partial summaries:
        {text}
        
        Final combined summary:"""),
    SummaryStyle.DETAILED: textwrap.dedent("""\
        You are an expert document analyst. The following are partial summaries of different sections of a large document.
        Combine them into a single comprehensive, structured summary with markdown headings (Overview, Key Points, Details, Conclusions).
        
        Partial summaries:
        {text}
        
        Final comprehensive summary:"""),
    SummaryStyle.BULLET_POINTS: textwrap.dedent("""\
        You are an expert document analyst. The following are partial bullet-point summaries of different sections of a large document.
        Merge and deduplicate them into a single unified bullet-point list (5-15 points).
        
        Partial summaries:
        {text}
        
        Unified bullet points:"""),
}


# ── Internal data classes ──────────────────────────────────────────────────────


@dataclass
class SummaryResult:
    """Result from the summarization pipeline."""

    summary: str
    token_usage: TokenUsage
    model_used: str


@dataclass
class _ChunkResult:
    """Result from summarizing a single chunk."""

    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


# ── Summarization Service ──────────────────────────────────────────────────────


class SummarizationService:
    """
    Azure OpenAI-powered document summarization service.

    Automatically applies map-reduce for documents exceeding the
    configured token threshold, otherwise summarizes in a single call.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = AsyncAzureOpenAI(
            azure_endpoint=settings.openai_endpoint_str,
            api_key=settings.azure_openai_api_key,
            api_version=settings.azure_openai_api_version,
        )
        # Load the encoding for the deployment model (cl100k_base covers GPT-4/3.5)
        try:
            self._encoding = tiktoken.encoding_for_model("gpt-4o")
        except KeyError:
            self._encoding = tiktoken.get_encoding("cl100k_base")

    async def summarize(
        self,
        parsed_doc: ParsedDocument,
        style: SummaryStyle = SummaryStyle.BRIEF,
    ) -> SummaryResult:
        """
        Summarize the document text using the specified style.

        Automatically switches between single-call and map-reduce
        based on the document's token count.

        Args:
            parsed_doc: ParsedDocument with extracted text.
            style: Desired summary style.

        Returns:
            SummaryResult with summary text and token usage.
        """
        token_count = self._count_tokens(parsed_doc.text)
        logger.info(
            "summarization_started",
            filename=parsed_doc.metadata.filename,
            style=style,
            token_count=token_count,
            strategy="single" if token_count <= self._settings.chunk_size_tokens else "map_reduce",
        )

        start = time.monotonic()

        if token_count <= self._settings.chunk_size_tokens:
            result = await self._summarize_single(parsed_doc.text, style)
        else:
            result = await self._summarize_map_reduce(parsed_doc.text, style)

        elapsed = (time.monotonic() - start) * 1000
        logger.info(
            "summarization_completed",
            filename=parsed_doc.metadata.filename,
            style=style,
            total_tokens=result.token_usage.total_tokens,
            duration_ms=round(elapsed, 2),
        )

        return result

    # ── Single-call Summarization ──────────────────────────────────────────

    async def _summarize_single(self, text: str, style: SummaryStyle) -> SummaryResult:
        """Summarize text in a single API call (for short documents)."""
        prompt = STYLE_PROMPTS[style].format(text=text)
        chunk_result = await self._call_openai(prompt)

        return SummaryResult(
            summary=chunk_result.text,
            token_usage=TokenUsage(
                prompt_tokens=chunk_result.prompt_tokens,
                completion_tokens=chunk_result.completion_tokens,
                total_tokens=chunk_result.prompt_tokens + chunk_result.completion_tokens,
                chunks_processed=1,
            ),
            model_used=self._settings.azure_openai_deployment_name,
        )

    # ── Map-Reduce Summarization ───────────────────────────────────────────

    async def _summarize_map_reduce(self, text: str, style: SummaryStyle) -> SummaryResult:
        """
        Map-Reduce summarization for long documents.

        Phase 1 (Map): Summarize each chunk independently in parallel.
        Phase 2 (Reduce): Combine chunk summaries into a final summary.
        """
        chunks = self._split_into_chunks(text)
        logger.info("map_reduce_chunking", num_chunks=len(chunks))

        # ── Phase 1: Map — summarize chunks in parallel ────────────────
        map_tasks = [self._summarize_chunk(chunk, style) for chunk in chunks]
        chunk_results: list[_ChunkResult] = await asyncio.gather(*map_tasks)

        total_prompt_tokens = sum(r.prompt_tokens for r in chunk_results)
        total_completion_tokens = sum(r.completion_tokens for r in chunk_results)

        # ── Phase 2: Reduce — combine chunk summaries ──────────────────
        combined_text = "\n\n---\n\n".join(
            f"Section {i+1}:\n{r.text}" for i, r in enumerate(chunk_results)
        )
        combine_prompt = CHUNK_COMBINE_PROMPT[style].format(
            text=combined_text, style=style.value
        )
        final_result = await self._call_openai(combine_prompt)

        return SummaryResult(
            summary=final_result.text,
            token_usage=TokenUsage(
                prompt_tokens=total_prompt_tokens + final_result.prompt_tokens,
                completion_tokens=total_completion_tokens + final_result.completion_tokens,
                total_tokens=(
                    total_prompt_tokens
                    + total_completion_tokens
                    + final_result.prompt_tokens
                    + final_result.completion_tokens
                ),
                chunks_processed=len(chunks),
            ),
            model_used=self._settings.azure_openai_deployment_name,
        )

    async def _summarize_chunk(self, chunk: str, style: SummaryStyle) -> _ChunkResult:
        """Summarize a single text chunk."""
        prompt = STYLE_PROMPTS[style].format(text=chunk)
        return await self._call_openai(prompt)

    # ── OpenAI API Call with Retry ─────────────────────────────────────────

    async def _call_openai(self, prompt: str) -> _ChunkResult:
        """
        Call the Azure OpenAI chat completions API with retry logic.

        Retries on connection errors, timeouts, and rate limit (429) responses
        using exponential backoff (2s → 4s → 8s → 16s, max 4 attempts).
        """
        import logging as _logging
        from typing import Any

        retryable_exceptions = (APIConnectionError, APITimeoutError, RateLimitError)

        # Initialise before the loop so Python 3.13's stricter scoping rules
        # don't raise UnboundLocalError if the variable is referenced after
        # the async-for block exits normally.
        api_response: Any = None

        async for attempt in AsyncRetrying(
            retry=retry_if_exception_type(retryable_exceptions),
            stop=stop_after_attempt(4),
            wait=wait_exponential(multiplier=1, min=2, max=30),
            before_sleep=before_sleep_log(
                _logging.getLogger(__name__), _logging.WARNING
            ),
            reraise=True,
        ):
            with attempt:
                api_response = await self._client.chat.completions.create(
                    model=self._settings.azure_openai_deployment_name,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=self._settings.azure_openai_max_tokens,
                    temperature=self._settings.azure_openai_temperature,
                )

        assert api_response is not None, "OpenAI response was never set after retry loop"
        content = api_response.choices[0].message.content or ""
        usage = api_response.usage

        return _ChunkResult(
            text=content.strip(),
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
        )

    # ── Text Chunking ──────────────────────────────────────────────────────

    def _split_into_chunks(self, text: str) -> list[str]:
        """
        Split text into token-bounded chunks with overlap.

        Uses tiktoken for accurate token counting to prevent exceeding
        the model's context window.
        """
        chunk_size = self._settings.chunk_size_tokens
        overlap = self._settings.chunk_overlap_tokens
        tokens = self._encoding.encode(text)

        chunks: list[str] = []
        start = 0

        while start < len(tokens):
            end = min(start + chunk_size, len(tokens))
            chunk_tokens = tokens[start:end]
            chunks.append(self._encoding.decode(chunk_tokens))
            if end == len(tokens):
                break
            start = end - overlap  # slide with overlap

        return chunks

    def _count_tokens(self, text: str) -> int:
        """Count the number of tokens in the given text."""
        return len(self._encoding.encode(text))
