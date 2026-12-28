variable "cluster_name" {
  description = "Name of the Amazon EKS cluster."
  type        = string
}

variable "kubernetes_version" {
  description = "Kubernetes control-plane version for EKS."
  type        = string
  default     = "1.32"
}

variable "private_subnet_ids" {
  description = "Private application subnet IDs for EKS worker nodes and control-plane ENIs."
  type        = list(string)
}

variable "node_security_group_id" {
  description = "Additional security group ID attached to worker nodes (used in RDS/Redis/MSK rules)."
  type        = string
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN for Kubernetes secrets encryption and CloudWatch log encryption."
  type        = string
  default     = null
}

variable "endpoint_public_access" {
  description = "Enable EKS public API endpoint (restrict with public_access_cidrs; never leave 0.0.0.0/0 in prod)."
  type        = bool
  default     = false
}

variable "endpoint_public_access_cidrs" {
  description = "Allowed IPv4 CIDRs when endpoint_public_access is true."
  type        = list(string)
  default     = []
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention in days for EKS control-plane logs."
  type        = number
  default     = 14
}

variable "node_instance_types" {
  description = "EC2 instance types for the managed node group."
  type        = list(string)
  default     = ["t3.medium"]
}

variable "node_disk_size_gb" {
  description = "Root EBS volume size (GB) per worker node."
  type        = number
  default     = 30
}

variable "node_min_size" {
  description = "Minimum worker node count."
  type        = number
  default     = 1
}

variable "node_desired_size" {
  description = "Desired worker node count."
  type        = number
  default     = 2
}

variable "node_max_size" {
  description = "Maximum worker node count."
  type        = number
  default     = 4
}

variable "tags" {
  description = "Additional tags applied to EKS resources."
  type        = map(string)
  default     = {}
}
