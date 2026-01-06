# Step Functions State Machine
resource "aws_sfn_state_machine" "jira_orchestrator" {
  name     = local.step_function_name
  role_arn = aws_iam_role.step_functions_role.arn
  tags     = local.common_tags

  definition = jsonencode({
    Comment = "JIRA Data Extraction Orchestrator with Parallel Processing"
    StartAt = "LoadTeamsConfig"
    States = {
      LoadTeamsConfig = {
        Type      = "Task"
        Resource  = aws_lambda_function.config_loader.arn
        Comment   = "Load teams configuration from YAML file"
        InputPath = "$"
        # Parameters = {
        #   "teams_config" = local.teams_config
        #   "config_hash"  = local.teams_config_hash
        # }
        Retry = [
          {
            ErrorEquals     = ["Lambda.ServiceException", "Lambda.AWSLambdaException", "Lambda.SdkClientException"]
            IntervalSeconds = 2
            MaxAttempts     = 3
            BackoffRate     = 2.0
          }
        ]
        Catch = [
          {
            ErrorEquals = ["States.ALL"]
            Next        = "ConfigLoadFailure"
            ResultPath  = "$.error"
          }
        ]
        Next = "ExtractDataParallel"
      }

      ExtractDataParallel = {
        Type           = "Map"
        Comment        = "Extract JIRA data for each extraction job in parallel"
        ItemsPath      = "$.teams"
        MaxConcurrency = var.max_concurrency
        Iterator = {
          StartAt = "ExtractJiraData"
          States = {
            ExtractJiraData = {
              Type           = "Task"
              Resource       = aws_lambda_function.jira_extractor.arn
              Comment        = "Extract JIRA data (epics or issues)"
              TimeoutSeconds = var.lambda_timeout
              Retry = [
                {
                  ErrorEquals     = ["Lambda.ServiceException", "Lambda.AWSLambdaException"]
                  IntervalSeconds = 2
                  MaxAttempts     = 2
                  BackoffRate     = 2.0
                },
                {
                  ErrorEquals     = ["States.TaskFailed"]
                  IntervalSeconds = 30
                  MaxAttempts     = 2
                  BackoffRate     = 2.0
                }
              ]
              Catch = [
                {
                  ErrorEquals = ["States.ALL"]
                  Next        = "TeamExtractFailure"
                  ResultPath  = "$.error"
                }
              ]
              End = true
            }

            TeamExtractFailure = {
              Type  = "Fail"
              Cause = "Failed to extract JIRA data from one or more teams"
            }
          }
        }
        Catch = [
          {
            ErrorEquals = ["States.ALL"]
            Next        = "ExtractionFailure"
            ResultPath  = "$.error"
          }
        ]
        Next = "ProcessResults"
      }

      ProcessResults = {
        Type     = "Task"
        Resource = aws_lambda_function.data_processor.arn
        Comment  = "Process and consolidate extracted data"
        Retry = [
          {
            ErrorEquals     = ["Lambda.ServiceException", "Lambda.AWSLambdaException"]
            IntervalSeconds = 2
            MaxAttempts     = 3
            BackoffRate     = 2.0
          }
        ]
        Catch = [
          {
            ErrorEquals = ["States.ALL"]
            Next        = "ProcessingFailure"
            ResultPath  = "$.error"
          }
        ]
        Next = "ExecutionSuccess"
      }

      ExecutionSuccess = {
        Type    = "Succeed"
        Comment = "JIRA data extraction completed successfully"
      }

      ConfigLoadFailure = {
        Type  = "Fail"
        Cause = "Failed to load teams configuration"
      }

      ExtractionFailure = {
        Type  = "Fail"
        Cause = "Failed to extract JIRA data from one or more teams"
      }

      ProcessingFailure = {
        Type  = "Fail"
        Cause = "Failed to process extracted data"
      }
    }
  })

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.step_functions_logs.arn}:*"
    include_execution_data = true
    level                  = "ERROR"
  }

  depends_on = [aws_iam_role_policy.step_functions_policy]
}

# CloudWatch Log Group for Step Functions
resource "aws_cloudwatch_log_group" "step_functions_logs" {
  name              = "/aws/stepfunctions/${local.step_function_name}"
  retention_in_days = var.retention_days
  tags              = local.common_tags
}