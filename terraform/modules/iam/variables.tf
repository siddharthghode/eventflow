variable "name_prefix" {
  description = "Prefix applied to IAM roles and policies."
  type        = string
}

variable "aws_region" {
  description = "AWS region used to scope SES and Secrets Manager permissions."
  type        = string
}

variable "oidc_provider_arn" {
  description = "EKS IAM OIDC provider ARN."
  type        = string
}

variable "oidc_issuer_url" {
  description = "EKS OIDC issuer URL without https:// prefix."
  type        = string
}

variable "app_namespace" {
  description = "Kubernetes namespace running EventFlow workloads."
  type        = string
  default     = "eventflow"
}

variable "ses_from_identity_arn" {
  description = "Optional verified SES identity ARN allowed to send emails (restricts notification-worker scope)."
  type        = string
  default     = ""
}

variable "app_s3_bucket_arn" {
  description = "Optional application S3 bucket ARN accessible by backend."
  type        = string
  default     = ""
}

variable "msk_cluster_arn" {
  description = "Optional Amazon MSK cluster ARN for IAM-authenticated Kafka clients."
  type        = string
  default     = ""
}

variable "secret_arns" {
  description = "List of Secrets Manager ARNs readable by External Secrets Operator (Phase 14)."
  type        = list(string)
  default     = []
}

variable "tags" {
  description = "Additional tags applied to IAM roles."
  type        = map(string)
  default     = {}
}
