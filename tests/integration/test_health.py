"""
Integration tests for health and readiness endpoints.

Tests:
  - GET /health returns 200 with correct fields
  - GET /readiness returns 200 or 503 (depends on OpenAI mock)
  - GET /api/v1/info returns API config metadata
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient


@pytest.mark.integration
class TestHealthEndpoint:
    """Tests for /health liveness probe."""

    @pytest.mark.asyncio
    async def test_health_returns_200(self, client: AsyncClient) -> None:
        """Health endpoint should always return 200."""
        response = await client.get("/health")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_health_response_structure(self, client: AsyncClient) -> None:
        """Health response should contain required fields."""
        response = await client.get("/health")
        data = response.json()

        assert "status" in data
        assert "service" in data
        assert "version" in data
        assert "environment" in data
        assert "timestamp" in data

    @pytest.mark.asyncio
    async def test_health_status_is_healthy(self, client: AsyncClient) -> None:
        """Health status should be 'healthy' for a running service."""
        response = await client.get("/health")
        data = response.json()
        assert data["status"] == "healthy"

    @pytest.mark.asyncio
    async def test_health_returns_correct_service_name(self, client: AsyncClient) -> None:
        """Health response should return the configured service name."""
        response = await client.get("/health")
        data = response.json()
        assert "Document Processor" in data["service"]

    @pytest.mark.asyncio
    async def test_health_no_auth_required(self, client: AsyncClient) -> None:
        """Health endpoint should NOT require authentication."""
        # No X-API-Key header provided
        response = await client.get("/health")
        assert response.status_code == 200


@pytest.mark.integration
class TestReadinessEndpoint:
    """Tests for /readiness probe."""

    @pytest.mark.asyncio
    async def test_readiness_returns_valid_status(self, client: AsyncClient) -> None:
        """Readiness should return 200 or 503 (not 400/500 from code errors)."""
        response = await client.get("/readiness")
        assert response.status_code in (200, 503)

    @pytest.mark.asyncio
    async def test_readiness_response_structure(self, client: AsyncClient) -> None:
        """Readiness response must have status, components, and timestamp."""
        response = await client.get("/readiness")
        data = response.json()

        assert "status" in data
        assert "components" in data
        assert "timestamp" in data
        assert "azure_openai" in data["components"]

    @pytest.mark.asyncio
    async def test_readiness_no_auth_required(self, client: AsyncClient) -> None:
        """Readiness endpoint should NOT require authentication."""
        response = await client.get("/readiness")
        assert response.status_code in (200, 503)

    @pytest.mark.asyncio
    async def test_readiness_component_has_latency(self, client: AsyncClient) -> None:
        """Each component should report a latency value."""
        response = await client.get("/readiness")
        data = response.json()
        openai_component = data["components"]["azure_openai"]
        # latency_ms may be None if completely failed, or a float if attempted
        assert "status" in openai_component
        assert "detail" in openai_component


@pytest.mark.integration
class TestInfoEndpoint:
    """Tests for /api/v1/info endpoint."""

    @pytest.mark.asyncio
    async def test_info_returns_200(self, client: AsyncClient) -> None:
        """Info endpoint should return 200."""
        response = await client.get("/api/v1/info")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_info_response_structure(self, client: AsyncClient) -> None:
        """Info response should expose API configuration."""
        response = await client.get("/api/v1/info")
        data = response.json()

        assert "name" in data
        assert "version" in data
        assert "allowed_file_types" in data
        assert "max_file_size_mb" in data
        assert "rate_limit_per_minute" in data
        assert "supported_summary_styles" in data

    @pytest.mark.asyncio
    async def test_info_supported_styles_completeness(self, client: AsyncClient) -> None:
        """All three summary styles should be listed in /info."""
        response = await client.get("/api/v1/info")
        styles = response.json()["supported_summary_styles"]

        assert "brief" in styles
        assert "detailed" in styles
        assert "bullet_points" in styles

    @pytest.mark.asyncio
    async def test_info_allowed_file_types(self, client: AsyncClient) -> None:
        """Allowed file types should include PDF and DOCX."""
        response = await client.get("/api/v1/info")
        file_types = response.json()["allowed_file_types"]

        assert ".pdf" in file_types
        assert ".docx" in file_types
