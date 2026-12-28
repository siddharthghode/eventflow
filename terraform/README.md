# EventFlow Terraform & AWS Infrastructure (Phase 13)

> **Phase 13 is configuration and offline validation only.** Do **not** run `terraform apply`, `terraform destroy`, or create AWS resources without explicit approval and a cost review (see [docs/aws-cost-estimation.md](../docs/aws-cost-estimation.md)).

Default AWS region: **`ap-south-1`** (Mumbai). Existing local Kind, Helm, and Argo CD workflows remain unchanged.

## 1. Core concepts explained simply

| Concept | What it is |
|---|---|
| **Infrastructure as Code (IaC)** | Defining VPCs, EKS, databases, IAM, and buckets in version-controlled code instead of clicking in the AWS Console. |
| **Provider** | Plugin Terraform uses to talk to an API (here `hashicorp/aws ~> 5.95` and `hashicorp/tls ~> 4.0`). |
| **Resource** | A single cloud object managed by Terraform (e.g., `aws_vpc`, `aws_eks_cluster`, `aws_db_instance`). |
| **Module** | A reusable folder of Terraform files with inputs (`variables.tf`), logic (`main.tf`), and outputs (`outputs.tf`). |
| **State file** | JSON mapping your Terraform code to real AWS resource IDs. Never commit state files to Git. |
| **Remote state & lockfile** | Storing state in a versioned, encrypted **S3 bucket** with Terraform `>= 1.10` native lockfiles (`use_lockfile = true`) so two people cannot corrupt state simultaneously (no DynamoDB table required). |
| **`terraform plan`** | Read-only preview of what Terraform would create, update, or destroy against real AWS. |
| **`terraform apply`** | Executes the changes (can incur real AWS charges!). |
| **`terraform destroy`** | Permanently deletes managed resources (risks data loss if deletion protection is off). |
| **IAM & IRSA** | IAM controls permissions. **IRSA** (IAM Roles for Service Accounts) lets a specific Kubernetes ServiceAccount obtain short-lived AWS credentials via EKS OIDC — zero long-lived access keys. |
| **Public vs. private subnets** | Public subnets route to an **Internet Gateway** (for ALB and optional NAT). Private subnets have no direct inbound internet access (EKS workers, MSK). Isolated DB subnets have **no internet route at all** (RDS, ElastiCache). |
| **Security groups** | Stateful virtual firewalls controlling allowed ports/sources. EventFlow DB, Redis, and MSK allow ingress **only** from the EKS worker nodes security group. |
| **NAT Gateway** | Managed outbound-only gateway letting private subnets pull images or reach AWS APIs (`ap-south-1`) without exposing them inbound. **Incurs ongoing hourly + data-processing charges.** |

## 2. Directory layout

```text
terraform/
├── bootstrap/                 # Separate root module: versioned, encrypted S3 state bucket
├── environments/
│   └── dev/                   # Root module composing all dev AWS infrastructure
│       ├── main.tf
│       ├── variables.tf
│       ├── outputs.tf
│       ├── versions.tf
│       ├── backend.tf.example # Uses S3 native lockfile (`use_lockfile = true`, no DynamoDB)
│       └── terraform.tfvars.example
├── modules/
│   ├── vpc/                   # Dedicated VPC, public/private/DB subnets, SGs, optional NAT
│   ├── eks/                   # Private EKS cluster, OIDC/IRSA, managed node group, gp3 EBS
│   ├── ecr/                   # Private immutable repos (backend, frontend), scan-on-push
│   ├── rds/                   # Private PostgreSQL, AWS-managed Secrets Manager password
│   ├── elasticache/           # Private Redis-compatible cache, TLS + encryption at rest
│   ├── msk/                   # Optional private MSK (IAM TLS auth, disabled by default in dev)
│   ├── s3/                    # Hardened S3 buckets (public block, TLS-only, lifecycle)
│   ├── iam/                   # Least-privilege IRSA roles (SES send ONLY on worker)
│   ├── kms/                   # Optional customer-managed KMS key with rotation
│   └── secrets/               # Empty Secrets Manager containers (values set out-of-band)
├── scripts/
│   └── validate.sh            # Safe offline validation (fmt, init -backend=false, validate)
└── README.md
```

## 3. Traffic flows & NAT Gateway trade-offs

