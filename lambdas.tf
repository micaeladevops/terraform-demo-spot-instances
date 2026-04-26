# --- ZIP LAMBDA 1 ---
data "archive_file" "lambda1_zip" {
  type        = "zip"
  source_file = "${path.module}/lambdas/lambda1/handler.py"
  output_path = "${path.module}/lambdas/lambda1.zip"
}

# --- ZIP LAMBDA 2 ---
data "archive_file" "lambda2_zip" {
  type        = "zip"
  source_file = "${path.module}/lambdas/lambda2/handler.py"
  output_path = "${path.module}/lambdas/lambda2.zip"
}

# --- LAMBDA 1: Interruption Handler ---
resource "aws_lambda_function" "interruption_handler" {
  filename         = data.archive_file.lambda1_zip.output_path
  function_name    = "${var.project_name}-interruption-handler"
  role             = aws_iam_role.lambda_interruption.arn
  handler          = "handler.lambda_handler"
  runtime          = "python3.12"
  timeout          = 360  # 6 minutos, para dar tiempo al wait_for_new_instance

  source_code_hash = data.archive_file.lambda1_zip.output_base64sha256

  environment {
    variables = {
      DYNAMODB_TABLE   = aws_dynamodb_table.spot_warnings.name
      ECS_CLUSTER_NAME = aws_ecs_cluster.main.name
    }
  }

  tags = {
    Name = "${var.project_name}-interruption-handler"
  }
}

# --- LAMBDA 2: Restorer ---
resource "aws_lambda_function" "restorer" {
  filename         = data.archive_file.lambda2_zip.output_path
  function_name    = "${var.project_name}-restorer"
  role             = aws_iam_role.lambda_restorer.arn
  handler          = "handler.lambda_handler"
  runtime          = "python3.12"
  timeout          = 60

  source_code_hash = data.archive_file.lambda2_zip.output_base64sha256

  environment {
    variables = {
      DYNAMODB_TABLE   = aws_dynamodb_table.spot_warnings.name
      ASG_NAME         = aws_autoscaling_group.mixed.name
      BASE_WAIT_MINUTES = tostring(var.spot_restore_minutes)
    }
  }

  tags = {
    Name = "${var.project_name}-restorer"
  }
}

# --- EVENTBRIDGE RULE: Spot Interruption Warning ---
resource "aws_cloudwatch_event_rule" "spot_interruption" {
  name        = "${var.project_name}-spot-interruption"
  description = "Captura EC2 Spot Instance Interruption Warnings y Rebalance Recommendations"

  event_pattern = jsonencode({
    source      = ["aws.ec2", "custom.testing"]
    detail-type = [
      "EC2 Spot Instance Interruption Warning",
      "EC2 Instance Rebalance Recommendation"
    ]
  })
}

# --- EVENTBRIDGE TARGET: SNS ---
resource "aws_cloudwatch_event_target" "sns" {
  rule      = aws_cloudwatch_event_rule.spot_interruption.name
  target_id = "SendToSNS"
  arn       = aws_sns_topic.spot_interruptions.arn
}

# --- PERMISSION FOR EVENTBRIDGE TO PUBLISH TO SNS ---
resource "aws_sns_topic_policy" "eventbridge_publish" {
  arn = aws_sns_topic.spot_interruptions.arn

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.spot_interruptions.arn
      }
    ]
  })
}

# --- EVENTBRIDGE SCHEDULE: Lambda 2 cada 5 minutos ---
resource "aws_scheduler_schedule" "restorer" {
  name       = "${var.project_name}-restorer-schedule"
  group_name = "default"

  flexible_time_window {
    mode = "OFF"
  }

  schedule_expression = "rate(5 minutes)"

  target {
    arn      = aws_lambda_function.restorer.arn
    role_arn = aws_iam_role.scheduler_role.arn
  }
}

# --- IAM ROLE FOR SCHEDULER ---
resource "aws_iam_role" "scheduler_role" {
  name = "${var.project_name}-scheduler-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "scheduler.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "scheduler_policy" {
  name = "${var.project_name}-scheduler-policy"
  role = aws_iam_role.scheduler_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "lambda:InvokeFunction"
        Resource = aws_lambda_function.restorer.arn
      }
    ]
  })
}
