variable "name_prefix" {
  description = "Prefix applied to RDS resources."
  type        = string
}

variable "private_db_subnet_ids" {
  description = "Isolated private database subnet IDs."
  type        = list(string)
}

variable "security_group_id" {
  description = "Security group allowing port 5432 only from authorized EKS workloads."
  type        = string
}

variable "engine_version" {
  description = "PostgreSQL engine major/minor version."
  type        = string
  default     = "16.16"
}

variable "instance_class" {
  description = "RDS instance class (use db.t4g.micro for cost-conscious dev)."
  type        = string
  default     = "db.t4g.micro"
}

variable "allocated_storage_gb" {
  description = "Initial allocated gp3 storage in GB."
  type        = number
  default     = 20
}

variable "max_allocated_storage_gb" {
  description = "Maximum storage autoscaling limit in GB."
  type        = number
  default     = 50
}

variable "database_name" {
  description = "Initial PostgreSQL database name."
  type        = string
  default     = "eventflow"
}

variable "master_username" {
  description = "PostgreSQL master username (password is AWS-managed via Secrets Manager)."
  type        = string
  default     = "eventflow"
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN for storage encryption (uses AWS-managed RDS key when null)."
  type        = string
  default     = null
}

variable "multi_az" {
  description = "Enable Multi-AZ standby (doubles RDS cost; recommended for production)."
  type        = bool
  default     = false
}

variable "backup_retention_period" {
  description = "Automated backup retention period in days."
  type        = number
  default     = 7
}

variable "deletion_protection" {
  description = "Protect the RDS instance from accidental deletion (enable in production)."
  type        = bool
  default     = false
}

variable "skip_final_snapshot" {
  description = "Skip final snapshot on destroy (must be false in production)."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Additional tags applied to RDS resources."
  type        = map(string)
  default     = {}
}
