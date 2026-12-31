# EventFlow AWS dev environment composition (configuration & validation ONLY).
# Do NOT run `terraform apply` during Phase 13.

locals {
  name_prefix  = "eventflow-${var.environment}"
  cluster_name = "${local.name_prefix}-eks"
}

module "kms" {
  source = "../../modules/kms"

  name_prefix = local.name_prefix
  enabled     = var.enable_kms_key
  description = "Customer-managed KMS key for EventFlow ${var.environment} encryption at rest."
  tags        = var.tags
}

module "vpc" {
  source = "../../modules/vpc"

  name_prefix              = local.name_prefix
  vpc_cidr                 = var.vpc_cidr
  availability_zones       = var.availability_zones
  public_subnet_cidrs      = var.public_subnet_cidrs
  private_app_subnet_cidrs = var.private_app_subnet_cidrs
  private_db_subnet_cidrs  = var.private_db_subnet_cidrs
  eks_cluster_name         = local.cluster_name
  enable_nat_gateway       = var.enable_nat_gateway
  single_nat_gateway       = var.single_nat_gateway
  tags                     = var.tags
}

module "ecr" {
  source = "../../modules/ecr"

  repository_names = ["eventflow-backend", "eventflow-frontend"]
  kms_key_arn      = module.kms.key_arn
  tags             = var.tags
}

module "app_storage" {
  source = "../../modules/s3"

  bucket_name       = var.app_storage_bucket_name
  enable_versioning = true
  kms_key_arn       = module.kms.key_arn
  tags              = merge(var.tags, { Purpose = "application-storage" })
}

module "backups" {
  count  = var.enable_backup_bucket ? 1 : 0
  source = "../../modules/s3"

  bucket_name       = var.backup_bucket_name
  enable_versioning = true
  kms_key_arn       = module.kms.key_arn
  expiration_days   = 90
  tags              = merge(var.tags, { Purpose = "backups" })
}

module "eks" {
  source = "../../modules/eks"

  cluster_name                 = local.cluster_name
  kubernetes_version           = var.eks_version
  private_subnet_ids           = module.vpc.private_app_subnet_ids
  node_security_group_id       = module.vpc.eks_nodes_security_group_id
  kms_key_arn                  = module.kms.key_arn
  endpoint_public_access       = var.eks_endpoint_public_access
  endpoint_public_access_cidrs = var.eks_endpoint_public_access_cidrs
  node_instance_types          = var.eks_node_instance_types
  node_min_size                = var.eks_node_min_size
  node_desired_size            = var.eks_node_desired_size
  node_max_size                = var.eks_node_max_size
  tags                         = var.tags
}

module "rds" {
  source = "../../modules/rds"

  name_prefix             = local.name_prefix
  private_db_subnet_ids   = module.vpc.private_db_subnet_ids
  security_group_id       = module.vpc.rds_security_group_id
  instance_class          = var.rds_instance_class
  allocated_storage_gb    = var.rds_allocated_storage_gb
  multi_az                = var.rds_multi_az
  backup_retention_period = var.rds_backup_retention_period
  kms_key_arn             = module.kms.key_arn
  deletion_protection     = var.deletion_protection
  skip_final_snapshot     = !var.deletion_protection
  tags                    = var.tags
}

module "elasticache" {
  source = "../../modules/elasticache"

  name_prefix           = local.name_prefix
  private_db_subnet_ids = module.vpc.private_db_subnet_ids
  security_group_id     = module.vpc.elasticache_security_group_id
  node_type             = var.redis_node_type
  num_cache_clusters    = var.redis_num_cache_clusters
  kms_key_arn           = module.kms.key_arn
  tags                  = var.tags
}

module "msk" {
  source = "../../modules/msk"

  enabled                = var.enable_msk
  name_prefix            = local.name_prefix
  private_subnet_ids     = module.vpc.private_app_subnet_ids
  security_group_id      = module.vpc.msk_security_group_id
  number_of_broker_nodes = var.msk_broker_count
  instance_type          = var.msk_instance_type
  kms_key_arn            = module.kms.key_arn
  tags                   = var.tags
}

module "secrets" {
  source = "../../modules/secrets"

  name_prefix = "eventflow/${var.environment}"
  kms_key_arn = module.kms.key_arn
  tags        = var.tags
}

module "iam" {
  source = "../../modules/iam"

  name_prefix                    = local.name_prefix
  aws_region                     = var.aws_region
  oidc_provider_arn              = module.eks.oidc_provider_arn
  oidc_issuer_url                = module.eks.oidc_issuer_url
  ses_from_identity_arn          = var.ses_from_identity_arn
  enable_app_s3_policy           = true
  app_s3_bucket_arn              = module.app_storage.bucket_arn
  enable_msk_policy              = var.enable_msk
  msk_cluster_arn                = var.enable_msk ? module.msk.cluster_arn : ""
  enable_external_secrets_policy = true
  kms_key_arn                    = module.kms.key_arn
  secret_arns = compact(concat(
    module.secrets.secret_arns,
    [module.rds.master_user_secret_arn]
  ))
  tags = var.tags
}
