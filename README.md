# 🤖 Python AI Document Processor

[![CI/CD Pipeline](https://github.com/your-org/python-ai-document-processor/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/your-org/python-ai-document-processor/actions)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688.svg)](https://fastapi.tiangolo.com)
[![Azure](https://img.shields.io/badge/Azure-Container%20Apps-0078D4.svg)](https://azure.microsoft.com/en-us/products/container-apps)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

A **production-ready FastAPI service** that accepts PDF and Word documents, extracts their content, and generates AI-powered summaries using **Azure OpenAI (GPT-4o)**. Deployed on **Azure Container Apps** via Terraform.

---

## ✨ Features

| Feature | Details |
|---|---|
| 📄 **Document Formats** | PDF (PyMuPDF), Word DOCX (python-docx) |
| 🤖 **AI Summarization** | Azure OpenAI GPT-4o via map-reduce strategy |
| 📊 **Summary Styles** | `brief`, `detailed`, `bullet_points` |
| 🔐 **Authentication** | API key via `X-API-Key` header |
| ⚡ **Rate Limiting** | 10 requests/minute per IP (configurable) |
| 📈 **Observability** | Structured JSON logs + Azure App Insights |
| 🔁 **Resilience** | Exponential backoff retry on AI calls |
| 🐳 **Containerized** | Multi-stage Docker build, non-root user |
| 🏗️ **IaC** | Full Terraform for Azure infrastructure |
| ✅ **Tested** | Unit + integration tests (≥80% coverage) |

---

## 🚀 Quick Start

### Local Development

```bash
# 1. Clone the repository
git clone https://github.com/your-org/python-ai-document-processor
cd python-ai-document-processor

# 2. Create your environment config
cp .env.example .env
# Edit .env with your Azure OpenAI credentials

# 3. Install dependencies (in a virtual environment)
python -m venv .venv
source .venv/bin/activate  # macOS/Linux
pip install -r requirements-dev.txt

# 4. Run the development server
uvicorn app.main:app --reload

# 5. Open Swagger UI  ← starts here automatically
open http://localhost:8000/docs
```

> **Tip:** Visiting `http://localhost:8000/` redirects you to `/docs` automatically.

### Using Docker

```bash
# Local development with hot reload
docker-compose up --build

# Run tests in Docker
docker-compose -f docker-compose.test.yml up --build --abort-on-container-exit
```

---

## 📚 API Documentation & Swagger UI

The service exposes **three interactive documentation interfaces** out of the box — no extra setup required.

| Interface | URL | Description |
|-----------|-----|-------------|
| **Swagger UI** | `http://localhost:8000/docs` | Interactive try-it-out interface (recommended) |
| **ReDoc** | `http://localhost:8000/redoc` | Read-only, clean reference docs |
| **OpenAPI JSON** | `http://localhost:8000/openapi.json` | Raw OpenAPI 3.1 schema for tooling |

### Swagger UI Walkthrough

```
http://localhost:8000/docs
```

#### Step 1 — Authenticate

The Swagger UI has a pre-configured **🔒 Authorize** button (top-right corner):

1. Click **Authorize 🔒**
2. In the **`ApiKeyHeader`** field, enter your API key (e.g. `test-api-key-12345` for local dev)
3. Click **Authorize** → the padlock closes ✅
4. All subsequent "Try it out" requests will automatically include `X-API-Key: <your-key>`

> The API key is persisted in your browser session — you only need to enter it once per session
> (controlled by `persistAuthorization: true` in the Swagger UI config).

#### Step 2 — Try the Summarize Endpoint

1. Expand **Documents** → **POST /api/v1/documents/summarize**
2. Click **Try it out**
3. Upload a PDF or DOCX file using the file picker
4. (Optional) Set the `style` parameter: `brief`, `detailed`, or `bullet_points`
5. Click **Execute**
6. The response panel shows the full JSON with:
   - `summary` — the AI-generated text
   - `document` — metadata (filename, page count, word count)
   - `token_usage` — prompt + completion tokens used
   - `processing_time_ms` — end-to-end latency

#### Step 3 — Check Service Health

The **Health** section (no auth required) lets you verify connectivity:
- `GET /health` — liveness probe (always 200 if running)
- `GET /readiness` — readiness probe (checks Azure OpenAI reachability)
- `GET /api/v1/info` — API configuration: allowed file types, limits, styles

### Swagger UI Features Enabled

The following Swagger UI options are pre-configured:

| Option | Value | Effect |
|--------|-------|--------|
| `tryItOutEnabled` | `true` | All endpoints open in "Try it out" mode by default |
| `displayRequestDuration` | `true` | Shows response time after each request |
| `filter` | `true` | Search box to filter endpoints by name |
| `persistAuthorization` | `true` | API key persisted across browser refreshes |
| `syntaxHighlight.theme` | `monokai` | Dark syntax highlighting in response bodies |
| `docExpansion` | `list` | Endpoints shown collapsed; click to expand |
| `defaultModelsExpandDepth` | `2` | Schema models auto-expanded 2 levels |

### ReDoc — Clean Reference Docs

```
http://localhost:8000/redoc
```

ReDoc provides a clean, three-panel read-only reference:
- **Left panel** — endpoint navigation tree
- **Center panel** — full endpoint documentation with examples
- **Right panel** — request/response schemas

ReDoc is ideal for sharing API documentation with teams or embedding in wikis.

### OpenAPI JSON Schema

```bash
# Download the raw OpenAPI spec
curl http://localhost:8000/openapi.json | python3 -m json.tool

# Import into Postman, Insomnia, or any OpenAPI-compatible tool
```

The schema includes:
- **Security schemes** — `ApiKeyHeader` definition
- **Servers** — current server + Azure Container Apps production URL
- **Full response examples** — for every endpoint and status code

---

## 📡 API Reference

### `POST /api/v1/documents/summarize`

Summarize a PDF or DOCX document.

**Request:**
```bash
curl -X POST "http://localhost:8000/api/v1/documents/summarize?style=brief" \
  -H "X-API-Key: your-api-key" \
  -F "file=@report.pdf"
```

**Query Parameters:**
| Parameter | Values | Default |
|---|---|---|
| `style` | `brief`, `detailed`, `bullet_points` | `brief` |

**Response (200 OK):**
```json
{
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "success",
  "summary": "This Q1 report shows revenue grew 15% year-over-year...",
  "summary_style": "brief",
  "summary_word_count": 42,
  "document": {
    "filename": "Q1_Report.pdf",
    "document_type": "pdf",
    "file_size_bytes": 204800,
    "page_count": 12,
    "word_count": 4500
  },
  "token_usage": {
    "prompt_tokens": 4200,
    "completion_tokens": 350,
    "total_tokens": 4550,
    "chunks_processed": 2
  },
  "model_used": "gpt-4o",
  "processing_time_ms": 3420.5,
  "processed_at": "2024-04-15T14:30:00Z"
}
```

### Other Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health` | None | Liveness probe |
| `GET` | `/readiness` | None | Readiness probe (checks Azure OpenAI) |
| `GET` | `/api/v1/info` | None | API configuration metadata |
| `GET` | `/docs` | None | Swagger UI |
| `GET` | `/redoc` | None | ReDoc documentation |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Client                                  │
└─────────────────────────────┬───────────────────────────────────┘
                              │ HTTPS
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Azure Container Apps (FastAPI)                      │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Request Logging → Auth → Rate Limit → Route            │   │
│  │           ↓                                             │   │
│  │  DocumentParser (PDF/DOCX)                              │   │
│  │           ↓                                             │   │
│  │  SummarizationService (Map-Reduce → Azure OpenAI)       │   │
│  └─────────────────────────────────────────────────────────┘   │
│                 ↕ Managed Identity                               │
│  ┌──────────┐  ┌──────────────┐  ┌──────────────────────────┐  │
│  │ Key Vault│  │  Azure OpenAI│  │  Application Insights     │  │
│  └──────────┘  └──────────────┘  └──────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

---

## ⚙️ Configuration

All settings are loaded from environment variables (12-factor app). Copy `.env.example` to `.env`:

| Variable | Required | Default | Description |
|---|---|---|---|
| `API_KEY` | ✅ | — | Service authentication key |
| `AZURE_OPENAI_ENDPOINT` | ✅ | — | Azure OpenAI endpoint URL |
| `AZURE_OPENAI_API_KEY` | ✅ | — | Azure OpenAI API key |
| `AZURE_OPENAI_DEPLOYMENT_NAME` | ✅ | `gpt-4o` | Model deployment name |
| `MAX_FILE_SIZE_MB` | ❌ | `50` | Maximum upload file size |
| `RATE_LIMIT_PER_MINUTE` | ❌ | `10` | Requests per minute per IP |
| `LOG_LEVEL` | ❌ | `INFO` | Logging level |
| `APP_ENV` | ❌ | `development` | Environment (development/staging/production) |

---

## 🧪 Testing

```bash
# Run all tests with coverage
pytest tests/ -v --cov=app --cov-report=term-missing

# Run only unit tests
pytest tests/unit/ -v -m unit

# Run only integration tests
pytest tests/integration/ -v -m integration

# Generate HTML coverage report
pytest --cov=app --cov-report=html
open htmlcov/index.html
```

---

## 🐳 Docker

```bash
# Build production image
docker build -t python-ai-document-processor:latest .

# Run production container
docker run -p 8000:8000 \
  -e API_KEY=your-api-key \
  -e AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/ \
  -e AZURE_OPENAI_API_KEY=your-openai-key \
  python-ai-document-processor:latest

# Check container health
curl http://localhost:8000/health
```

---

## 🌐 Azure Deployment

### Prerequisites

- Azure CLI installed and logged in (`az login`)
- Terraform >= 1.6 installed
- A Docker image pushed to Azure Container Registry

### Step 1: Configure Terraform

```bash
cd terraform/
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your values
```

### Step 2: Generate a Strong API Key

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Step 3: Deploy Infrastructure

```bash
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

### Step 4: Build and Push Docker Image

```bash
# Get ACR name from Terraform output
ACR=$(terraform output -raw container_registry_login_server)

# Login to ACR
az acr login --name $(terraform output -raw container_registry_name)

# Build and push
docker build -t $ACR/python-ai-document-processor:latest .
docker push $ACR/python-ai-document-processor:latest
```

### Step 5: Verify Deployment

```bash
# Get the service URL
terraform output swagger_ui_url

# Test health
curl $(terraform output -raw health_check_url)
```

---

## 🔐 GitHub Actions Secrets

Configure these secrets in your GitHub repository settings:

| Secret | Description |
|---|---|
| `AZURE_CREDENTIALS` | Service principal credentials JSON |
| `AZURE_CLIENT_ID` | Azure Service Principal client ID |
| `AZURE_CLIENT_SECRET` | Azure Service Principal client secret |
| `AZURE_SUBSCRIPTION_ID` | Azure Subscription ID |
| `AZURE_TENANT_ID` | Azure Tenant ID |
| `AZURE_ACR_LOGIN_SERVER` | ACR login server (e.g. `myacr.azurecr.io`) |
| `AZURE_ACR_USERNAME` | ACR username |
| `AZURE_ACR_PASSWORD` | ACR password |
| `SERVICE_API_KEY` | API key for the deployed service |

---

## 📁 Project Structure

```
python-ai-document-processor/
├── app/
│   ├── main.py              # FastAPI app entry point
│   ├── config.py            # Pydantic Settings
│   ├── dependencies.py      # Auth + rate limiting DI
│   ├── models/
│   │   └── schemas.py       # Pydantic request/response models
│   ├── routers/
│   │   ├── health.py        # /health, /readiness, /api/v1/info
│   │   └── documents.py     # POST /api/v1/documents/summarize
│   ├── services/
│   │   ├── document_parser.py   # PDF + DOCX text extraction
│   │   └── summarization.py     # Azure OpenAI summarization
│   └── middleware/
│       └── logging_middleware.py  # Structured JSON logging
├── tests/
│   ├── conftest.py          # Shared fixtures
│   ├── unit/                # Unit tests (DocumentParser, Summarization)
│   └── integration/         # Integration tests (API endpoints)
├── terraform/
│   ├── main.tf              # All Azure resources
│   ├── variables.tf         # Input variables
│   ├── outputs.tf           # Output values
│   └── terraform.tfvars.example
├── .github/workflows/
│   └── ci-cd.yml            # GitHub Actions pipeline
├── Dockerfile               # Multi-stage production build
├── docker-compose.yml       # Local development
├── requirements.txt         # Production dependencies
├── requirements-dev.txt     # Dev + test dependencies
└── pyproject.toml           # Tool configuration
```

---

## 🛡️ Production Checklist

- [x] Non-root Docker user
- [x] Multi-stage Docker build (minimal attack surface)
- [x] Secrets in Azure Key Vault (not environment variables)
- [x] Managed Identity for Azure service access (no credentials in code)
- [x] API key authentication on all `/api/v1/*` routes
- [x] Rate limiting (10 req/min/IP)
- [x] Input validation (file type, size, MIME type)
- [x] Structured JSON logging with request correlation IDs
- [x] Liveness + readiness + startup probes
- [x] Autoscaling (1-10 replicas based on HTTP load)
- [x] Retry logic with exponential backoff on AI calls
- [x] Global exception handlers (no stack traces in 500 responses)
- [x] CORS configured
- [x] Container vulnerability scanning (Trivy in CI)
- [x] Security scanning (Bandit in CI)
- [x] ≥80% test coverage enforced in CI

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.
# python-ai-document-processor
