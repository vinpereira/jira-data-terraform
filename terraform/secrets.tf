# Secrets Manager for JIRA credentials
resource "aws_secretsmanager_secret" "jira_credentials" {
  name                    = "${local.name_prefix}/jira-credentials"
  description             = "JIRA API credentials for data extraction"
  recovery_window_in_days = 0

  tags = local.common_tags
}

resource "aws_secretsmanager_secret_version" "jira_credentials" {
  secret_id = aws_secretsmanager_secret.jira_credentials.id
  secret_string = jsonencode({
    jira_url  = var.jira_url
    username  = var.jira_username
    api_token = var.jira_api_token
  })

  lifecycle {
    ignore_changes = [secret_string]
  }
}