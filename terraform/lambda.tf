# Lambda function for loading configuration
resource "aws_lambda_function" "config_loader" {
  filename         = "lambda_functions/config_loader.zip"
  function_name    = local.lambda_functions.config_loader
  role             = aws_iam_role.lambda_config_loader_role.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.config_loader_zip.output_base64sha256
  runtime          = "python3.11"
  timeout          = 60
  memory_size      = 256
  tags             = local.common_tags

  layers = [aws_lambda_layer_version.pyyaml_layer.arn]

  environment {
    variables = {
      DATA_BUCKET         = aws_s3_bucket.data_bucket.id
      TEAMS_CONFIG_S3_KEY = var.teams_config_file
      PYYAML_LAYER_STATUS = local.pyyaml_layer_exists ? "ready" : "placeholder"
    }
  }

  depends_on = [
    aws_iam_role_policy.lambda_config_loader_policy,
    aws_cloudwatch_log_group.config_loader_logs,
    aws_lambda_layer_version.pyyaml_layer
  ]
}

# Lambda function for JIRA data extraction
resource "aws_lambda_function" "jira_extractor" {
  filename         = "lambda_functions/jira_extractor.zip"
  function_name    = local.lambda_functions.jira_extractor
  role             = aws_iam_role.lambda_jira_extractor_role.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.jira_extractor_zip.output_base64sha256
  runtime          = "python3.11"
  timeout          = var.lambda_timeout
  memory_size      = var.lambda_memory
  tags             = local.common_tags

  layers = [
    aws_lambda_layer_version.requests_layer.arn
  ]

  environment {
    variables = {
      DATA_BUCKET     = aws_s3_bucket.data_bucket.id
      JIRA_SECRET_ARN = aws_secretsmanager_secret.jira_credentials.arn
    }
  }

  depends_on = [
    aws_iam_role_policy.lambda_jira_extractor_policy,
    aws_cloudwatch_log_group.jira_extractor_logs,
    aws_lambda_layer_version.requests_layer
  ]
}

# Lambda function for data processing
resource "aws_lambda_function" "data_processor" {
  filename         = "lambda_functions/data_processor.zip"
  function_name    = local.lambda_functions.data_processor
  role             = aws_iam_role.lambda_data_processor_role.arn
  handler          = "lambda_function.lambda_handler"
  source_code_hash = data.archive_file.data_processor_zip.output_base64sha256
  runtime          = "python3.12"

  timeout          = 300
  memory_size      = 2048 # Increased for pandas/numpy
  tags             = local.common_tags

  layers = [var.datascience_layer_arn]

  environment {
    variables = {
      DATA_BUCKET              = aws_s3_bucket.data_bucket.id
      DATASCIENCE_LAYER_STATUS = "manual"
    }
  }

  depends_on = [
    aws_iam_role_policy.lambda_data_processor_policy,
    aws_cloudwatch_log_group.data_processor_logs
  ]
}

# Data sources for zipping Lambda functions
data "archive_file" "config_loader_zip" {
  type        = "zip"
  source_dir  = "${path.module}/src/config_loader"
  output_path = "${path.module}/lambda_functions/config_loader.zip"
}

data "archive_file" "jira_extractor_zip" {
  type        = "zip"
  source_dir  = "${path.module}/src/jira_extractor"
  output_path = "${path.module}/lambda_functions/jira_extractor.zip"
}

data "archive_file" "data_processor_zip" {
  type        = "zip"
  source_dir  = "${path.module}/src/data_processor"
  output_path = "${path.module}/lambda_functions/data_processor.zip"
}

# CloudWatch Log Groups
resource "aws_cloudwatch_log_group" "config_loader_logs" {
  name              = "/aws/lambda/${local.lambda_functions.config_loader}"
  retention_in_days = var.retention_days
  tags              = local.common_tags
}

resource "aws_cloudwatch_log_group" "jira_extractor_logs" {
  name              = "/aws/lambda/${local.lambda_functions.jira_extractor}"
  retention_in_days = var.retention_days
  tags              = local.common_tags
}

resource "aws_cloudwatch_log_group" "data_processor_logs" {
  name              = "/aws/lambda/${local.lambda_functions.data_processor}"
  retention_in_days = var.retention_days
  tags              = local.common_tags
}