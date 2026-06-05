# =============================================================================
# Terraform Variables — Python AI Document Processor
# =============================================================================

variable "prefix" {
  description = "Naming prefix applied to all resources. Keep short (max 8 chars)."
  type        = string
  default     = "docproc"

  validation {
    condition     = length(var.prefix) <= 8 && can(regex("^[a-z][a-z0-9]*$", var.prefix))
    error_message = "Prefix must be lowercase alphanumeric, start with a letter, and max 8 chars."
  }
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)."
  type        = string
  default     = "prod"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "Environment must be one of: dev, staging, prod."
  }
}

variable "location" {
  description = "Azure region where all resources will be deployed."
  type        = string
  default     = "East US"
}

variable "tags" {
  description = "Tags applied to all Azure resources for cost management and organization."
  type        = map(string)
  default = {
    Project     = "AI Document Processor"
    ManagedBy   = "Terraform"
    Environment = "production"
  }
}

# ── Container App ─────────────────────────────────────────────────────────────

variable "container_image" {
  description = "Full Docker image URI to deploy (e.g. myregistry.azurecr.io/app:latest)."
  type        = string
  # Set this after pushing your Docker image to ACR
}

variable "container_cpu" {
  description = "CPU allocation per container replica (cores)."
  type        = number
  default     = 0.5
}

variable "container_memory" {
  description = "Memory allocation per container replica."
  type        = string
  default     = "1Gi"
}

variable "min_replicas" {
  description = "Minimum number of container replicas (0 = scale to zero)."
  type        = number
  default     = 1
}

variable "max_replicas" {
  description = "Maximum number of container replicas for autoscaling."
  type        = number
  default     = 10
}

variable "http_scale_threshold" {
  description = "Concurrent HTTP requests per replica before scaling out."
  type        = number
  default     = 10
}

# ── API Configuration ─────────────────────────────────────────────────────────

variable "api_key" {
  description = "API key used to authenticate requests to the service."
  type        = string
  sensitive   = true
}

# ── Azure OpenAI ──────────────────────────────────────────────────────────────

variable "openai_sku" {
  description = "Azure OpenAI resource SKU."
  type        = string
  default     = "S0"
}

variable "openai_model_name" {
  description = "Name of the OpenAI model to deploy (e.g. gpt-4o, gpt-35-turbo)."
  type        = string
  default     = "gpt-4o"
}

variable "openai_model_version" {
  description = "Version of the OpenAI model."
  type        = string
  default     = "2024-05-13"
}

variable "openai_deployment_name" {
  description = "Name of the OpenAI model deployment within the Cognitive Account."
  type        = string
  default     = "gpt-4o"
}

variable "openai_capacity" {
  description = "Tokens Per Minute (TPM) capacity for the model deployment (in thousands)."
  type        = number
  default     = 30
}

# ── Container Registry ────────────────────────────────────────────────────────

variable "acr_sku" {
  description = "Azure Container Registry SKU (Basic, Standard, Premium)."
  type        = string
  default     = "Standard"
}

# ── Key Vault ─────────────────────────────────────────────────────────────────

variable "key_vault_sku" {
  description = "Azure Key Vault SKU (standard or premium)."
  type        = string
  default     = "standard"
}

# ── Monitoring ────────────────────────────────────────────────────────────────

variable "log_retention_days" {
  description = "Number of days to retain logs in Log Analytics Workspace."
  type        = number
  default     = 30
}
