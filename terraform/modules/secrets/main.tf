# Secret containers only — NEVER place actual passwords, API keys, or Django
# secret keys in Terraform files, state, tfvars, outputs, or Git.
# Populate values out-of-band during Phase 14 (AWS CLI / Console / ESO workflow).
# PostgreSQL master credentials are managed automatically by RDS
# (`manage_master_user_password = true`) and referenced via RDS output ARN.

resource "aws_secretsmanager_secret" "django" {
  name                    = "${var.name_prefix}/django"
  description             = "Django runtime secrets (DJANGO_SECRET_KEY, optional METRICS_AUTH_TOKEN). Populate out-of-band."
  kms_key_id              = var.kms_key_arn
  recovery_window_in_days = var.recovery_window_in_days
  tags                    = var.tags
}

resource "aws_secretsmanager_secret" "app" {
  name                    = "${var.name_prefix}/app"
  description             = "Additional EventFlow application secrets (e.g., SES sender config). Populate out-of-band."
  kms_key_id              = var.kms_key_arn
  recovery_window_in_days = var.recovery_window_in_days
  tags                    = var.tags
}
