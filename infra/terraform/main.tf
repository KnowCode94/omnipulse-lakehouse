terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# Customer-Managed KMS Key for Lakehouse Encryption at Rest
resource "aws_kms_key" "lakehouse" {
  description             = "OmniPulse Lakehouse KMS key for S3 Medallion encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  tags                    = var.common_tags
}

# S3 Medallion Buckets (Bronze / Silver / Gold / Quarantine)
locals {
  zones = toset(["bronze", "silver", "gold", "quarantine"])
}

resource "aws_s3_bucket" "zone" {
  for_each = local.zones
  bucket   = "${var.project_prefix}-${var.environment}-${each.key}"
  tags     = merge(var.common_tags, { Layer = each.key })
}

resource "aws_s3_bucket_versioning" "zone" {
  for_each = local.zones
  bucket   = aws_s3_bucket.zone[each.key].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "zone" {
  for_each = local.zones
  bucket   = aws_s3_bucket.zone[each.key].id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.lakehouse.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "zone" {
  for_each                = local.zones
  bucket                  = aws_s3_bucket.zone[each.key].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Lifecycle Rules: Archive old Bronze to Glacier after 365 days; expire Quarantine after 90 days
resource "aws_s3_bucket_lifecycle_configuration" "bronze_lifecycle" {
  bucket = aws_s3_bucket.zone["bronze"].id
  rule {
    id     = "archive-cold-bronze"
    status = "Enabled"
    transition {
      days          = 365
      storage_class = "GLACIER_IR"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "quarantine_lifecycle" {
  bucket = aws_s3_bucket.zone["quarantine"].id
  rule {
    id     = "expire-old-dlq"
    status = "Enabled"
    expiration {
      days = 90
    }
  }
}

# AWS Glue Data Catalog Database
resource "aws_glue_catalog_database" "omnipulse" {
  name        = "${replace(var.project_prefix, "-", "_")}_${var.environment}_gold"
  description = "OmniPulse Lakehouse Gold Kimball Star Schema Catalog"
}

# CloudWatch Log Group for Pipeline Structured JSON Logs
resource "aws_cloudwatch_log_group" "pipeline" {
  name              = "/omnipulse/${var.environment}/pipeline"
  retention_in_days = 90
  tags              = var.common_tags
}
