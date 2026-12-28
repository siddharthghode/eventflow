variable "name_prefix" {
  description = "Prefix applied to ElastiCache resources."
  type        = string
}

variable "private_db_subnet_ids" {
  description = "Isolated private subnet IDs for ElastiCache."
  type        = list(string)
}

variable "security_group_id" {
  description = "Security group allowing port 6379 only from authorized EKS workloads."
  type        = string
}

variable "engine_version" {
  description = "Redis-compatible engine version."
  type        = string
  default     = "7.1"
}

variable "node_type" {
  description = "ElastiCache node class (use cache.t4g.micro for cost-conscious dev)."
  type        = string
  default     = "cache.t4g.micro"
}

variable "num_cache_clusters" {
  description = "Number of nodes in the replication group (1 for dev, >= 2 for HA prod)."
  type        = number
  default     = 1
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN for encryption at rest."
  type        = string
  default     = null
}

variable "tags" {
  description = "Additional tags applied to ElastiCache resources."
  type        = map(string)
  default     = {}
}
