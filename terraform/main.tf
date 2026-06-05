# =============================================================================
# Terraform Root Module — Python AI Document Processor on Azure
# =============================================================================
# Provisions:
#   - Resource Group
#   - Azure Container Registry (ACR)
#   - Log Analytics Workspace + Application Insights
#   - Azure Key Vault (secrets management)
#   - Azure OpenAI Cognitive Account + GPT-4o Deployment
#   - Azure Container Apps Environment + Container App
# =============================================================================

terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.100"
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 2.50"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # Recommended: Store state in Azure Storage for team collaboration
  # Uncomment and configure after creating the storage account manually:
  # backend "azurerm" {
  #   resource_group_name  = "tfstate-rg"
  #   storage_account_name = "tfstatedocproc"
  #   container_name       = "tfstate"
  #   key                  = "docprocessor.terraform.tfstate"
  # }
}

provider "azurerm" {
  features {
    key_vault {
      purge_soft_delete_on_destroy    = true
      recover_soft_deleted_key_vaults = true
    }
    cognitive_account {
      purge_soft_delete_on_destroy = true
    }
  }
}

# ── Data Sources ──────────────────────────────────────────────────────────────

data "azurerm_client_config" "current" {}

# ── Naming Locals ─────────────────────────────────────────────────────────────

locals {
  # Consistent naming: {prefix}-{env}-{resource}
  base_name    = "${var.prefix}-${var.environment}"
  rg_name      = "${local.base_name}-rg"
  acr_name     = "${replace(local.base_name, "-", "")}acr"  # ACR: alphanumeric only
  kv_name      = "${local.base_name}-kv"
  openai_name  = "${local.base_name}-openai"
  law_name     = "${local.base_name}-law"
  appins_name  = "${local.base_name}-appinsights"
  aca_env_name = "${local.base_name}-aca-env"
  aca_app_name = "${local.base_name}-api"

  common_tags = merge(var.tags, {
    Environment = var.environment
    ManagedBy   = "Terraform"
  })
}

# ── Resource Group ────────────────────────────────────────────────────────────

resource "azurerm_resource_group" "main" {
  name     = local.rg_name
  location = var.location
  tags     = local.common_tags
}

# ── Azure Container Registry ──────────────────────────────────────────────────

resource "azurerm_container_registry" "acr" {
  name                = local.acr_name
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = var.acr_sku
  admin_enabled       = false  # Use managed identity instead

  tags = local.common_tags
}

# ── Log Analytics Workspace ───────────────────────────────────────────────────

resource "azurerm_log_analytics_workspace" "law" {
  name                = local.law_name
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "PerGB2018"
  retention_in_days   = var.log_retention_days

  tags = local.common_tags
}

# ── Application Insights ──────────────────────────────────────────────────────

resource "azurerm_application_insights" "appinsights" {
  name                = local.appins_name
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  workspace_id        = azurerm_log_analytics_workspace.law.id
  application_type    = "web"

  tags = local.common_tags
}

# ── Key Vault ─────────────────────────────────────────────────────────────────

resource "azurerm_key_vault" "kv" {
  name                        = local.kv_name
  resource_group_name         = azurerm_resource_group.main.name
  location                    = azurerm_resource_group.main.location
  tenant_id                   = data.azurerm_client_config.current.tenant_id
  sku_name                    = var.key_vault_sku
  soft_delete_retention_days  = 7
  purge_protection_enabled    = true
  enable_rbac_authorization   = true

  network_acls {
    default_action = "Allow"
    bypass         = "AzureServices"
  }

  tags = local.common_tags
}

# Grant the Terraform executor access to write secrets
resource "azurerm_role_assignment" "kv_admin_tf" {
  scope                = azurerm_key_vault.kv.id
  role_definition_name = "Key Vault Administrator"
  principal_id         = data.azurerm_client_config.current.object_id
}

# Store the API key in Key Vault
resource "azurerm_key_vault_secret" "api_key" {
  name         = "api-key"
  value        = var.api_key
  key_vault_id = azurerm_key_vault.kv.id
  depends_on   = [azurerm_role_assignment.kv_admin_tf]
}

# ── Azure OpenAI ──────────────────────────────────────────────────────────────

resource "azurerm_cognitive_account" "openai" {
  name                  = local.openai_name
  resource_group_name   = azurerm_resource_group.main.name
  location              = azurerm_resource_group.main.location
  kind                  = "OpenAI"
  sku_name              = var.openai_sku
  custom_subdomain_name = local.openai_name

  network_acls {
    default_action = "Allow"
  }

  tags = local.common_tags
}

resource "azurerm_cognitive_deployment" "gpt4o" {
  name                 = var.openai_deployment_name
  cognitive_account_id = azurerm_cognitive_account.openai.id

  model {
    format  = "OpenAI"
    name    = var.openai_model_name
    version = var.openai_model_version
  }

  scale {
    type     = "Standard"
    capacity = var.openai_capacity
  }
}

