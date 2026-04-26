# --- DYNAMODB TABLE ---
resource "aws_dynamodb_table" "spot_warnings" {
  name         = "SpotInstanceWarnings"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "Id"

  attribute {
    name = "Id"
    type = "S"
  }

  tags = {
    Name = "${var.project_name}-spot-warnings"
  }
}

# --- SNS TOPIC ---
resource "aws_sns_topic" "spot_interruptions" {
  name = "${var.project_name}-spot-interruptions"

  tags = {
    Name = "${var.project_name}-spot-interruptions"
  }
}

# --- SNS SUBSCRIPTION TO LAMBDA 1 ---
resource "aws_sns_topic_subscription" "lambda_interruption" {
  topic_arn = aws_sns_topic.spot_interruptions.arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.interruption_handler.arn
}

# --- PERMISSION FOR SNS TO INVOKE LAMBDA 1 ---
resource "aws_lambda_permission" "sns_invoke_lambda" {
  statement_id  = "AllowSNSInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.interruption_handler.function_name
  principal     = "sns.amazonaws.com"
  source_arn    = aws_sns_topic.spot_interruptions.arn
}
