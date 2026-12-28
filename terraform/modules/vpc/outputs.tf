output "vpc_id" {
  description = "ID of the EventFlow VPC."
  value       = aws_vpc.this.id
}

output "vpc_cidr" {
  description = "CIDR block of the EventFlow VPC."
  value       = aws_vpc.this.cidr_block
}

output "public_subnet_ids" {
  description = "IDs of the public subnets."
  value       = aws_subnet.public[*].id
}

output "private_app_subnet_ids" {
  description = "IDs of the private application subnets."
  value       = aws_subnet.private_app[*].id
}

output "private_db_subnet_ids" {
  description = "IDs of the isolated private database subnets."
  value       = aws_subnet.private_db[*].id
}

output "eks_nodes_security_group_id" {
  description = "Security group ID attached to EKS worker nodes."
  value       = aws_security_group.eks_nodes.id
}

output "alb_security_group_id" {
  description = "Security group ID for the Application Load Balancer."
  value       = aws_security_group.alb.id
}

output "rds_security_group_id" {
  description = "Security group ID for RDS PostgreSQL."
  value       = aws_security_group.rds.id
}

output "elasticache_security_group_id" {
  description = "Security group ID for ElastiCache Redis."
  value       = aws_security_group.elasticache.id
}

output "msk_security_group_id" {
  description = "Security group ID for Amazon MSK."
  value       = aws_security_group.msk.id
}
