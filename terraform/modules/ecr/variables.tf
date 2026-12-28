variable "repository_names" {
  description = "Private ECR repository names to create."
  type        = list(string)
  default     = ["eventflow-backend", "eventflow-frontend"]
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN for ECR encryption. Uses AES256 when null."
  type        = string
  default     = null
}

variable "max_image_count" {
  description = "Maximum number of tagged images retained by lifecycle policy."
  type        = number
  default     = 20
}

variable "tags" {
  description = "Additional tags applied to ECR repositories."
  type        = map(string)
  default     = {}
}
