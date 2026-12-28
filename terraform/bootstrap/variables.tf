variable "aws_region" {
  description = "AWS region for the Terraform state bucket."
  type        = string
  default     = "ap-south-1"
}

variable "environment" {
  description = "Environment label applied to bootstrap resources."
  type        = string
  default     = "shared"
}

variable "state_bucket_name" {
  description = "Globally unique S3 bucket name for Terraform remote state (do not use real account IDs in Git)."
  type        = string
  default     = "eventflow-tfstate-example-replace-me"
}

variable "enable_kms_encryption" {
  description = "Use a customer-managed KMS key for state encryption (extra monthly KMS charge). Defaults to AES256 (SSE-S3)."
  type        = bool
  default     = false
}

variable "noncurrent_version_expiration_days" {
  description = "Days to retain old Terraform state versions before expiration."
  type        = number
  default     = 90
}

variable "tags" {
  description = "Additional tags applied to bootstrap resources."
  type        = map(string)
  default     = {}
}
