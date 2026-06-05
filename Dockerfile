# =============================================================================
# Python AI Document Processor — Multi-Stage Dockerfile
# =============================================================================
# Stage 1: Builder — installs Python dependencies and pre-compiles wheels
# Stage 2: Runtime — minimal, secure image with non-root user
# =============================================================================

# ── Stage 1: Builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

# Prevent Python from writing .pyc files and enable stdout logs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Install system build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy only requirements first — leverages Docker layer caching
COPY requirements.txt .

# Build wheels for all dependencies (compiled offline for runtime stage)
RUN pip wheel --no-deps --wheel-dir /wheels -r requirements.txt


# ── Stage 2: Runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# Security hardening labels
LABEL maintainer="AI Document Processor Team" \
      org.opencontainers.image.title="Python AI Document Processor" \
      org.opencontainers.image.description="Production-ready FastAPI document summarization service" \
      org.opencontainers.image.version="1.0.0"

# Environment
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PORT=8000

# Install minimal runtime system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    # Required by PyMuPDF for PDF rendering
    libmupdf-dev \
    # Required for health checks in container
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Create non-root user for security (principle of least privilege)
RUN groupadd --gid 1001 appgroup && \
    useradd --uid 1001 --gid appgroup --no-create-home --shell /bin/false appuser

WORKDIR /app

# Install pre-built wheels from builder stage (no recompilation needed)
COPY --from=builder /wheels /wheels
RUN pip install --no-index --find-links=/wheels /wheels/* && \
    rm -rf /wheels

# Copy application source code
COPY app/ ./app/

# Set proper ownership
RUN chown -R appuser:appgroup /app

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 8000

# Health check for container orchestrators
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Production server: Gunicorn manages Uvicorn workers for CPU-bound resilience
# - workers: Multiple processes for handling concurrent requests
# - worker-class: uvicorn.workers.UvicornWorker for async FastAPI support
# - timeout: 300s for large document processing
CMD ["gunicorn", "app.main:app", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "4", \
     "--worker-class", "uvicorn.workers.UvicornWorker", \
     "--timeout", "300", \
     "--keep-alive", "75", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "--log-level", "info", \
     "--preload"]
