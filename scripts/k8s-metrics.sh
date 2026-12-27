#!/usr/bin/env bash

set -euo pipefail

CONTEXT="${EVENTFLOW_KUBE_CONTEXT:-kind-${EVENTFLOW_KIND_CLUSTER:-eventflow}}"
METRICS_SERVER_VERSION="${METRICS_SERVER_VERSION:-v0.9.2}"

install_metrics() {
    echo "Installing Metrics Server (${METRICS_SERVER_VERSION})..."

    kubectl --context "$CONTEXT" apply -f \
      "https://github.com/kubernetes-sigs/metrics-server/releases/download/${METRICS_SERVER_VERSION}/components.yaml"

    echo "Configuring Metrics Server for Kind..."

    local current_args
    current_args="$(kubectl --context "$CONTEXT" -n kube-system get deployment metrics-server \
      -o jsonpath='{.spec.template.spec.containers[0].args[*]}')"
    if ! grep -qw -- '--kubelet-insecure-tls' <<< "$current_args"; then
      kubectl --context "$CONTEXT" -n kube-system patch deployment metrics-server \
        --type='json' \
        -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
    fi

    echo "Waiting for Metrics Server..."

    kubectl --context "$CONTEXT" rollout status deployment/metrics-server \
      -n kube-system --timeout=120s

    echo "Waiting for metrics to become available..."

    for _ in {1..12}; do
        if kubectl --context "$CONTEXT" top nodes &>/dev/null; then
            echo "Metrics Server is ready."
            return 0
        fi

        sleep 5
    done

    echo "Metrics are still unavailable."
    return 1
}

show_metrics() {
    echo ""
    echo "========== NODE CPU & RAM =========="
    kubectl --context "$CONTEXT" top nodes

    echo ""
    echo "========== ALL PODS CPU & RAM =========="
    kubectl --context "$CONTEXT" top pods -A

    echo ""
    echo "========== EVENTFLOW CPU & RAM =========="
    kubectl --context "$CONTEXT" top pods -n eventflow
}

case "${1:-install}" in
    install)
        install_metrics
        show_metrics
        ;;

    status)
        show_metrics
        ;;

    live)
        watch -n 2 kubectl --context "$CONTEXT" top pods -n eventflow
        ;;

    nodes)
        watch -n 2 kubectl --context "$CONTEXT" top nodes
        ;;

    all)
        watch -n 2 kubectl --context "$CONTEXT" top pods -A
        ;;

    *)
        echo "Usage: $0 {install|status|live|nodes|all}"
        exit 1
        ;;
esac