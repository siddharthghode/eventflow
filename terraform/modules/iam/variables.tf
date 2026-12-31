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

variable "enable_app_s3_policy" {
  description = "Attach the app S3 bucket policy to the backend IRSA role (known at plan time)."
  type        = bool
  default     = false
}

variable "app_s3_bucket_arn" {
  description = "Optional application S3 bucket ARN accessible by backend."
  type        = string
  default     = ""
}

variable "enable_msk_policy" {
  description = "Attach MSK IAM policies to worker and outbox relay IRSA roles (known at plan time)."
  type        = bool
  default     = false
}

variable "msk_cluster_arn" {
  description = "Optional Amazon MSK cluster ARN for IAM-authenticated Kafka clients."
  type        = string
  default     = ""
}

variable "enable_external_secrets_policy" {
  description = "Attach Secrets Manager read policy to External Secrets Operator IRSA role (known at plan time)."
  type        = bool
  default     = false
}

variable "secret_arns" {
  description = "List of Secrets Manager ARNs readable by External Secrets Operator (Phase 14)."
  type        = list(string)
  default     = []
}

variable "kms_key_arn" {
  description = "Optional customer-managed KMS key ARN used to encrypt secrets read by External Secrets Operator."
  type        = string
  default     = null
}

variable "tags" {
  description = "Additional tags applied to IAM roles."
  type        = map(string)
  default     = {}
}
