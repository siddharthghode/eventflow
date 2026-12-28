variable "name_prefix" {
  description = "Prefix for Secrets Manager secret names."
  type        = string
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN for Secrets Manager encryption (uses AWS-managed key when null)."
  type        = string
  default     = null
}

variable "recovery_window_in_days" {
  description = "Recovery window (7-30 days) before permanent deletion."
  type        = number
  default     = 7
}

variable "tags" {
  description = "Additional tags applied to Secrets Manager containers."
  type        = map(string)
  default     = {}
}