# Store OpenAI key in Key Vault
resource "azurerm_key_vault_secret" "openai_key" {
  name         = "openai-api-key"
  value        = azurerm_cognitive_account.openai.primary_access_key
  key_vault_id = azurerm_key_vault.kv.id
  depends_on   = [azurerm_role_assignment.kv_admin_tf]
}

# ── Azure Container Apps Environment ─────────────────────────────────────────

resource "azurerm_container_app_environment" "aca_env" {
  name                       = local.aca_env_name
  resource_group_name        = azurerm_resource_group.main.name
  location                   = azurerm_resource_group.main.location
  log_analytics_workspace_id = azurerm_log_analytics_workspace.law.id

  tags = local.common_tags
}

# ── Container App — Managed Identity ─────────────────────────────────────────

resource "azurerm_user_assigned_identity" "aca_identity" {
  name                = "${local.aca_app_name}-identity"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  tags                = local.common_tags
}

# Grant Container App identity pull access to ACR
resource "azurerm_role_assignment" "aca_acr_pull" {
  scope                = azurerm_container_registry.acr.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.aca_identity.principal_id
}

# Grant Container App identity read access to Key Vault secrets
resource "azurerm_role_assignment" "aca_kv_secrets" {
  scope                = azurerm_key_vault.kv.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.aca_identity.principal_id
}

# ── Azure Container App ───────────────────────────────────────────────────────

resource "azurerm_container_app" "api" {
  name                         = local.aca_app_name
  container_app_environment_id = azurerm_container_app_environment.aca_env.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.aca_identity.id]
  }

  registry {
    server   = azurerm_container_registry.acr.login_server
    identity = azurerm_user_assigned_identity.aca_identity.id
  }

  secret {
    name  = "openai-api-key"
    value = azurerm_cognitive_account.openai.primary_access_key
  }

  secret {
    name  = "service-api-key"
    value = var.api_key
  }

  secret {
    name  = "appinsights-connection-string"
    value = azurerm_application_insights.appinsights.connection_string
  }

  template {
    min_replicas = var.min_replicas
    max_replicas = var.max_replicas

    container {
      name   = "api"
      image  = var.container_image
      cpu    = var.container_cpu
      memory = var.container_memory

      # ── Environment Variables ─────────────────────────────────────────
      env {
        name  = "APP_ENV"
        value = var.environment == "prod" ? "production" : var.environment
      }
      env {
        name  = "LOG_LEVEL"
        value = "INFO"
      }
      env {
        name  = "WORKERS"
        value = "4"
      }
      env {
        name  = "AZURE_OPENAI_ENDPOINT"
        value = azurerm_cognitive_account.openai.endpoint
      }
      env {
        name  = "AZURE_OPENAI_DEPLOYMENT_NAME"
        value = var.openai_deployment_name
      }
      env {
        name  = "AZURE_OPENAI_API_VERSION"
        value = "2024-02-01"
      }
      env {
        name        = "AZURE_OPENAI_API_KEY"
        secret_name = "openai-api-key"
      }
      env {
        name        = "API_KEY"
        secret_name = "service-api-key"
      }
      env {
        name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        secret_name = "appinsights-connection-string"
      }
      env {
        name  = "MAX_FILE_SIZE_MB"
        value = "50"
      }
      env {
        name  = "RATE_LIMIT_PER_MINUTE"
        value = "10"
      }

      # ── Liveness Probe ──────────────────────────────────────────────
      liveness_probe {
        transport        = "HTTP"
        path             = "/health"
        port             = 8000
        initial_delay    = 15
        period_seconds   = 30
        timeout_seconds  = 10
        failure_count_threshold = 3
      }

      # ── Readiness Probe ─────────────────────────────────────────────
      readiness_probe {
        transport        = "HTTP"
        path             = "/readiness"
        port             = 8000
        initial_delay    = 10
        period_seconds   = 10
        timeout_seconds  = 10
        success_count_threshold = 1
        failure_count_threshold = 3
      }

      # ── Startup Probe ───────────────────────────────────────────────
      startup_probe {
        transport        = "HTTP"
        path             = "/health"
        port             = 8000
        initial_delay    = 5
        period_seconds   = 5
        timeout_seconds  = 10
        failure_count_threshold = 12  # 60s total startup allowance
      }
    }

    # ── Autoscaling Rules ───────────────────────────────────────────────
    http_scale_rule {
      name                = "http-scale"
      concurrent_requests = tostring(var.http_scale_threshold)
    }
  }

  # ── External Ingress ────────────────────────────────────────────────────
  ingress {
    external_enabled = true
    target_port      = 8000
    transport        = "http"

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  tags = local.common_tags

  depends_on = [
    azurerm_role_assignment.aca_acr_pull,
    azurerm_role_assignment.aca_kv_secrets,
    azurerm_cognitive_deployment.gpt4o,
  ]
}
