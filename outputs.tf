output "ecs_cluster_name" {
  description = "ECS Cluster name"
  value       = aws_ecs_cluster.main.name
}

output "asg_name" {
  description = "Auto Scaling Group name"
  value       = aws_autoscaling_group.mixed.name
}

output "dynamodb_table" {
  description = "DynamoDB table name"
  value       = aws_dynamodb_table.spot_warnings.name
}

output "sns_topic_arn" {
  description = "SNS Topic ARN for Spot interruptions"
  value       = aws_sns_topic.spot_interruptions.arn
}

output "lambda_interruption_name" {
  description = "Lambda 1 - Interruption handler name"
  value       = aws_lambda_function.interruption_handler.function_name
}

output "lambda_restorer_name" {
  description = "Lambda 2 - Restorer name"
  value       = aws_lambda_function.restorer.function_name
}

output "test_command" {
  description = "Comando para simular un Spot interruption warning en la demo"
  value       = <<-EOT
    # Reemplaza INSTANCE_ID con una instancia Spot del cluster
    aws events put-events --entries '[{
      "Source": "custom.testing",
      "DetailType": "EC2 Spot Instance Interruption Warning",
      "Detail": "{\"instance-id\": \"INSTANCE_ID\", \"instance-action\": \"terminate\"}",
      "Resources": []
    }]' --region ${var.aws_region}
  EOT
}
