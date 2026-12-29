variable "aws_region" {
  description = "AWS region for the EventFlow dev environment."
  type        = string
  default     = "ap-south-1"
}

variable "environment" {
  description = "Environment name."
  type        = string
  default     = "dev"
}

variable "vpc_cidr" {
  description = "Non-overlapping IPv4 CIDR block for the EventFlow dev VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "availability_zones" {
  description = "Availability zones in ap-south-1."
  type        = list(string)
  default     = ["ap-south-1a", "ap-south-1b"]
}

variable "public_subnet_cidrs" {
  description = "Public subnet CIDRs (one per AZ)."
  type        = list(string)
  default     = ["10.20.0.0/24", "10.20.1.0/24"]
}

variable "private_app_subnet_cidrs" {
  description = "Private application subnet CIDRs for EKS nodes and optional MSK."
  type        = list(string)
  default     = ["10.20.10.0/24", "10.20.11.0/24"]
}

variable "private_db_subnet_cidrs" {
  description = "Isolated private database subnet CIDRs for RDS and ElastiCache."
  type        = list(string)
  default     = ["10.20.20.0/24", "10.20.21.0/24"]
}

variable "enable_nat_gateway" {
  description = "Enable NAT Gateway for private subnet egress (incurs ongoing charges; false by default in dev)."
  type        = bool
  default     = false
}

variable "single_nat_gateway" {
  description = "Share one NAT Gateway across AZs when enabled to lower dev cost."
  type        = bool
  default     = true
}

variable "enable_kms_key" {
  description = "Create a customer-managed KMS key (false uses free AWS-managed keys in dev)."
  type        = bool
  default     = false
}

variable "eks_version" {
  description = "Amazon EKS Kubernetes version."
  type        = string
  default     = "1.37"
}

variable "eks_endpoint_public_access" {
  description = "Enable restricted public EKS API endpoint (keep false or restrict CIDRs tightly)."
  type        = bool
  default     = false
}

variable "eks_endpoint_public_access_cidrs" {
  description = "Allowed IPv4 CIDRs when eks_endpoint_public_access is true."
  type        = list(string)
  default     = []
}

variable "eks_node_instance_types" {
  description = "Managed node group EC2 instance types (c7i-flex.large is x86_64 and AWS Free Plan eligible in ap-south-1)."
  type        = list(string)
  default     = ["c7i-flex.large"]
}

variable "eks_node_min_size" {
  description = "Minimum worker node count."
  type        = number
  default     = 1
}

variable "eks_node_desired_size" {
  description = "Desired worker node count."
  type        = number
  default     = 2
}

variable "eks_node_max_size" {
  description = "Maximum worker node count."
  type        = number
  default     = 4
}

variable "rds_instance_class" {
  description = "RDS PostgreSQL instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "rds_allocated_storage_gb" {
  description = "Initial RDS gp3 storage (GB)."
  type        = number
  default     = 20
}

variable "rds_multi_az" {
  description = "Enable Multi-AZ standby for RDS PostgreSQL (recommended for prod)."
  type        = bool
  default     = false
}

variable "rds_backup_retention_period" {
  description = "Automated backup retention period in days (0 disables automated backups, required on AWS Free Plan accounts; use 7+ in prod)."
  type        = number
  default     = 0
}

variable "redis_node_type" {
  description = "ElastiCache Redis node type."
  type        = string
  default     = "cache.t4g.micro"
}

variable "redis_num_cache_clusters" {
  description = "Number of Redis nodes (1 for dev, >= 2 for HA prod)."
  type        = number
  default     = 1
}

variable "enable_msk" {
  description = "Enable managed Amazon MSK (disabled by default in dev due to always-on broker cost)."
  type        = bool
  default     = false
}

variable "msk_instance_type" {
  description = "MSK broker instance type when enable_msk is true."
  type        = string
  default     = "kafka.t3.small"
}

variable "msk_broker_count" {
  description = "Total MSK broker count when enable_msk is true (multiple of AZ count)."
  type        = number
  default     = 2
}

variable "app_storage_bucket_name" {
  description = "Globally unique S3 bucket name for optional application storage."
  type        = string
  default     = "eventflow-dev-app-storage-example-replace-me"
}

variable "backup_bucket_name" {
  description = "Globally unique S3 bucket name for optional backups."
  type        = string
  default     = "eventflow-dev-backups-example-replace-me"
}

variable "enable_backup_bucket" {
  description = "Create the optional backup S3 bucket."
  type        = bool
  default     = true
}

variable "ses_from_identity_arn" {
  description = "Optional verified SES sender identity ARN (no real account ID in examples)."
  type        = string
  default     = ""
}

variable "deletion_protection" {
  description = "Protect stateful resources like RDS from accidental deletion (true recommended in prod)."
  type        = bool
  default     = false
}

variable "tags" {
  description = "Additional tags applied to all dev environment resources."
  type        = map(string)
  default     = {}
}
