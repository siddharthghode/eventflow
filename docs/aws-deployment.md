# EventFlow AWS EKS Deployment & Cleanup Guide (Phase 14)

> **Important:** Do **not** run `terraform apply`, push images to ECR, create ALBs, or provision AWS databases without explicit approval and a cost review in [aws-cost-estimation.md](aws-cost-estimation.md).

## 1. End-to-end production deployment workflow

```text
Code change (PR / push to main)
  → GitHub Actions tests (backend, frontend, Helm, Kustomize, Terraform)
  → Trivy security scans (images, Terraform, K8s, Helm-rendered YAML, secrets)
  → Docker image build (immutable 12-char Git commit SHA tags)
  → Manual OIDC workflow: ECR push (zero static AWS keys)
  → GitOps configuration update (gitops/environments/aws-dev/eventflow-values.yaml)
  → Argo CD synchronization (single authoritative deployment controller)
  → EKS deployment (rolling update, PDB, IRSA, External Secrets)
  → Health checks & smoke tests (./scripts/aws/smoke-test.sh)
```

Argo CD remains the **only** authoritative Kubernetes deployment controller. Jenkins and GitHub Actions must **not** run direct `helm upgrade` commands against AWS EKS when Argo CD manages the release.

## 2. Deployment prerequisites & checklist

1. **Cost approval:** Review [aws-cost-estimation.md](aws-cost-estimation.md) and configure an AWS Budgets alert in `ap-south-1`.
2. **Bootstrap Terraform state:** Apply `terraform/bootstrap/` once to create the S3 state bucket (`use_lockfile = true`).
3. **Provision dev infrastructure:** Copy `terraform/environments/dev/{backend.tf.example,terraform.tfvars.example}`, review `terraform plan`, and approve `terraform apply`.
4. **Configure GitHub OIDC role:** Create an IAM role trusting `token.actions.githubusercontent.com` scoped strictly to this repo's `main` branch for ECR push, and store `AWS_OIDC_ROLE_ARN` as a repository variable (never static access keys).
5. **Populate Secrets Manager out-of-band:**
   - `eventflow/dev/django` JSON keys: `DJANGO_SECRET_KEY`, `METRICS_AUTH_TOKEN`
   - `eventflow/dev/app`: optional runtime keys
   - RDS master password is already managed automatically by AWS (`manage_master_user_password = true`).
6. **Install EKS add-ons via Argo CD:**
   - Apply [external-secrets.yaml](../gitops/applications/aws/external-secrets.yaml)
   - Apply [gitops/environments/aws-dev/external-secrets.yaml](../gitops/environments/aws-dev/external-secrets.yaml) (creates `ClusterSecretStore` restricted to namespace `eventflow` + `ExternalSecret/eventflow-secrets`)
   - Apply [load-balancer-controller.yaml](../gitops/applications/aws/load-balancer-controller.yaml)
7. **Publish immutable images:** Trigger `.github/workflows/aws-ecr-publish.yml` (`confirm_ecr_push=YES`).
8. **Update `REPLACE_WITH_*` placeholders** in [gitops/environments/aws-dev/eventflow-values.yaml](../gitops/environments/aws-dev/eventflow-values.yaml) with Terraform outputs + ECR commit SHA.
9. **Sync EventFlow:** Apply [gitops/applications/aws/eventflow.yaml](../gitops/applications/aws/eventflow.yaml) and trigger manual initial sync in Argo CD.
10. **Verify:** Run `./scripts/aws/smoke-test.sh` (keeps `EMAIL_PROVIDER=console` until SES sender identity is verified).

## 3. External Secrets waiting behavior (no Helm cycles)

- EventFlow pods reference `eventflow-secrets` via `envFrom`.
- Because `ExternalSecret` is installed **separately** from the EventFlow Helm chart, there is no Helm dependency cycle.
- If `eventflow-secrets` is not yet synced, Kubernetes safely holds pods in `CreateContainerConfigError` and starts them automatically as soon as ESO creates the Secret.

