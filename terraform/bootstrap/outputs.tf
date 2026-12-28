output "state_bucket_name" {
  description = "Name of the S3 bucket for Terraform remote state."
  value       = aws_s3_bucket.tfstate.bucket
}

output "state_bucket_arn" {
  description = "ARN of the S3 bucket for Terraform remote state."
  value       = aws_s3_bucket.tfstate.arn
}

output "state_kms_key_arn" {
  description = "ARN of the optional KMS key encrypting the state bucket, or null when using SSE-S3."
  value       = var.enable_kms_encryption ? aws_kms_key.tfstate[0].arn : null
}
