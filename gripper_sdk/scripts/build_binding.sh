#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"

cmake -S "${ROOT}/vendor" -B "${ROOT}/vendor/build" \
  -DPYTHON_EXECUTABLE="${PYTHON_BIN}"
cmake --build "${ROOT}/vendor/build" --parallel

echo "Binding output written to ${ROOT}/vendor/python"
