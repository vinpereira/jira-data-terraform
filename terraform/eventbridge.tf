# EventBridge rule for scheduling
resource "aws_cloudwatch_event_rule" "jira_extraction_schedule" {
  name                = local.eventbridge_rule_name
  description         = "Schedule for JIRA data extraction"
  schedule_expression = var.schedule_expression
  tags                = local.common_tags
}

# EventBridge target - Step Functions
resource "aws_cloudwatch_event_target" "step_functions_target" {
  rule      = aws_cloudwatch_event_rule.jira_extraction_schedule.name
  target_id = "StepFunctionsTarget"
  arn       = aws_sfn_state_machine.jira_orchestrator.arn
  role_arn  = aws_iam_role.eventbridge_role.arn

  input = jsonencode({
    source      = "eventbridge.schedule"
    detail_type = "Scheduled JIRA Extraction"
    detail = {
      execution_time = "$${aws.events.event.ingestion-time}"
      rule_name      = local.eventbridge_rule_name
    }
  })
}