```text
Internet ──► ALB (public subnets, :443)
                │
                ▼
         EKS Worker Nodes (private-app subnets, NO public IPs)
           ├──► RDS PostgreSQL (private-db subnets, :5432, SG = EKS nodes only)
           ├──► ElastiCache Redis (private-db subnets, :6379 TLS, SG = EKS nodes only)
           ├──► Optional MSK Kafka (private-app subnets, :9098 IAM TLS, SG = EKS nodes only)
           └──► Outbound AWS APIs / ECR / SES (via optional NAT Gateway OR VPC Endpoints)
```

Because **NAT Gateway charges hourly even when idle**, `enable_nat_gateway` defaults to `false` in `dev`.

- **Trade-off when `enable_nat_gateway = false`:** Private EKS worker nodes **cannot** pull container images from public registries, reach ECR/STS/SES/CloudWatch/Secrets Manager, or join the cluster cleanly unless you add **VPC Endpoints** (S3 Gateway endpoint is free; ECR/STS/Logs/Secrets Manager/SES interface endpoints are billed per AZ/hour) or temporarily enable a single NAT Gateway (`enable_nat_gateway = true`, `single_nat_gateway = true`).
- **Never** bypass NAT cost by placing RDS, ElastiCache, or MSK in public subnets or opening `0.0.0.0/0` security group rules.

## 4. ElastiCache & Django integration (for Phase 14)

- ElastiCache enables TLS (`transit_encryption_enabled = true`, `transit_encryption_mode = "required"`).
- When deploying to EKS in Phase 14, set `REDIS_URL=rediss://<primary_endpoint_address>:6379/0` (note **`rediss://`** with double `s` for TLS).
- Django's summary count cache (`eventflow:notification-summary:v1:tenant:*`) and atomic Lua rate limiter (`eventflow:rate-limit:v1:tenant:*`) already support `rediss://` in `config/settings/development.py`.

## 5. Amazon MSK notes

- Minimum 2-AZ broker topology is `number_of_broker_nodes = 2` (1 per AZ) with `kafka.t3.small` (smallest option). Production should use **3 brokers across 3 AZs**.
- Client auth uses **IAM (`SASL_SSL` on port `9098`)** with `unauthenticated = false`, TLS in transit, and encryption at rest.
- Note: `kafka-python` does not implement AWS MSK IAM OAuth token signing natively out of the box; Phase 14 must add `aws-msk-iam-sasl-signer-python` (or an IAM auth token provider) before switching `outbox-relay` / `notification-worker` to MSK. Until then, self-hosted KRaft Kafka inside EKS remains the low-cost fallback.
- `enable_msk` defaults to **`false`** in `dev` to prevent substantial always-on charges.

## 6. Safe offline validation commands (Phase 13)

Run separately for each independent root module (zero AWS credentials required, zero AWS resources created):

```bash
# Format check across all Terraform files
terraform fmt -recursive -check terraform/

# Validate bootstrap root module
terraform -chdir=terraform/bootstrap init -backend=false
terraform -chdir=terraform/bootstrap validate

# Validate dev environment root module
terraform -chdir=terraform/environments/dev init -backend=false
terraform -chdir=terraform/environments/dev validate

# Or run the bundled script (also runs tflint and checkov when installed)
./terraform/scripts/validate.sh
```

> **Note:** `terraform.tfvars` and `backend.tf` are intentionally ignored by Git. Copy the `.example` files only when authorized to bootstrap/deploy in Phase 14.

## 7. Future bootstrap & ECR workflow (NOT run in Phase 13)

1. Authorize AWS billing and configure an IAM Identity Center / temporary SSO session.
2. Run `terraform/bootstrap` to create the S3 state bucket (with `use_lockfile = true`).
3. Copy `environments/dev/backend.tf.example` → `backend.tf` and `terraform.tfvars.example` → `terraform.tfvars`, filling in real bucket names locally.
4. Push immutable commit-SHA images from CI/CD to ECR (`eventflow-backend:<sha>`, `eventflow-frontend:<sha>`).
5. Populate empty Secrets Manager containers (`eventflow/dev/django`, `eventflow/dev/app`) out-of-band.
6. Run `terraform plan` and review the full diff + cost estimate before ever running `terraform apply`.

For the full Phase 14 EKS deployment workflow, IRSA integration, External Secrets Operator, ALB/Route53/ACM setup, and dependency-ordered cleanup guide, see [docs/aws-deployment.md](../docs/aws-deployment.md) and [docs/aws-security.md](../docs/aws-security.md).
