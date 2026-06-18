#!/usr/bin/env bash
set -euo pipefail

PYTHONPYCACHEPREFIX="${PYTHONPYCACHEPREFIX:-/private/tmp/redfish_pycache}" \
  python3 -m py_compile $(find backend/app -name "*.py")

if [ -x ".venv312/bin/python" ]; then
  .venv312/bin/python -m pytest backend/tests -q
  .venv312/bin/python -m ruff check backend/app backend/tests
elif command -v pytest >/dev/null 2>&1 && command -v ruff >/dev/null 2>&1; then
  pytest backend/tests -q
  ruff check backend/app backend/tests
fi

if command -v npm >/dev/null 2>&1; then
  (cd frontend && npm run lint && npm run build)
fi

if command -v helm >/dev/null 2>&1; then
  helm lint charts/redfish-controller
fi
