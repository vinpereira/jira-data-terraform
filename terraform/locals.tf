locals {
  # Naming convention
  name_prefix = "${var.project_name}-${var.environment}"

  # Common tags
  common_tags = {
    Environment = var.environment
    Project     = var.project_name
    ManagedBy   = "terraform"
  }

  # Lambda function names
  lambda_functions = {
    config_loader  = "${local.name_prefix}-config-loader"
    jira_extractor = "${local.name_prefix}-jira-extractor"
    data_processor = "${local.name_prefix}-data-processor"
  }

  # Step Functions
  step_function_name = "${local.name_prefix}-orchestrator"

  # S3 buckets
  data_bucket_name = "${local.name_prefix}-data-${random_id.bucket_suffix.hex}"

  # EventBridge rule
  eventbridge_rule_name = "${local.name_prefix}-schedule"

  # # Load and parse teams configuration from YAML
  # teams_config_raw = yamldecode(file(var.teams_config_file))
  # teams_config     = local.teams_config_raw.teams

  # # Create hash of YAML file for change detection
  # teams_config_hash = filebase64sha256(var.teams_config_file)

  # # Simple teams list - just enabled teams
  # enabled_teams = [
  #   for team_name, config in local.teams_config : team_name
  #   if config.enabled
  # ]
}

# Random suffix for S3 buckets to ensure uniqueness
resource "random_id" "bucket_suffix" {
  byte_length = 4
}