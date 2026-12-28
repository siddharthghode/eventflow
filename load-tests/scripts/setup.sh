#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOADTEST_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV_DIR="${LOADTEST_DIR}/.venv"

if [[ ! -d "${VENV_DIR}" ]]; then
  echo "[load-tests] Creating virtual environment at ${VENV_DIR}..."
  python3 -m venv "${VENV_DIR}"
fi

echo "[load-tests] Installing pinned dependencies from ${LOADTEST_DIR}/requirements.txt..."
"${VENV_DIR}/bin/python" -m pip install --upgrade pip -q
"${VENV_DIR}/bin/python" -m pip install -r "${LOADTEST_DIR}/requirements.txt"
"${VENV_DIR}/bin/locust" --version
echo "[load-tests] Setup complete."
