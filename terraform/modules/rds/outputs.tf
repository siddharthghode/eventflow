output "endpoint" {
  description = "RDS PostgreSQL endpoint (hostname:port)."
  value       = aws_db_instance.this.endpoint
}

output "address" {
  description = "RDS PostgreSQL hostname."
  value       = aws_db_instance.this.address
}

output "port" {
  description = "RDS PostgreSQL port."
  value       = aws_db_instance.this.port
}

output "master_user_secret_arn" {
  description = "ARN of the AWS-managed Secrets Manager secret holding PostgreSQL credentials."
  value       = try(aws_db_instance.this.master_user_secret[0].secret_arn, null)
}
