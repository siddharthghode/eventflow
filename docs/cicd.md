# CI/CD Guide (GitHub Actions and Jenkins)

This guide explains EventFlow's Phase 10 CI/CD setup. All commands are also kept in the single permanent command reference in [commands.md](commands.md).

> **Phase 11 update (GitOps authority):** **Argo CD** is now the authoritative deployment controller ([gitops/README.md](../gitops/README.md)). In [Jenkinsfile](../Jenkinsfile), direct Helm deployment is disabled by default (`MANUAL_HELM_OVERRIDE=false`) and replaced with a `GitOps Handoff` stage plus GitOps YAML/multi-values Helm validation so Jenkins and Argo CD never overwrite each other. Use `MANUAL_HELM_OVERRIDE=true` only for break-glass troubleshooting while Argo CD auto-sync is paused.

## 1. CI vs. CD vs. GitOps

- **Continuous Integration (CI):** Automatically validates every push and pull request before code is merged — syntax checks, migrations, tests, frontend build, Docker Compose validation, Helm lint/template, and Docker image builds. Handled by **GitHub Actions** ([.github/workflows/ci.yml](../.github/workflows/ci.yml)).
- **Continuous Delivery (CD):** Packages verified commits into **immutable commit-SHA Docker images**, waits for **explicit human approval**, deploys them to the target cluster with Helm, verifies rollout readiness, and runs smoke tests. Handled locally by **Jenkins** ([Jenkinsfile](../Jenkinsfile)).

```mermaid
flowchart LR
    PR["Push / Pull Request"] --> GHA["GitHub Actions CI"]
    GHA --> Back["backend-ci (Py 3.12 + PG + Redis)"]
    GHA --> Front["frontend-ci (Node 22 + Vitest + Build)"]
    GHA --> Infra["infra-validation (Helm + Kustomize + Docker)"]
    Main["Approved main commit"] --> J["Jenkins Pipeline"]
    J --> Build["Build SHA images (eventflow-*:short-sha)"]
    Build --> Approve{"Manual Approval Gate"}
    Approve -->|"Approved"| Load["kind load docker-image"]
    Load --> Helm["helm upgrade --install"]
    Helm --> Smoke["scripts/ci/smoke-test.sh"]
```

## 2. GitHub Actions CI ([.github/workflows/ci.yml](../.github/workflows/ci.yml))

- **Triggers:** `push` to `main`, `pull_request` targeting `main`, and manual `workflow_dispatch`.
- **Security:** `permissions: contents: read` (least privilege), no repository secrets exposed to pull requests, no AWS credentials, and no public registry pushes.
- **Jobs:**
  1. **`backend-ci`:** Python `3.12` (matches [backend/Dockerfile](../backend/Dockerfile)), `postgres:16-alpine` and `redis:7-alpine` service containers, pip cache, `compileall`, `manage.py check`, `makemigrations --check --dry-run`, `migrate --noinput`, and `manage.py test` with `EVENTFLOW_REDIS_INTEGRATION=1` (`EVENTFLOW_KAFKA_INTEGRATION=0` by default in PR CI so no heavy Kafka broker container is forced on every PR).
  2. **`frontend-ci`:** Node.js `22` (matches [frontend/Dockerfile](../frontend/Dockerfile)), npm cache, `npm ci`, `npm test`, and `npm run build`.
  3. **`infra-validation`:** `bash -n` and `shellcheck`, `docker compose config --quiet`, `helm lint` + `helm template` with immutable SHA overrides, `kubectl kustomize`, and local Docker image builds (no push).

## 3. Jenkins pipeline ([Jenkinsfile](../Jenkinsfile))

Declarative pipeline with 11 named stages plus `post` cleanup and reporting:

1. **Checkout** — captures full commit SHA and 12-char `IMAGE_TAG` (`git rev-parse --short=12 HEAD`).
2. **Validate Configuration** — `bash -n`, `shellcheck`, `docker compose config --quiet`, `kubectl kustomize`.
3. **Backend Checks and Tests** — spins up isolated temporary `postgres:16-alpine` and `redis:7-alpine` containers on a per-build Docker network (`eventflow-ci-${BUILD_NUMBER}`), runs `python:3.12-slim` checks and tests with `EVENTFLOW_REDIS_INTEGRATION=1`, then cleans up in `post.always`.
4. **Frontend Tests and Build** — runs `npm ci && npm test && npm run build` inside `node:22-alpine`.
5. **Build Docker Images** — calls `./scripts/docker/build.sh` with `EVENTFLOW_BACKEND_IMAGE=eventflow-backend:${IMAGE_TAG}` and `EVENTFLOW_FRONTEND_IMAGE=eventflow-frontend:${IMAGE_TAG}`.
6. **Verify Docker Images** — verifies non-root `USER` (`eventflow` for backend, `nginx` for frontend) and logs image sizes.
7. **Helm Lint and Template Validation** — runs `helm lint` and verifies rendered manifests reference the exact immutable SHA image tags.
8. **Deployment Approval** — pauses at an explicit `input` gate (`timeout: 30m`) showing the commit tag, context, and namespace. There is **no bypass flag**.
9. **Deploy to Kind** — loads the immutable images into Kind (`./scripts/docker/load-images.sh`), ensures `eventflow-secrets` exists without overwriting it, and runs `helm upgrade --install` with `--set *.image.tag=${IMAGE_TAG}` and `--set-string config.EVENTFLOW_DEPLOYED_COMMIT=${IMAGE_TAG}`. **Does not** pass `--wait` on initial install because `eventflow-migrate` and `eventflow-kafka-init` are `post-install,post-upgrade` hooks.
10. **Kubernetes Rollout Checks** — waits for data stores, migration/topic-init Jobs, and all Deployments via `wait_for_workloads`, prints `hpa`/`scaledobjects`, and shows Helm release history.
11. **Smoke Tests** — runs [scripts/ci/smoke-test.sh](../scripts/ci/smoke-test.sh) (verifies Helm status, `EVENTFLOW_DEPLOYED_COMMIT`, workload readiness, `/healthz`, `/api/health/`, SPA fallback, and a full async `console`-provider notification delivery).
12. **Post-build cleanup & reporting** — always removes the temporary CI Docker network/containers and prints rollback guidance on failure without auto-rolling back database migrations.

## 4. Isolated local Jenkins setup ([cicd/jenkins/](../cicd/jenkins/))

Jenkins runs in its own Compose file, completely isolated from EventFlow's root `compose.yaml`:

- [cicd/jenkins/plugins.txt](../cicd/jenkins/plugins.txt): `git`, `workflow-aggregator`, `pipeline-stage-view`, `credentials-binding`, `timestamper`, `ws-cleanup`, `ansicolor`.
- [cicd/jenkins/Dockerfile](../cicd/jenkins/Dockerfile): `jenkins/jenkins:lts-jdk17` with `docker-ce-cli`, `docker-compose-plugin`, `kubectl v1.37.4`, `helm v4.3.0`, `kind v0.33.0`, `shellcheck`, `git`, `python3`, and preinstalled plugins.
- [cicd/jenkins/compose.yaml](../cicd/jenkins/compose.yaml):
  - Binds strictly to **`127.0.0.1:8081`** (avoids colliding with EventFlow frontend on `8080`) and `127.0.0.1:50000`.
  - Uses persistent named volume `jenkins_home`.
  - Mounts `${JENKINS_KUBECONFIG:-~/.kube/config}` read-only at `/var/jenkins_kube/config`.

> **Docker socket security warning:** Mounting `/var/run/docker.sock` gives the Jenkins container **root-equivalent control** over the host Docker daemon. Use this setup only on a trusted local development machine, never expose port `8081` publicly, and prefer rootless Docker/Kaniko/dedicated build agents with scoped registry tokens in real production environments.

### Start Jenkins locally

```bash
export DOCKER_GID="$(stat -c '%g' /var/run/docker.sock)"
docker compose -f cicd/jenkins/compose.yaml build
docker compose -f cicd/jenkins/compose.yaml up -d

# Print initial admin unlock password
docker exec eventflow-jenkins cat /var/jenkins_home/secrets/initialAdminPassword
```