## 4. Managed services compatibility notes

- **RDS PostgreSQL:** Uses `DATABASE_SSLMODE=require` in `config.settings.production` and AWS-managed rotating password via Secrets Manager.
- **ElastiCache Redis:** Uses `rediss://` (TLS required). Django caching and the atomic Lua rate limiter already validate and support `rediss://`.
- **Amazon MSK (IAM TLS auth):** `backend/messaging/kafka_client.py` supports `KAFKA_SECURITY_PROTOCOL` and `KAFKA_SASL_MECHANISM`, defaulting to `PLAINTEXT` locally. However, `kafka-python 3.0.13` does **not** natively sign AWS MSK IAM OAuth tokens (`OAUTHBEARER`). Before setting `enable_msk = true` in AWS:
  1. Add `aws-msk-iam-sasl-signer-python` to `backend/requirements.txt`.
  2. Wire an `AbstractTokenProvider` into `_kafka_security_kwargs()`.
  3. Until then, keep `enable_msk = false` and use self-hosted KRaft Kafka inside EKS for low-cost testing.
- **Amazon SES:** Only `eventflow-notification-worker` has `ses:SendEmail`/`ses:SendRawEmail` permissions. Keep `EMAIL_PROVIDER=console` until your sender email/domain is verified in `ap-south-1`.

## 5. Configuring Route53 and ACM later (when you own a domain)

No domain name or certificate ARN is invented in this repository. Once you own a domain:
1. Create a **Route53 Hosted Zone** for your domain and update your registrar's NS records.
2. Request a public TLS certificate in **AWS Certificate Manager (ACM)** in **`ap-south-1`** using DNS validation.
3. Set `alb.ingress.kubernetes.io/certificate-arn` and `hosts[0].host` in `gitops/environments/aws-dev/eventflow-values.yaml`.
4. Set `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` to that exact hostname (`EVENTFLOW_ENABLE_HTTPS="true"` enables HTTP→HTTPS redirect, secure cookies, and HSTS).
5. Create a Route53 **Alias A record** pointing to the ALB DNS name created by AWS Load Balancer Controller.

## 6. Safe cleanup strategy (dependency order)

> **Never run `terraform destroy` automatically.** Deleting resources in the wrong order leaves orphaned ALBs, ENIs, or security groups that block VPC deletion and continue accruing charges.

Delete in this exact order:
1. **Argo CD Applications** (`eventflow-aws-dev`, `aws-load-balancer-controller`, `external-secrets`, monitoring apps).
2. **Kubernetes workloads & Ingress** (so AWS Load Balancer Controller deletes the **ALB** cleanly before EKS disappears).
3. **Verify ALB & Target Groups are gone** in EC2 console (`Load Balancers`).
4. **Kubernetes PersistentVolumeClaims (PVCs)** (so EBS CSI driver deletes dynamically provisioned **EBS volumes**).
5. **EKS managed node groups** (scale down / deleted by Terraform before cluster).
6. **EKS cluster**.
7. **RDS PostgreSQL** (disable `deletion_protection` first if enabled; decide whether to keep/delete final snapshot).
8. **ElastiCache Redis**.
9. **Amazon MSK** (if enabled).
10. **NAT Gateway & Elastic IP** (verify EIP is **released**, not left unattached — unattached EIPs are billed!).
11. **VPC, subnets, route tables, security groups, IGW**.

### Resources that may keep charging after deletion
- Retained **EBS volumes** or **RDS/EBS snapshots**
- Unreleased **Elastic IPs (EIPs)**
- **CloudWatch Log Groups** (14d retention, or delete manually)
- **ECR images** and **S3 buckets** (non-empty buckets are protected from deletion)
- **Secrets Manager** secrets in recovery window (`7–30` days) and scheduled **KMS keys** (`7–30` days)
