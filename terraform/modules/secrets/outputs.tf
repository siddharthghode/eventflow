output "django_secret_arn" {
  description = "ARN of the Secrets Manager container for Django secrets."
  value       = aws_secretsmanager_secret.django.arn
}

output "app_secret_arn" {
  description = "ARN of the Secrets Manager container for additional application secrets."
  value       = aws_secretsmanager_secret.app.arn
}

output "secret_arns" {
  description = "All application secret ARNs created by this module."
  value = [
    aws_secretsmanager_secret.django.arn,
    aws_secretsmanager_secret.app.arn,
  ]
}
