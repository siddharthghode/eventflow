variable "bucket_name" {
  description = "Globally unique S3 bucket name."
  type        = string
}

variable "enable_versioning" {
  description = "Enable S3 object versioning."
  type        = bool
  default     = true
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN for SSE-KMS encryption. Uses AES256 (SSE-S3) when null."
  type        = string
  default     = null
}

variable "expiration_days" {
  description = "Optional lifecycle expiration in days for current object versions (null disables expiration)."
  type        = number
  default     = null
}

variable "noncurrent_version_expiration_days" {
  description = "Days to keep noncurrent versions before expiration."
  type        = number
  default     = 30
}

variable "force_destroy" {
  description = "Allow Terraform to destroy non-empty buckets (keep false for important data)."
  type        = bool
  default     = false
}

variable "tags" {
  description = "Additional tags applied to the S3 bucket."
  type        = map(string)
  default     = {}
}
