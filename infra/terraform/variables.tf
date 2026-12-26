variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_prefix" {
  type    = string
  default = "omnipulse-lakehouse"
}

variable "environment" {
  type    = string
  default = "prod"
}

variable "common_tags" {
  type = map(string)
  default = {
    Project     = "omnipulse-lakehouse"
    ManagedBy   = "terraform"
    DataDomain  = "commerce-analytics"
  }
}
