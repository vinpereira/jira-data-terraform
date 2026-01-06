output "data_bucket_name" {
  description = "Name of the S3 bucket containing extracted data"
  value       = aws_s3_bucket.data_bucket.id
}

output "step_function_arn" {
  description = "ARN of the Step Functions state machine"
  value       = aws_sfn_state_machine.jira_orchestrator.arn
}

output "step_function_name" {
  description = "Name of the Step Functions state machine"
  value       = aws_sfn_state_machine.jira_orchestrator.name
}

output "lambda_functions" {
  description = "Lambda function information"
  value = {
    config_loader = {
      name = aws_lambda_function.config_loader.function_name
      arn  = aws_lambda_function.config_loader.arn
    }
    jira_extractor = {
      name = aws_lambda_function.jira_extractor.function_name
      arn  = aws_lambda_function.jira_extractor.arn
    }
    data_processor = {
      name = aws_lambda_function.data_processor.function_name
      arn  = aws_lambda_function.data_processor.arn
    }
  }
}

output "glue_database_name" {
  description = "Name of the Glue database"
  value       = aws_glue_catalog_database.jira_database.name
}

# output "glue_crawler_name" {
#   description = "Name of the Glue crawler"
#   value       = aws_glue_crawler.jira_crawler.name
# }

output "eventbridge_rule_name" {
  description = "Name of the EventBridge rule"
  value       = aws_cloudwatch_event_rule.jira_extraction_schedule.name
}

output "jira_secret_arn" {
  description = "ARN of the JIRA credentials secret"
  value       = aws_secretsmanager_secret.jira_credentials.arn
  sensitive   = true
}

output "cloudwatch_log_groups" {
  description = "CloudWatch log groups for monitoring"
  value = {
    config_loader  = aws_cloudwatch_log_group.config_loader_logs.name
    jira_extractor = aws_cloudwatch_log_group.jira_extractor_logs.name
    data_processor = aws_cloudwatch_log_group.data_processor_logs.name
    step_functions = aws_cloudwatch_log_group.step_functions_logs.name
  }
}

output "teams_config_file" {
  description = "Path to teams configuration file"
  value       = var.teams_config_file
}

# output "teams_config_hash" {
#   description = "Hash of teams configuration file for change detection"
#   value       = local.teams_config_hash
# }

# output "enabled_teams" {
#   description = "List of enabled teams"
#   value       = local.enabled_teams
# }

# output "data_processor_ecr_url" {
#   description = "ECR repository URL for data processor"
#   value       = aws_ecr_repository.data_processor_repo.repository_url
# }

output "athena_query_examples" {
  description = "Example Athena queries for the data"
  value = {
    total_issues_by_team = "SELECT team_name, COUNT(*) as total_issues FROM ${aws_glue_catalog_database.jira_database.name}.jira_issues GROUP BY team_name"
    issues_by_status     = "SELECT current_analysis_status, COUNT(*) as count FROM ${aws_glue_catalog_database.jira_database.name}.jira_issues GROUP BY current_analysis_status ORDER BY count DESC"
    recent_updates       = "SELECT issue_key, name, updated FROM ${aws_glue_catalog_database.jira_database.name}.jira_issues WHERE updated >= current_date - interval '7' day ORDER BY updated DESC"
    rework_analysis      = "SELECT team_name, AVG(CAST(total_rework_days AS INTEGER)) as avg_rework_days FROM ${aws_glue_catalog_database.jira_database.name}.jira_issues WHERE total_rework_days > '0' GROUP BY team_name"
  }
}

# locals {
#   all_layers_ready = local.pyyaml_layer_exists && local.datascience_layer_exists
#   missing_layers = concat(
#     local.pyyaml_layer_exists ? [] : ["pyyaml"],
#     local.datascience_layer_exists ? [] : ["datascience"]
#   )
# }

output "deployment_status" {
  description = "Deployment status and next steps"
  value = {
    infrastructure_ready = true
    pyyaml_layers_ready     = local.pyyaml_layer_exists

    layers = {
      pyyaml = {
        exists = local.pyyaml_layer_exists
        arn    = aws_lambda_layer_version.pyyaml_layer.arn
        status = local.pyyaml_layer_exists ? "ready" : "placeholder"
      }

      # datascience = {
      #   exists = local.datascience_layer_exists
      #   arn    = aws_lambda_layer_version.datascience_layer.arn
      #   status = local.datascience_layer_exists ? "ready" : "placeholder"
      # }
    }
  }
}

# output "next_steps" {
#   description = "Next steps for the deployment"
#   value = local.all_layers_ready ? "System ready!" : join("\n", [
#     "Missing layers: ${join(", ", local.missing_layers)}",
#     "",
#     "Please create the missing layers and re-run the deployment."
#   ])
# }

output "ready" {
  description = "Is the system ready?"
  value       = local.pyyaml_layer_exists
}