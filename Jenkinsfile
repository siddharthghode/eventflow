// Declarative CI/CD pipeline for EventFlow.
// - Validates config, backend, frontend, Docker images, and Helm manifests.
// - Requires explicit human approval before deploying immutable commit-SHA images to local Kind.
// - Never pushes images to public registries or stores secrets in the repository.

pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        timeout(time: 45, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '15'))
    }

    parameters {
        booleanParam(
            name: 'DEPLOY_TO_KIND',
            defaultValue: true,
            description: 'Build immutable commit-SHA images and request approval to deploy to local Kind.'
        )
        string(
            name: 'KUBE_CONTEXT',
            defaultValue: 'kind-eventflow',
            description: 'Target kubectl/Helm context (must match your local Kind cluster).'
        )
        string(
            name: 'TARGET_NAMESPACE',
            defaultValue: 'eventflow',
            description: 'Target Kubernetes namespace.'
        )
        string(
            name: 'HELM_RELEASE',
            defaultValue: 'eventflow',
            description: 'Helm release name.'
        )
        booleanParam(
            name: 'RUN_SMOKE_TESTS',
            defaultValue: true,
            description: 'Run post-deploy readiness and end-to-end console-provider smoke tests.'
        )
    }

    environment {
        BACKEND_REPO   = 'eventflow-backend'
        FRONTEND_REPO  = 'eventflow-frontend'
        HELM_CHART_DIR = 'infrastructure/helm/eventflow'
        HELM_VALUES    = 'infrastructure/helm/eventflow/values-local.yaml'
        CI_NETWORK     = "eventflow-ci-${BUILD_NUMBER}"
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    def fullSha = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                    def shortSha = sh(script: 'git rev-parse --short=12 HEAD', returnStdout: true).trim()
                    if (!shortSha) {
                        error('Unable to determine Git commit SHA for immutable image tagging.')
                    }
                    env.GIT_COMMIT_FULL = fullSha
                    env.IMAGE_TAG = shortSha
                    env.BACKEND_IMAGE = "${env.BACKEND_REPO}:${env.IMAGE_TAG}"
                    env.FRONTEND_IMAGE = "${env.FRONTEND_REPO}:${env.IMAGE_TAG}"
                    currentBuild.description = "commit ${env.IMAGE_TAG}"
                    echo "Building EventFlow commit=${env.GIT_COMMIT_FULL} imageTag=${env.IMAGE_TAG}"
                }
            }
        }

        stage('Validate Configuration') {
            steps {
                sh '''
                    set -euo pipefail
                    bash -n scripts/*.sh scripts/lib/*.sh scripts/cluster/*.sh \
                        scripts/docker/*.sh scripts/kubernetes/*.sh scripts/helm/*.sh \
                        scripts/test/*.sh scripts/ci/*.sh
                    if command -v shellcheck >/dev/null 2>&1; then
                        shellcheck -e SC1091 scripts/*.sh scripts/lib/*.sh scripts/cluster/*.sh \
                            scripts/docker/*.sh scripts/kubernetes/*.sh scripts/helm/*.sh \
                            scripts/test/*.sh scripts/ci/*.sh
                    fi
                    docker compose config --quiet
                    kubectl kustomize infrastructure/kubernetes/base >/dev/null
                '''
            }
        }

        stage('Backend Checks and Tests') {
            steps {
                sh '''
                    set -euo pipefail
                    docker network create "$CI_NETWORK" >/dev/null
                    docker run -d --name "${CI_NETWORK}-pg" --network "$CI_NETWORK" \
                        --network-alias postgres \
                        -e POSTGRES_DB=eventflow \
                        -e POSTGRES_USER=eventflow \
                        -e POSTGRES_PASSWORD=ci-only-postgres-password \
                        postgres:16-alpine >/dev/null
                    docker run -d --name "${CI_NETWORK}-redis" --network "$CI_NETWORK" \
                        --network-alias redis \
                        redis:7-alpine >/dev/null

                    for _ in $(seq 1 30); do
                        if docker exec "${CI_NETWORK}-pg" pg_isready -U eventflow -d eventflow >/dev/null 2>&1 \
                           && docker exec "${CI_NETWORK}-redis" redis-cli ping >/dev/null 2>&1; then
                            break
                        fi
                        sleep 1
                    done

                    docker run --rm --network "$CI_NETWORK" \
                        -v "$(pwd)/backend:/app" \
                        -w /app \
                        -e DJANGO_SETTINGS_MODULE=config.settings.testing \
                        -e DJANGO_SECRET_KEY=ci-only-secret-key-not-for-production \
                        -e DATABASE_NAME=eventflow \
                        -e DATABASE_USER=eventflow \
                        -e DATABASE_PASSWORD=ci-only-postgres-password \
                        -e DATABASE_HOST=postgres \
                        -e DATABASE_PORT=5432 \
                        -e REDIS_URL=redis://redis:6379/15 \
                        -e EVENTFLOW_REDIS_INTEGRATION=1 \
                        -e EVENTFLOW_KAFKA_INTEGRATION=0 \
                        python:3.12-slim sh -c '
                            pip install --no-cache-dir -q -r requirements.txt &&
                            python -m compileall -q accounts config messaging notifications tenants &&
                            python manage.py check &&
                            python manage.py makemigrations --check --dry-run &&
                            python manage.py test --verbosity=1
                        '
                '''
            }
        }

        stage('Frontend Tests and Build') {
            steps {
                sh '''
                    set -euo pipefail
                    docker run --rm \
                        -v "$(pwd)/frontend:/app" \
                        -w /app \
                        node:22-alpine sh -c 'npm ci && npm test && npm run build'
                '''
            }
        }

        stage('Build Docker Images') {
            steps {
                sh '''
                    set -euo pipefail
                    EVENTFLOW_BACKEND_IMAGE="$BACKEND_IMAGE" \
                    EVENTFLOW_FRONTEND_IMAGE="$FRONTEND_IMAGE" \
                        ./scripts/docker/build.sh
                '''
            }
        }

        stage('Verify Docker Images') {
            steps {
                sh '''
                    set -euo pipefail
                    docker image inspect "$BACKEND_IMAGE" "$FRONTEND_IMAGE" \
                        --format 'image={{.RepoTags}} user={{.Config.User}} size={{.Size}}'
                    backend_user="$(docker image inspect "$BACKEND_IMAGE" --format '{{.Config.User}}')"
                    frontend_user="$(docker image inspect "$FRONTEND_IMAGE" --format '{{.Config.User}}')"
                    test "$backend_user" = "eventflow"
                    test "$frontend_user" = "nginx"
                '''
            }
        }

        stage('Helm Lint and Template Validation') {
            steps {
                sh '''
                    set -euo pipefail
                    helm lint "$HELM_CHART_DIR" -f "$HELM_VALUES"
                    helm template "$HELM_RELEASE" "$HELM_CHART_DIR" \
                        --namespace "$TARGET_NAMESPACE" \
                        -f "$HELM_VALUES" \
                        --set backend.image.tag="$IMAGE_TAG" \
                        --set outboxRelay.image.tag="$IMAGE_TAG" \
                        --set notificationWorker.image.tag="$IMAGE_TAG" \
                        --set frontend.image.tag="$IMAGE_TAG" \
                        --set-string config.EVENTFLOW_DEPLOYED_COMMIT="$IMAGE_TAG" \
                        > /tmp/eventflow-jenkins-rendered.yaml
                    grep -q "$BACKEND_IMAGE" /tmp/eventflow-jenkins-rendered.yaml
                    grep -q "$FRONTEND_IMAGE" /tmp/eventflow-jenkins-rendered.yaml
                '''
            }
        }

        stage('Deployment Approval') {
            when {
                expression { return params.DEPLOY_TO_KIND }
            }
            steps {
                timeout(time: 30, unit: 'MINUTES') {
                    input(
                        message: "Deploy EventFlow (${env.IMAGE_TAG}) to ${params.KUBE_CONTEXT}/${params.TARGET_NAMESPACE}?",
                        ok: 'Approve Deployment'
                    )
                }
            }
        }

        stage('Deploy to Kind') {
            when {
                expression { return params.DEPLOY_TO_KIND }
            }
            steps {
                sh '''
                    set -euo pipefail
                    # Load immutable commit-SHA images into local Kind (includes ctr fallback).
                    EVENTFLOW_BACKEND_IMAGE="$BACKEND_IMAGE" \
                    EVENTFLOW_FRONTEND_IMAGE="$FRONTEND_IMAGE" \
                        ./scripts/docker/load-images.sh

                    # Ensure namespace and local Secret exist without overwriting existing credentials.
                    EVENTFLOW_KUBE_CONTEXT="$KUBE_CONTEXT" \
                    EVENTFLOW_NAMESPACE="$TARGET_NAMESPACE" \
                        bash -c 'source scripts/lib/common.sh && ensure_namespace_and_secret'

                    # Do NOT pass --wait on initial install (migration/kafka-init are post-install hooks).
                    helm --kube-context "$KUBE_CONTEXT" upgrade --install "$HELM_RELEASE" "$HELM_CHART_DIR" \
                        --namespace "$TARGET_NAMESPACE" \
                        --create-namespace \
                        -f "$HELM_VALUES" \
                        --set backend.image.tag="$IMAGE_TAG" \
                        --set outboxRelay.image.tag="$IMAGE_TAG" \
                        --set notificationWorker.image.tag="$IMAGE_TAG" \
                        --set frontend.image.tag="$IMAGE_TAG" \
                        --set-string config.EVENTFLOW_DEPLOYED_COMMIT="$IMAGE_TAG"
                '''
            }
        }

        stage('Kubernetes Rollout Checks') {
            when {
                expression { return params.DEPLOY_TO_KIND }
            }
            steps {
                sh '''
                    set -euo pipefail
                    EVENTFLOW_KUBE_CONTEXT="$KUBE_CONTEXT" \
                    EVENTFLOW_NAMESPACE="$TARGET_NAMESPACE" \
                    EVENTFLOW_HELM_RELEASE="$HELM_RELEASE" \
                        bash -c 'source scripts/lib/common.sh && wait_for_workloads'
                    kubectl --context "$KUBE_CONTEXT" -n "$TARGET_NAMESPACE" get hpa,scaledobjects 2>/dev/null || true
                    helm --kube-context "$KUBE_CONTEXT" history "$HELM_RELEASE" -n "$TARGET_NAMESPACE" --max 5
                '''
            }
        }

        stage('Smoke Tests') {
            when {
                expression { return params.DEPLOY_TO_KIND && params.RUN_SMOKE_TESTS }
            }
            steps {
                sh '''
                    set -euo pipefail
                    EVENTFLOW_KUBE_CONTEXT="$KUBE_CONTEXT" \
                    EVENTFLOW_NAMESPACE="$TARGET_NAMESPACE" \
                    EVENTFLOW_HELM_RELEASE="$HELM_RELEASE" \
                        ./scripts/ci/smoke-test.sh
                '''
            }
        }
    }

    post {
        always {
            sh '''
                docker rm -f "${CI_NETWORK}-pg" "${CI_NETWORK}-redis" >/dev/null 2>&1 || true
                docker network rm "$CI_NETWORK" >/dev/null 2>&1 || true
                rm -f /tmp/eventflow-jenkins-rendered.yaml
            '''
        }
        success {
            echo "EventFlow pipeline succeeded for commit ${env.IMAGE_TAG ?: 'unknown'}."
        }
        failure {
            echo "EventFlow pipeline FAILED for commit ${env.IMAGE_TAG ?: 'unknown'}. Database migrations are NOT auto-rolled back; see docs/cicd.md for manual rollback."
        }
    }
}
