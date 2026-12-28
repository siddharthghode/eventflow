# EventFlow AWS Security & Hardening Guide (Phase 14)

## 1. Security concepts explained simply

| Concept | What it is and how EventFlow uses it |
|---|---|
| **OIDC** | OpenID Connect federation allowing GitHub Actions or EKS pods to prove their identity and swap a short-lived token for temporary AWS credentials — zero static access keys. |
| **IRSA** | IAM Roles for Service Accounts: binds an IAM role strictly to one Kubernetes ServiceAccount in one namespace via EKS OIDC. |
| **External Secrets Operator (ESO)** | Kubernetes operator that pulls secrets from AWS Secrets Manager into Kubernetes `Secret` objects and refreshes them automatically. |
| **AWS Secrets Manager** | Managed, encrypted secret vault with automatic rotation (used for RDS master password and Django runtime secrets). |
| **KMS** | AWS Key Management Service for encrypting data at rest (EBS, RDS, ElastiCache, S3, ECR, Secrets Manager, EKS Secrets). |
| **ECR** | Private Amazon Elastic Container Registry with immutable commit-SHA tags, encryption, and scan-on-push. |
| **ALB** | AWS Application Load Balancer managed by AWS Load Balancer Controller for HTTPS ingress and health checks. |
| **ACM** | AWS Certificate Manager provisioning free, auto-renewed public TLS certificates for ALBs. |
| **Trivy** | Open-source scanner checking Docker images, Terraform, Kubernetes/Helm manifests, and repository secrets for vulnerabilities and misconfigurations. |
| **NetworkPolicies** | Pod-level firewall rules (`default-deny-ingress` + explicit allow rules for frontend, backend, and monitoring scrapes). |
| **Kubernetes security contexts** | Pod/container settings enforcing non-root UID, `allowPrivilegeEscalation: false`, dropped capabilities, `seccompProfile: RuntimeDefault`, and read-only root filesystems. |
| **Production image promotion** | Build once → scan → push immutable commit-SHA tag to ECR → update GitOps values file → let Argo CD roll out the exact verified artifact. |

## 2. Least-privilege IRSA matrix

| Kubernetes ServiceAccount | Namespace | Permissions | Static AWS Keys? |
|---|---|---|---|
| `eventflow-backend` | `eventflow` | Optional app S3 bucket R/W only (**no SES send**) | None |
| `eventflow-outbox-relay` | `eventflow` | Optional MSK IAM produce only (**no SES send**) | None |
| `eventflow-notification-worker` | `eventflow` | **`ses:SendEmail`/`ses:SendRawEmail`** scoped to verified identity + optional MSK consume | None |
| `external-secrets` | `external-secrets` | Read-only `secretsmanager:GetSecretValue`/`DescribeSecret` on EventFlow secret ARNs | None |
| `aws-load-balancer-controller` | `kube-system` | Core ALB/ELB management scoped to `ap-south-1` | None |
| `ebs-csi-controller-sa` | `kube-system` | `AmazonEBSCSIDriverPolicy` | None |

## 3. Kubernetes hardening & exceptions

Applied across EventFlow workloads (`infrastructure/helm/eventflow/`):
- `runAsNonRoot: true`, explicit non-root UID/GID (`1000` backend/workers, `101` Nginx)
- `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`
- `seccompProfile: { type: RuntimeDefault }`
- `automountServiceAccountToken: false` on all EventFlow ServiceAccounts
- `readOnlyRootFilesystem: true` in `aws-dev` with `emptyDir` mounts at `/tmp` (plus `/var/cache/nginx` and `/var/log/nginx` for Nginx)
- `startupProbe` + `readinessProbe` + `livenessProbe` on `backend`, resource requests/limits everywhere
- `PodDisruptionBudget` (`minAvailable: 1`) enabled in `aws-dev` (disabled on single-node local Kind)
- `NetworkPolicy` (`default-deny-ingress` + explicit frontend/backend/monitoring rules) enabled in `aws-dev` (disabled locally on Kindnet)

**Documented exceptions:**
- `postgres` and `kafka` StatefulSets are local-only (`enabled: false` in `aws-dev`) and are **not** deployed on AWS when using managed RDS/MSK.
- `outbox-relay` and `notification-worker` use `exec` liveness probes checking `/proc/1/cmdline` because they are non-HTTP workers.
- `ClusterSecretStore` is used instead of namespace `SecretStore` solely because ESO's ServiceAccount lives in `external-secrets`; it is locked down via `conditions.namespaces: ["eventflow"]`.

## 4. Application security review

- **Django (`backend/config/settings/production.py`):**
  - `DEBUG = False` enforced unconditionally
  - Rejects empty or wildcard `ALLOWED_HOSTS = ["*"]`
  - `DATABASE_SSLMODE=require` enforced for RDS TLS
  - `SECURE_PROXY_SSL_HEADER`, `SECURE_SSL_REDIRECT` (exempting `/api/health/` & `/metrics`), `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `HttpOnly`, `X_FRAME_OPTIONS = "DENY"`, `SECURE_CONTENT_TYPE_NOSNIFF`, `SECURE_REFERRER_POLICY = "same-origin"`, configurable HSTS & `CSRF_TRUSTED_ORIGINS`
  - Internal `/metrics` blocked by Nginx (`404`) and rejects `X-Forwarded-For` without `METRICS_AUTH_TOKEN` (`403`)
  - Structured JSON logging automatically redacts `ef_...` API keys, `Bearer` tokens, passwords, secrets, tokens, `recipient`, `email`, `subject`, and `message`
- **Frontend (`frontend/src/services/api.js`):**
  - Verified only `import.meta.env.VITE_API_BASE_URL` (default `"/api"`) is referenced — **zero** private credentials embedded in the client bundle
  - Short-lived JWT kept in `sessionStorage`; newly generated API key plaintext held only in React state for one-time reveal
- **API keys & tenant isolation:**
  - API keys stored hashed via Django password hashers (`check_password`) and scoped strictly to their owning tenant
  - JWT endpoints enforce `TenantContextPermission` membership checks

## 5. Trivy scanning policy

- `.github/workflows/ci.yml` runs Trivy on:
  1. Built `eventflow-backend:<sha>` image
  2. Built `eventflow-frontend:<sha>` image
  3. Full repo filesystem (`vuln,misconfig,secret` — covering Terraform, K8s manifests, Helm charts, and secrets)
  4. Rendered AWS Helm manifest (`/tmp/eventflow-aws-rendered.yaml`)
- Fails CI on fixable **`HIGH`** and **`CRITICAL`** findings (`exit-code: "1"`, `ignore-unfixed: true`).
- Justified, temporary exceptions go in [.trivyignore](../.trivyignore) with reason, owner, and review date — never silently disabled.
