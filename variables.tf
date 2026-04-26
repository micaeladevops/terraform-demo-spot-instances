variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Project name used as prefix for all resources"
  type        = string
  default     = "spot-demo"
}

variable "vpc_cidr" {
  description = "CIDR block for VPC"
  type        = string
  default     = "10.0.0.0/16"
}

variable "on_demand_percentage" {
  description = "Percentage of On-Demand instances in the ASG"
  type        = number
  default     = 20
}

variable "spot_restore_minutes" {
  description = "Minutes to wait before restoring Spot instances after a warning"
  type        = number
  default     = 10
}
