#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
case "$(uname -m)" in
  x86_64|amd64) RUNTIME_ARCH="x86_64" ;;
  aarch64|arm64) RUNTIME_ARCH="aarch64" ;;
  *) echo "Unsupported CPU architecture: $(uname -m)" >&2; exit 1 ;;
esac
export LD_LIBRARY_PATH="${ROOT}/vendor/runtime/${RUNTIME_ARCH}:${LD_LIBRARY_PATH:-}"
export PYTHONPATH="${ROOT}/vendor/python:${PYTHONPATH:-}"

exec python3 "${ROOT}/gripper_tool.py" "$@"
