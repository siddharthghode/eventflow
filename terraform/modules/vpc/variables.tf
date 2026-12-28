variable "name_prefix" {
  description = "Prefix applied to VPC resources (for example, eventflow-dev)."
  type        = string
}

variable "vpc_cidr" {
  description = "Non-overlapping IPv4 CIDR block for the EventFlow VPC."
  type        = string
}

variable "availability_zones" {
  description = "List of availability zones (minimum 2 recommended for EKS/RDS/ElastiCache)."
  type        = list(string)

  validation {
    condition     = length(var.availability_zones) >= 2
    error_message = "Specify at least 2 availability zones."
  }
}

variable "public_subnet_cidrs" {
  description = "Public subnet CIDRs, one per availability zone."
  type        = list(string)
}

variable "private_app_subnet_cidrs" {
  description = "Private application subnet CIDRs (EKS worker nodes, optional MSK), one per AZ."
  type        = list(string)
}

variable "private_db_subnet_cidrs" {
  description = "Isolated private database subnet CIDRs (RDS PostgreSQL, ElastiCache), one per AZ."
  type        = list(string)
}

variable "eks_cluster_name" {
  description = "EKS cluster name used for AWS Load Balancer Controller subnet discovery tags."
  type        = string
}

variable "enable_nat_gateway" {
  description = "Provision NAT Gateway(s) for private subnet egress. Incurs ongoing hourly + data processing charges."
  type        = bool
  default     = false
}

variable "single_nat_gateway" {
  description = "When NAT is enabled, share one NAT Gateway across AZs to reduce dev cost (less resilient for prod)."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Additional tags applied to VPC resources."
  type        = map(string)
  default     = {}
}
