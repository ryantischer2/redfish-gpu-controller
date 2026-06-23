#!/usr/bin/env bash
set -euo pipefail

PYTHONPYCACHEPREFIX="${PYTHONPYCACHEPREFIX:-/tmp/redfish_pycache}" \
  python3 -m py_compile $(find backend/app scripts -name "*.py")

if [ -x ".venv312/bin/python" ]; then
  .venv312/bin/python -m pytest backend/tests -q
  .venv312/bin/python -m ruff check backend/app backend/tests
  if .venv312/bin/python -c "import pip_audit" >/dev/null 2>&1; then
    .venv312/bin/python -m pip_audit --path .venv312
  elif [ "${ALLOW_MISSING_CHECK_TOOLS:-}" != "1" ]; then
    echo "pip-audit is required for dependency checks; install it or set ALLOW_MISSING_CHECK_TOOLS=1" >&2
    exit 1
  fi
elif command -v pytest >/dev/null 2>&1 && command -v ruff >/dev/null 2>&1; then
  pytest backend/tests -q
  ruff check backend/app backend/tests
elif [ "${ALLOW_MISSING_CHECK_TOOLS:-}" != "1" ]; then
  echo "pytest and ruff are required; create .venv312 or set ALLOW_MISSING_CHECK_TOOLS=1" >&2
  exit 1
fi

if command -v npm >/dev/null 2>&1; then
  (cd frontend && npm run lint && npm run build && npm audit --audit-level=high)
elif [ "${ALLOW_MISSING_CHECK_TOOLS:-}" != "1" ]; then
  echo "npm is required for frontend checks; set ALLOW_MISSING_CHECK_TOOLS=1 to skip" >&2
  exit 1
fi

if command -v helm >/dev/null 2>&1; then
  helm lint charts/redfish-controller
  helm template redfish charts/redfish-controller -f charts/redfish-controller/values-kind.yaml >/tmp/redfish-controller-kind.yaml
  helm template redfish charts/redfish-controller -f charts/redfish-controller/values-kind.yaml --set networkPolicy.enabled=true >/tmp/redfish-controller-netpol.yaml
  if rg -n "secretRef:" /tmp/redfish-controller-kind.yaml >/dev/null; then
    echo "rendered chart must not use broad envFrom secretRef imports" >&2
    exit 1
  fi
  rg -n "name: REDIS_URL" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "startupProbe:" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "redfish-controller-simulator" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "app.redfish_simulator:app" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "containerPort: 8080" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "path: /redfish/v1/" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "TIMESCALE_METRIC_RETENTION_DAYS" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "TIMESCALE_COMPRESS_AFTER_DAYS" /tmp/redfish-controller-kind.yaml >/dev/null
  rg -n "resources:" /tmp/redfish-controller-kind.yaml >/dev/null
  if rg -n "resources: \\{\\}" /tmp/redfish-controller-kind.yaml >/dev/null; then
    echo "rendered chart must not contain empty resources blocks" >&2
    exit 1
  fi
  if helm template redfish charts/redfish-controller \
    --set config.environment=production \
    --set secrets.jwtSecret=strong-jwt-secret \
    --set secrets.credentialMasterKey=strong-credential-master-key \
    --set secrets.platformAdminToken=strong-platform-admin-token \
    --set secrets.databasePassword=strong-db-password \
    --set secrets.redisPassword=strong-redis-password \
    --set networkPolicy.enabled=true \
    --set networkPolicy.ingress.allowAllFrontend=true \
    --set networkPolicy.egress.allowAllRedfish=true \
    --set database.internal.enabled=false \
    --set database.external.timescaleEnabled=true \
    >/tmp/redfish-controller-bad-external.yaml 2>/tmp/redfish-controller-bad-external.err; then
    echo "production external database render unexpectedly accepted an empty host" >&2
    exit 1
  fi
  rg -n "production external database requires database.external.host" /tmp/redfish-controller-bad-external.err >/dev/null
  rg -n "kind: NetworkPolicy" /tmp/redfish-controller-netpol.yaml >/dev/null
  rg -n "name: .*redfish-controller-api" /tmp/redfish-controller-netpol.yaml >/dev/null
  rg -n "name: .*redfish-controller-migration" /tmp/redfish-controller-netpol.yaml >/dev/null
  rg -n "component: migration" /tmp/redfish-controller-netpol.yaml >/dev/null
  rg -n "port: 5432" /tmp/redfish-controller-netpol.yaml >/dev/null
  rg -n "port: 8080" /tmp/redfish-controller-netpol.yaml >/dev/null
elif [ "${ALLOW_MISSING_CHECK_TOOLS:-}" != "1" ]; then
  echo "helm is required for chart checks; set ALLOW_MISSING_CHECK_TOOLS=1 to skip" >&2
  exit 1
fi
