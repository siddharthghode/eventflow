output "key_arn" {
  description = "ARN of the customer-managed KMS key, or null when disabled."
  value       = var.enabled ? aws_kms_key.this[0].arn : null
}

output "key_id" {
  description = "ID of the customer-managed KMS key, or null when disabled."
  value       = var.enabled ? aws_kms_key.this[0].key_id : null
}

output "alias_name" {
  description = "Alias name of the KMS key, or null when disabled."
  value       = var.enabled ? aws_kms_alias.this[0].name : null
}
