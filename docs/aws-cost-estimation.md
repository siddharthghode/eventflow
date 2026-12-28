# AWS Cost Estimation Guide (EventFlow — `ap-south-1`)

> **Important:** Exact AWS prices change by region, instance generation, savings plans, and free-tier eligibility. This guide intentionally **does not invent dollar figures**. Always verify current prices in the official [AWS Pricing Calculator](https://calculator.aws/) for region **Asia Pacific (Mumbai) `ap-south-1`** before running `terraform apply`.

## 1. Cost categories & always-on vs. usage-based billing

| AWS Service | Always-on while provisioned? | Primary billing drivers | Dev default in Terraform |
|---|---|---|---|
| **EKS Control Plane** | **Yes** (flat hourly per cluster) | Cluster hours (+ extended-support surcharge for EOL K8s versions) | `1` cluster (`1.32`) |
| **EC2 Worker Nodes** | **Yes** (per running node) | Instance type (`t3.medium`, etc.), count, OS | `min=1, desired=2, max=4` (`t3.medium`) |
| **EBS Storage (`gp3`)** | **Yes** (per provisioned GB) | Root node disks + PVCs + snapshots | `30 GB` gp3 per node |
| **NAT Gateway** | **Yes** (per AZ-hour + per GB) | Hourly charge **even at 0 traffic** + data processed | **`false` (disabled)** |
| **Application Load Balancer (ALB)** | **Yes** (per ALB-hour + LCU) | Hourly charge + Load Balancer Capacity Units (LCUs) | Created only when Ingress/LBC is deployed (Phase 14) |
| **RDS PostgreSQL** | **Yes** (while running) | Instance class (`db.t4g.micro`), Multi-AZ (`2×` cost), `gp3` storage, backup storage above DB size | Single-AZ `db.t4g.micro`, `20 GB` |
| **ElastiCache (Redis)** | **Yes** | Node class (`cache.t4g.micro`), node count (HA doubles cost) | `1` node `cache.t4g.micro` |
| **Amazon MSK** | **Yes** (major cost driver) | Broker instance (`kafka.t3.small`+), broker count (`2–3+`), EBS storage, data transfer | **`false` (disabled)** |
| **Amazon S3** | Storage-based | GB stored, request counts, lifecycle transitions, replication | App + optional backups + TF state (small) |
| **AWS KMS** | **Yes** (for CMKs only) | Monthly charge **per customer-managed key** + API request charges *(AWS-managed keys have no monthly CMK fee)* | **`false` (uses free AWS-managed keys)** |
| **Secrets Manager** | **Yes** (per secret/month) | Active secrets + API calls (RDS managed password adds 1 secret) | `2` containers + `1` RDS-managed secret |
| **CloudWatch Logs** | Storage + ingestion | GB ingested (`api`, `audit`, `scheduler`, RDS, MSK logs) + GB retained | `14`-day retention cap |
| **Data Transfer** | Usage-based | **Cross-AZ traffic**, NAT processing, internet egress (`ap-south-1` egress rates) | Minimize cross-AZ chatty traffic |

## 2. Substantial always-on cost warnings

Even with **zero application traffic**, the following resources continuously accrue hourly charges until deleted:
1. **EKS control plane**
2. **EC2 worker nodes** (until scaled to `0` or deleted)
3. **Amazon MSK** (often the single largest cost driver for small Kafka projects)
4. **NAT Gateway** (billed per hour per AZ even when idle)
5. **RDS PostgreSQL** & **ElastiCache Redis** (especially with Multi-AZ enabled)
6. **Application Load Balancer** (once created by AWS Load Balancer Controller)

## 3. How to verify exact current pricing

1. Open [AWS Pricing Calculator](https://calculator.aws/).
2. Select region **Asia Pacific (Mumbai) `ap-south-1`**.
3. Add services matching [terraform/environments/dev/terraform.tfvars.example](../terraform/environments/dev/terraform.tfvars.example):
   - Amazon EKS (`1` cluster) + EC2 (`t3.medium`, `2` instances, `30 GB` gp3 EBS each)
   - RDS for PostgreSQL (`db.t4g.micro`, Single-AZ, `20 GB` gp3, `7`-day backups)
   - ElastiCache for Redis (`cache.t4g.micro`, `1` node)
   - Optional: VPC NAT Gateway (`1` vs `2`), Application Load Balancer, Amazon MSK (`2 × kafka.t3.small`, `20 GB` each)
   - CloudWatch Logs (estimate ingestion GB/month), Secrets Manager (`3` secrets), KMS (`0` vs `1` CMK), ECR storage, S3 storage
4. Export and compare **with** and **without** MSK and NAT Gateway before deciding what to provision.

## 4. Cost-conscious learning strategy vs. production architecture

| Dimension | Learning / Dev (minimum spend) | Production Architecture |
|---|---|---|
| **Local dev** | Run **Kind + Helm + Argo CD + monitoring locally** ($0 AWS!) | N/A |
| **Kafka** | `enable_msk = false` (use single-node KRaft Kafka pod inside EKS if testing AWS briefly) | `enable_msk = true`, `3` brokers across `3` AZs, IAM TLS auth |
| **NAT Gateway** | `enable_nat_gateway = false` (or `single_nat_gateway = true` only during active sessions, then destroy) | `enable_nat_gateway = true`, `single_nat_gateway = false` (1 NAT per AZ for HA) |
| **RDS PostgreSQL** | `db.t4g.micro`, Single-AZ, `deletion_protection = false` | Larger Graviton (`db.r7g`/`db.m7g`), **Multi-AZ**, `deletion_protection = true`, `skip_final_snapshot = false` |
| **ElastiCache** | `1 × cache.t4g.micro` | `>= 2` nodes, Multi-AZ + automatic failover |
| **KMS** | `enable_kms_key = false` (AWS-managed keys) | `enable_kms_key = true` (CMK with automatic annual rotation) |
| **EKS Nodes** | `1–2 × t3.medium` Spot/On-Demand, **destroy after demo** | Multi-AZ On-Demand baseline + Karpenter Spot burst for workers |
| **CloudWatch Logs** | Short retention (`7–14` days) or disable verbose `audit`/`scheduler` logs during short tests | `30–90+` days retention + S3 archive |

> **Cost hygiene tip:** Always configure an **AWS Budgets** alert before creating any real EKS/RDS/MSK resources, and tear down short-lived cloud environments with `terraform destroy` immediately after verification.

## 5. Pre-deployment approval checklist (Phase 14)

Do **not** approve `terraform apply` or EKS deployment until every box is reviewed:

- [ ] Verified current `ap-south-1` pricing in AWS Pricing Calculator for all always-on services above.
- [ ] **AWS Budgets** monthly alert configured in your AWS account.
- [ ] Confirmed which billable resources will be created:
  - Always-on: **EKS control plane**, **EC2 worker nodes (`2 × t3.medium`)**, **EBS `gp3` (`30 GB`/node + `10 GB` Prometheus PVC)**, **RDS `db.t4g.micro` (`20 GB`)**, **ElastiCache `cache.t4g.micro`**, **Secrets Manager (`3` secrets)**, **ALB** (once Ingress is applied).
  - Optional (disabled by default in `dev`): **NAT Gateway** (`enable_nat_gateway = false`), **Amazon MSK** (`enable_msk = false`), **CMK KMS key** (`enable_kms_key = false`).
  - Usage-based: **ECR image storage**, **S3**, **CloudWatch Logs**, **data transfer** (cross-AZ / egress).
- [ ] Cleanup plan reviewed in [aws-deployment.md](aws-deployment.md#6-safe-cleanup-strategy-dependency-order) (Argo CD → Ingress/ALB → PVCs → EKS → RDS/ElastiCache/MSK → NAT/EIP → VPC).
- [ ] Explicit user approval given before creating **any** billable AWS resource or pushing to ECR.
