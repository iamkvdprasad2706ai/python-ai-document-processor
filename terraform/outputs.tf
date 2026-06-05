# =============================================================================
# Terraform Outputs — Python AI Document Processor
# =============================================================================

output "resource_group_name" {
  description = "Name of the Azure Resource Group containing all resources."
  value       = azurerm_resource_group.main.name
}

output "container_app_url" {
  description = "Public HTTPS URL of the deployed FastAPI service."
  value       = "https://${azurerm_container_app.api.ingress[0].fqdn}"
}

output "container_app_fqdn" {
  description = "Fully qualified domain name of the Container App."
  value       = azurerm_container_app.api.ingress[0].fqdn
}

output "container_registry_login_server" {
  description = "Login server URL for Azure Container Registry."
  value       = azurerm_container_registry.acr.login_server
}

output "container_registry_name" {
  description = "Name of the Azure Container Registry."
  value       = azurerm_container_registry.acr.name
}

output "openai_endpoint" {
  description = "Azure OpenAI service endpoint URL."
  value       = azurerm_cognitive_account.openai.endpoint
}

output "key_vault_uri" {
  description = "URI of the Azure Key Vault storing secrets."
  value       = azurerm_key_vault.kv.vault_uri
}

output "application_insights_connection_string" {
  description = "Azure Application Insights connection string for telemetry."
  value       = azurerm_application_insights.appinsights.connection_string
  sensitive   = true
}

output "log_analytics_workspace_id" {
  description = "ID of the Log Analytics Workspace for querying logs."
  value       = azurerm_log_analytics_workspace.law.id
}

output "managed_identity_client_id" {
  description = "Client ID of the user-assigned managed identity for the Container App."
  value       = azurerm_user_assigned_identity.aca_identity.client_id
}

output "swagger_ui_url" {
  description = "URL to the interactive Swagger/OpenAPI documentation."
  value       = "https://${azurerm_container_app.api.ingress[0].fqdn}/docs"
}

output "health_check_url" {
  description = "URL to the service health endpoint."
  value       = "https://${azurerm_container_app.api.ingress[0].fqdn}/health"
}

output "deployment_summary" {
  description = "Summary of the deployed infrastructure."
  value = {
    environment     = var.environment
    location        = var.location
    service_url     = "https://${azurerm_container_app.api.ingress[0].fqdn}"
    openai_model    = var.openai_deployment_name
    min_replicas    = var.min_replicas
    max_replicas    = var.max_replicas
    acr_name        = azurerm_container_registry.acr.name
  }
}
