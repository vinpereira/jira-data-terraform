variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name"
  type        = string
  default     = "prod"
}

variable "project_name" {
  description = "Project name"
  type        = string
  default     = "jira-extraction"
}

variable "jira_url" {
  description = "JIRA URL"
  type        = string
  sensitive   = true
}

variable "jira_username" {
  description = "JIRA username"
  type        = string
  sensitive   = true
}

variable "jira_api_token" {
  description = "JIRA API token"
  type        = string
  sensitive   = true
}

variable "schedule_expression" {
  description = "EventBridge schedule expression"
  type        = string
  default     = "cron(0 11 ? * FRI *)"
}

variable "lambda_timeout" {
  description = "Lambda timeout in seconds"
  type        = number
  default     = 900
}

variable "lambda_memory" {
  description = "Lambda memory in MB"
  type        = number
  default     = 1024
}

variable "datascience_layer_arn" {
  description = "ARN of AWS Layer with Pandas"
  type = string
  default = "arn:aws:lambda:eu-west-1:336392948345:layer:AWSSDKPandas-Python312:18"
}

variable "max_concurrency" {
  description = "Maximum concurrent executions in Step Functions Map"
  type        = number
  default     = 5
}

variable "retention_days" {
  description = "CloudWatch logs retention in days"
  type        = number
  default     = 14
}

variable "teams_config_file" {
  description = "Path to teams configuration YAML file"
  type        = string
  default     = "config/teams.yaml"
}