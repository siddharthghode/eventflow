variable "name_prefix" {
  description = "Prefix for KMS alias naming."
  type        = string
}

variable "enabled" {
  description = "Create a customer-managed KMS key (incurs monthly KMS cost). When false, callers fall back to AWS-managed encryption keys."
  type        = bool
  default     = false
}

variable "description" {
  description = "Description of the KMS key."
  type        = string
  default     = "Customer-managed KMS key for EventFlow encryption at rest."
}

variable "deletion_window_in_days" {
  description = "Waiting period (7-30 days) before scheduled key deletion."
  type        = number
  default     = 30
}

variable "tags" {
  description = "Additional tags applied to the KMS key."
  type        = map(string)
  default     = {}
}
