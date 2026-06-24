#!/usr/bin/env bash
set -euo pipefail

RELEASE_NAME="${RELEASE_NAME:-redfish}"
NAMESPACE="${NAMESPACE:-redfish-controller}"
API_LOCAL_PORT="${API_LOCAL_PORT:-8001}"
FRONTEND_LOCAL_PORT="${FRONTEND_LOCAL_PORT:-3001}"
FULLNAME="${REDFISH_HELM_FULLNAME:-${RELEASE_NAME}-redfish-controller}"
INSTALL_PLAYWRIGHT_BROWSERS="${INSTALL_PLAYWRIGHT_BROWSERS:-false}"

API_PF_PID=""
FRONTEND_PF_PID=""

cleanup() {
  if [[ -n "${API_PF_PID}" ]]; then
    kill "${API_PF_PID}" >/dev/null 2>&1 || true
  fi
  if [[ -n "${FRONTEND_PF_PID}" ]]; then
    kill "${FRONTEND_PF_PID}" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

wait_for_url() {
  local url="$1"
  for _ in {1..30}; do
    if curl --fail --silent --show-error "${url}" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  curl --fail --silent --show-error "${url}" >/dev/null
}

if ! curl --fail --silent --show-error "http://127.0.0.1:${API_LOCAL_PORT}/readyz" >/dev/null 2>&1; then
  kubectl -n "${NAMESPACE}" port-forward "svc/${FULLNAME}-api" "${API_LOCAL_PORT}:8000" \
    >/tmp/redfish-api-e2e-port-forward.log 2>&1 &
  API_PF_PID=$!
fi

if ! curl --fail --silent --show-error "http://127.0.0.1:${FRONTEND_LOCAL_PORT}/" >/dev/null 2>&1; then
  kubectl -n "${NAMESPACE}" port-forward "svc/${FULLNAME}-frontend" "${FRONTEND_LOCAL_PORT}:3000" \
    >/tmp/redfish-frontend-e2e-port-forward.log 2>&1 &
  FRONTEND_PF_PID=$!
fi

wait_for_url "http://127.0.0.1:${API_LOCAL_PORT}/readyz"
wait_for_url "http://127.0.0.1:${FRONTEND_LOCAL_PORT}/"

if [[ "${INSTALL_PLAYWRIGHT_BROWSERS}" == "true" ]]; then
  (cd frontend && npx playwright install --with-deps chromium)
fi

E2E_API_BASE_URL="http://127.0.0.1:${API_LOCAL_PORT}" \
E2E_BASE_URL="http://127.0.0.1:${FRONTEND_LOCAL_PORT}" \
E2E_PLATFORM_TOKEN="local-kind-platform-admin-token" \
  npm --prefix frontend run test:e2e
