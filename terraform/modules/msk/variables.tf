variable "enabled" {
  description = "Provision Amazon MSK (disabled by default in dev to avoid heavy always-on charges)."
  type        = bool
  default     = false
}

variable "name_prefix" {
  description = "Prefix applied to MSK resources."
  type        = string
}

variable "private_subnet_ids" {
  description = "Private application subnet IDs (minimum 2 AZs for MSK)."
  type        = list(string)
}

variable "security_group_id" {
  description = "Security group allowing port 9098 (IAM TLS) only from authorized EKS workloads."
  type        = string
}

variable "kafka_version" {
  description = "Apache Kafka version supported by MSK."
  type        = string
  default     = "3.7.x"
}

variable "number_of_broker_nodes" {
  description = "Total broker count (must be a multiple of the number of AZs; minimum 2 for 2-AZ)."
  type        = number
  default     = 2
}

variable "instance_type" {
  description = "MSK broker instance type (kafka.t3.small is the smallest cost-conscious option)."
  type        = string
  default     = "kafka.t3.small"
}

variable "ebs_volume_size_gb" {
  description = "EBS volume size per broker in GB."
  type        = number
  default     = 20
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN for encryption at rest (uses AWS-managed MSK key when null)."
  type        = string
  default     = null
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for MSK broker logs."
  type        = number
  default     = 14
}

variable "tags" {
  description = "Additional tags applied to MSK resources."
  type        = map(string)
  default     = {}
}
