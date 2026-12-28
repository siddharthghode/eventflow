output "vpc_id" {
  description = "VPC ID for EventFlow dev."
  value       = module.vpc.vpc_id
}

output "eks_cluster_name" {
  description = "EKS cluster name."
  value       = module.eks.cluster_name
}

output "eks_cluster_endpoint" {
  description = "EKS Kubernetes API server endpoint."
  value       = module.eks.cluster_endpoint
}

output "ecr_repository_urls" {
  description = "Private ECR repository URLs for backend and frontend."
  value       = module.ecr.repository_urls
}

output "rds_endpoint" {
  description = "Private RDS PostgreSQL endpoint."
  value       = module.rds.endpoint
}

output "rds_master_user_secret_arn" {
  description = "ARN of the AWS-managed Secrets Manager secret containing RDS credentials (no plaintext)."
  value       = module.rds.master_user_secret_arn
}

output "redis_primary_endpoint" {
  description = "Private ElastiCache Redis TLS endpoint (use rediss://)."
  value       = module.elasticache.primary_endpoint_address
}

output "msk_bootstrap_brokers_sasl_iam" {
  description = "MSK IAM TLS bootstrap brokers (null when enable_msk = false)."
  value       = module.msk.bootstrap_brokers_sasl_iam
}

output "irsa_role_arns" {
  description = "IRSA role ARNs for EventFlow workloads and cluster add-ons."
  value = {
    backend             = module.iam.backend_role_arn
    notification_worker = module.iam.notification_worker_role_arn
    outbox_relay        = module.iam.outbox_relay_role_arn
    alb_controller      = module.iam.alb_controller_role_arn
    ebs_csi             = module.iam.ebs_csi_role_arn
    external_secrets    = module.iam.external_secrets_role_arn
  }
}

output "secret_container_arns" {
  description = "Secrets Manager container ARNs (values populated out-of-band in Phase 14)."
  value       = module.secrets.secret_arns
}
