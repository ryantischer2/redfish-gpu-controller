#!/usr/bin/env bash
set -euo pipefail

PYTHONPYCACHEPREFIX="${PYTHONPYCACHEPREFIX:-/private/tmp/redfish_pycache}" \
  python3 -m py_compile $(find backend/app -name "*.py")

if command -v npm >/dev/null 2>&1; then
  (cd frontend && npm run lint && npm run build)
fi

if command -v helm >/dev/null 2>&1; then
  helm lint charts/redfish-controller
fi
