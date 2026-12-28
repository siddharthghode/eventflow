#!/usr/bin/env bash
# Safe offline Terraform validation script.
# NEVER runs `terraform apply`, `terraform destroy`, or calls AWS APIs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TF_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

command -v terraform >/dev/null 2>&1 || {
  echo "ERROR: terraform not found in PATH" >&2
  exit 1
}

echo "[terraform] Checking formatting recursively..."
terraform fmt -check -recursive "$TF_ROOT"

for root_dir in "${TF_ROOT}/bootstrap" "${TF_ROOT}/environments/dev"; do
  echo "[terraform] Validating root module: ${root_dir}"
  terraform -chdir="$root_dir" init -backend=false -input=false >/dev/null
  terraform -chdir="$root_dir" validate
done

if command -v tflint >/dev/null 2>&1; then
  echo "[terraform] Running tflint..."
  tflint --recursive --chdir="$TF_ROOT"
else
  echo "[terraform] Skipping tflint (not installed locally)."
fi

if command -v checkov >/dev/null 2>&1; then
  echo "[terraform] Running checkov..."
  checkov -d "$TF_ROOT" --framework terraform --quiet
else
  echo "[terraform] Skipping checkov (not installed locally)."
fi

echo "[terraform] Offline validation completed successfully."
