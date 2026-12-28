output "primary_endpoint_address" {
  description = "Primary endpoint address for Redis writes/reads (use rediss:// when transit encryption is enabled)."
  value       = aws_elasticache_replication_group.this.primary_endpoint_address
}

output "reader_endpoint_address" {
  description = "Reader endpoint address (when replicas > 0)."
  value       = aws_elasticache_replication_group.this.reader_endpoint_address
}

output "port" {
  description = "Redis TLS port."
  value       = aws_elasticache_replication_group.this.port
}
