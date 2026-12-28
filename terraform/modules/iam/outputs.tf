output "backend_role_arn" {
  description = "IRSA role ARN for eventflow-backend."
  value       = aws_iam_role.backend.arn
}

output "notification_worker_role_arn" {
  description = "IRSA role ARN for eventflow-notification-worker (SES sender)."
  value       = aws_iam_role.notification_worker.arn
}

output "outbox_relay_role_arn" {
  description = "IRSA role ARN for eventflow-outbox-relay."
  value       = aws_iam_role.outbox_relay.arn
}

output "alb_controller_role_arn" {
  description = "IRSA role ARN for AWS Load Balancer Controller."
  value       = aws_iam_role.alb_controller.arn
}

output "ebs_csi_role_arn" {
  description = "IRSA role ARN for EBS CSI driver."
  value       = aws_iam_role.ebs_csi.arn
}

output "external_secrets_role_arn" {
  description = "IRSA role ARN for External Secrets Operator (Phase 14)."
  value       = aws_iam_role.external_secrets.arn
}