Open `http://127.0.0.1:8081`, complete setup, and create a **Pipeline** job pointing to your repository's `Jenkinsfile` (Pipeline script from SCM → Git).

## 5. Image tagging and delivery strategy

- **Tagging:** Every build uses the immutable 12-character Git commit SHA:
  - `eventflow-backend:<git-sha-12>` (shared by `backend`, `outbox-relay`, `notification-worker`, and `eventflow-migrate`)
  - `eventflow-frontend:<git-sha-12>`
  - Never deploy ambiguous `:latest` tags.
  - The deployed tag is also stamped into `eventflow-config` as `EVENTFLOW_DEPLOYED_COMMIT` so you can verify what is running in-cluster at any time.
- **Delivery strategy:** **Local Docker build + `kind load docker-image`** (with automatic `ctr` fallback inside [load-images.sh](../scripts/docker/load-images.sh) for multi-arch base images).
  - *Why chosen:* Zero external dependencies, zero cost, no public pushes, no AWS ECR required, and works offline with `pullPolicy: IfNotPresent`.
  - *Trade-off:* Works only for local Kind on the same Docker host. In multi-node or cloud clusters (Phase 13–14), replace `kind load` with a remote registry (e.g., GHCR or AWS ECR) plus scoped pull/push credentials.

## 6. Credentials and secrets

- **Never commit** registry passwords, kubeconfigs, Django secrets, DB passwords, or AWS keys to `Jenkinsfile`, `.github/workflows/ci.yml`, or values files.
- **GitHub Actions:** Zero repository secrets required for current CI.
- **Jenkins:** Store any future credentials (Git token for private repos, registry credentials, remote kubeconfig) in **Manage Jenkins → Credentials** with scoped IDs and `withCredentials(...)`. Locally, Kind reuses your read-only `~/.kube/config` and EventFlow's existing `eventflow-secrets` Secret.

## 7. Migrations, rollout verification, and rollback

- **Migrations:** EventFlow uses the Helm chart's single `eventflow-migrate` `post-install,post-upgrade` hook Job ([migration-job.yaml](../infrastructure/helm/eventflow/templates/migration-job.yaml)). Jenkins intentionally does **not** add a second migration mechanism.
- **Rollback:** Helm rolls back Kubernetes manifests and image tags, **not** database schemas:

```bash
# Inspect deployed revisions and current commit stamp
helm --kube-context kind-eventflow history eventflow -n eventflow
kubectl --context kind-eventflow -n eventflow get configmap eventflow-config \
  -o jsonpath='{.data.EVENTFLOW_DEPLOYED_COMMIT}{"\n"}'

# Roll back app/image tags to a previous revision (does NOT undo DB migrations!)
helm --kube-context kind-eventflow rollback eventflow <revision> -n eventflow
./scripts/ci/smoke-test.sh
```

> **Database compatibility rule:** Keep schema migrations backward-compatible (expand-and-contract: add nullable columns first, deploy code, backfill, remove old columns in a later release) so rolling back application Pods to the previous commit stays safe.

## 8. Troubleshooting

- **Backend CI fails on migrations:** Run `python manage.py makemigrations --check --dry-run` locally and commit missing migrations.
- **Jenkins `permission denied` on `/var/run/docker.sock`:** Set `DOCKER_GID="$(stat -c '%g' /var/run/docker.sock)"` before `docker compose -f cicd/jenkins/compose.yaml up -d`.
- **Jenkins cannot reach Kind API server (`127.0.0.1:<port>`):** Inside a Docker container, `127.0.0.1` refers to Jenkins itself. Use Kind's internal control-plane address (`eventflow-control-plane:6443`) on the `kind` Docker network (or run Jenkins on the host network in trusted local setups).
- **Helm `ImagePullBackOff` on SHA tag:** Ensure `eventflow-backend:<sha>` and `eventflow-frontend:<sha>` were loaded into Kind with `load-images.sh` and `pullPolicy: IfNotPresent` is set.
- **Smoke test fails:** Inspect failing Pods/Jobs with `./scripts/kubernetes/logs.sh backend 100`, `./scripts/kubernetes/logs.sh migrate 100`, and `kubectl --context kind-eventflow get events -n eventflow --sort-by=.lastTimestamp`.
