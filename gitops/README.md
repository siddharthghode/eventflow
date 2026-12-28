# EventFlow GitOps Guide (Argo CD)

This directory contains EventFlow's declarative GitOps configuration, managed by **Argo CD** on local Kind. All day-to-day commands are maintained in the single permanent command reference at [docs/commands.md](../docs/commands.md).

## 1. CI vs. CD vs. GitOps

| Practice | Question it answers | EventFlow tool |
|---|---|---|
| **CI (Continuous Integration)** | *Is this code change valid and safe to merge?* | **GitHub Actions** (`.github/workflows/ci.yml`) + **Jenkins** CI stages (`Jenkinsfile`) |
| **CD (Continuous Delivery)** | *Can we package and prepare this verified commit for release?* | **Jenkins** builds immutable SHA images and validates Helm/GitOps manifests |
| **GitOps** | *Does the cluster match the exact desired state committed in Git?* | **Argo CD** watches `main` and continuously reconciles Kubernetes to match Git |

In Phase 10, Jenkins could push directly to Kind via `helm upgrade`. After Phase 11, **Argo CD is the authoritative deployment controller**. Direct `helm upgrade` from Jenkins is disabled by default (`MANUAL_HELM_OVERRIDE=false`) so Jenkins and Argo CD never fight over cluster state.

## 2. Directory layout

```text
gitops/
├── applications/
│   ├── eventflow.yaml          # Local Kind Argo CD Application (multi-source Helm)
│   ├── monitoring.yaml         # Local Kind observability Applications
│   └── aws/                    # AWS EKS dev Applications (NOT applied during Phase 14)
│       ├── eventflow.yaml
│       ├── external-secrets.yaml
│       └── load-balancer-controller.yaml
├── environments/
│   ├── local/                  # Local Kind values (unchanged)
│   └── aws-dev/                # AWS EKS dev values (managed RDS/ElastiCache/MSK placeholders)
│       ├── eventflow-values.yaml
│       ├── monitoring-values.yaml
│       └── external-secrets.yaml
└── README.md
```

Local Kind (`environments/local/`) and AWS EKS (`environments/aws-dev/`) are completely independent. See [docs/aws-deployment.md](../docs/aws-deployment.md) and [docs/aws-security.md](../docs/aws-security.md) for the AWS deployment workflow, External Secrets, ALB/ACM setup, and cleanup order.

No Kubernetes manifests are duplicated here — Argo CD renders the existing Helm chart at [infrastructure/helm/eventflow/](../infrastructure/helm/eventflow/) using `values-local.yaml` plus `gitops/environments/local/values.yaml`.

## 3. What Argo CD manages (and protects)

- **Managed (synced & self-healed):**
  - `ConfigMap`: `eventflow-config`, `frontend-nginx-config`
  - `Service`: `backend`, `frontend`, `postgres`, `redis`, `kafka`
  - `Deployment`: `backend`, `outbox-relay`, `notification-worker`, `frontend`, `redis`
  - `HorizontalPodAutoscaler`: `backend` (and `backend`/`notification-worker` omit static `spec.replicas`, so Argo CD **does not fight** HPA or KEDA!)
  - `ScaledObject`: `notification-worker`
  - `Job` hooks: `eventflow-migrate` and `eventflow-kafka-init` (`helm.sh/hook: post-install,post-upgrade` maps cleanly to Argo CD `PostSync` hooks)
- **Protected from accidental pruning/deletion:**
  - `StatefulSet/postgres` and `StatefulSet/kafka` carry `argocd.argoproj.io/sync-options: Prune=false,Delete=false`.
  - Their `PersistentVolumeClaim`s (`postgres-data-postgres-0`, `kafka-data-kafka-0`) are **never** pruned by Argo CD.
  - `gitops/applications/eventflow.yaml` intentionally omits `resources-finalizer.argocd.argoproj.io`, so deleting the Argo CD `Application` orphans resources safely instead of deleting EventFlow or its data.
- **Not stored in Git:**
  - `eventflow-secrets` (Django secret key, PostgreSQL passwords) stays cluster-local, never committed to Git.

## 4. Image deployment strategy (local Kind vs. remote registry)

Argo CD **never builds Docker images** — it only pulls/deploys what is declared in Git.

- **Current local Kind strategy (zero registry cost, no AWS):**
  1. Build immutable 12-char SHA images locally (`eventflow-backend:<sha>`, `eventflow-frontend:<sha>`).
  2. Load them into Kind via `./scripts/docker/load-images.sh`.
  3. Update `tag` and `config.EVENTFLOW_DEPLOYED_COMMIT` in [environments/local/values.yaml](environments/local/values.yaml).
  4. Commit and push to `main`.
  5. Argo CD detects the Git change and rolls out the exact new commit automatically.
- **Trade-off:** Manual `kind load` is required before Argo CD rolls out a brand-new local SHA tag because Kind runs on your local Docker daemon.
- **Future non-AWS option (GHCR):** In multi-node or automated clusters, GitHub Actions can push immutable SHA tags to `ghcr.io/<owner>/eventflow-*:<sha>` so Argo CD pulls them directly without `kind load`. No public registry push is enabled yet.

## 5. Lifecycle commands

```bash
# Install Argo CD (pinned chart 10.20.14, ClusterIP only)
./scripts/gitops/install-argocd.sh

# Check Argo CD pods, CRDs, and Application sync/health
./scripts/gitops/status-argocd.sh

# Access UI locally over HTTPS (never exposed publicly)
./scripts/gitops/port-forward-argocd.sh   # https://127.0.0.1:8082

# Read initial admin password locally
kubectl --context kind-eventflow -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d; echo

# Apply the GitOps Application (once pushed to main)
kubectl --context kind-eventflow apply -f gitops/applications/eventflow.yaml

# Uninstall Argo CD safely (keeps EventFlow namespace, workloads, PVCs, and data)
./scripts/gitops/uninstall-argocd.sh
```

## 6. Troubleshooting

- **`ComparisonError` / missing `$values/gitops/...`:** Ensure `gitops/environments/local/values.yaml` has been pushed to `origin/main` (Argo CD reads GitHub, not your uncommitted local working tree).
- **`ImagePullBackOff` on new SHA tag:** Verify the image is loaded into Kind (`docker exec eventflow-control-plane crictl images | grep eventflow-`) and `pullPolicy: IfNotPresent` is set.
- **Application stuck `OutOfSync`:** Inspect the live diff with `kubectl --context kind-eventflow -n argocd describe application.argoproj.io eventflow`.
- **Self-healing test:** Change a non-destructive field (e.g., `kubectl -n eventflow patch cm eventflow-config -p '{"data":{"NOTIFICATION_SUMMARY_CACHE_TTL":"99"}}'`), wait ~5–15s, and watch Argo CD revert it back to the Git value automatically.
