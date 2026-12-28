output "cluster_arn" {
  description = "ARN of the Amazon MSK cluster, or null when disabled."
  value       = var.enabled ? aws_msk_cluster.this[0].arn : null
}

output "bootstrap_brokers_sasl_iam" {
  description = "TLS IAM-authenticated bootstrap broker string, or null when disabled."
  value       = var.enabled ? aws_msk_cluster.this[0].bootstrap_brokers_sasl_iam : null
}
