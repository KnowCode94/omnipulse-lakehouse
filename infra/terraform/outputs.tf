output "medallion_buckets" {
  description = "Provisioned S3 Medallion & DLQ bucket names"
  value       = { for k, b in aws_s3_bucket.zone : k => b.bucket }
}

output "kms_key_arn" {
  description = "Customer-managed KMS key ARN encrypting all lakehouse zones"
  value       = aws_kms_key.lakehouse.arn
}

output "glue_database_name" {
  description = "AWS Glue Catalog database for Gold analytical queries"
  value       = aws_glue_catalog_database.omnipulse.name
}
