#!/usr/bin/env bash
set -euo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-redfish-dev}"
RELEASE_NAME="${RELEASE_NAME:-redfish}"
NAMESPACE="${NAMESPACE:-redfish-controller}"
IMAGE_TAG="${IMAGE_TAG:-kind-$(date +%Y%m%d%H%M%S)}"
API_IMAGE="${API_IMAGE:-redfish-controller-api:${IMAGE_TAG}}"
FRONTEND_IMAGE="${FRONTEND_IMAGE:-redfish-controller-frontend:${IMAGE_TAG}}"
TENANT_ID="${TENANT_ID:-}"
WAIT_TIMEOUT="${WAIT_TIMEOUT:-15m}"
API_LOCAL_PORT="${API_LOCAL_PORT:-8001}"
FRONTEND_LOCAL_PORT="${FRONTEND_LOCAL_PORT:-3001}"
SKIP_DOCKER_BUILD="${SKIP_DOCKER_BUILD:-false}"
SKIP_IMAGE_LOAD="${SKIP_IMAGE_LOAD:-false}"
SKIP_SMOKE="${SKIP_SMOKE:-false}"
KEEP_PORT_FORWARDS="${KEEP_PORT_FORWARDS:-true}"
DOCKER_NO_CACHE="${DOCKER_NO_CACHE:-false}"
FULLNAME="${RELEASE_NAME}-redfish-controller"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required" >&2
  exit 1
fi

if ! command -v kind >/dev/null 2>&1; then
  echo "kind is required" >&2
  exit 1
fi

if ! command -v helm >/dev/null 2>&1; then
  echo "helm is required" >&2
  exit 1
fi

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl is required" >&2
  exit 1
fi

if ! command -v curl >/dev/null 2>&1; then
  echo "curl is required" >&2
  exit 1
fi

wait_for_port_release() {
  local port="$1"
  local process_pattern="$2"
  for _ in {1..10}; do
    if ! lsof -nP -iTCP:"${port}" -sTCP:LISTEN 2>/dev/null | grep -q "${process_pattern}"; then
      return 0
    fi
    sleep 1
  done
  echo "port ${port} is still held by ${process_pattern}; choose another port or stop the old listener" >&2
  return 1
}

stop_stale_redfish_port_forward() {
  local port="$1"
  local pids
  pids="$(lsof -tiTCP:"${port}" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -z "${pids}" ]]; then
    return 0
  fi
  while IFS= read -r pid; do
    if ps -p "${pid}" -o command= | grep -q "kubectl .*port-forward .*${FULLNAME}"; then
      kill "${pid}" >/dev/null 2>&1 || true
    fi
  done <<<"${pids}"
}

if ! kind get clusters | grep -qx "${CLUSTER_NAME}"; then
  kind create cluster --name "${CLUSTER_NAME}"
fi

if [[ "${SKIP_DOCKER_BUILD}" != "true" ]]; then
  DOCKER_BUILD_FLAGS=()
  if [[ "${DOCKER_NO_CACHE}" == "true" ]]; then
    DOCKER_BUILD_FLAGS+=(--no-cache)
  fi
  docker build "${DOCKER_BUILD_FLAGS[@]}" -t "${API_IMAGE}" backend
  docker build "${DOCKER_BUILD_FLAGS[@]}" -t "${FRONTEND_IMAGE}" frontend
fi

if [[ "${SKIP_IMAGE_LOAD}" != "true" ]]; then
  kind load docker-image --name "${CLUSTER_NAME}" "${API_IMAGE}"
  kind load docker-image --name "${CLUSTER_NAME}" "${FRONTEND_IMAGE}"
fi

helm upgrade --install "${RELEASE_NAME}" charts/redfish-controller \
  --namespace "${NAMESPACE}" \
  --create-namespace \
  --timeout "${WAIT_TIMEOUT}" \
  --values charts/redfish-controller/values-kind.yaml \
  --set api.image="${API_IMAGE}" \
  --set worker.image="${API_IMAGE}" \
  --set scheduler.image="${API_IMAGE}" \
  --set simulator.image="${API_IMAGE}" \
  --set frontend.image="${FRONTEND_IMAGE}" \
  --set frontend.demoTenantId="${TENANT_ID}"

kubectl -n "${NAMESPACE}" wait \
  --for=condition=complete \
  "job/${FULLNAME}-migrate" \
  --timeout="${WAIT_TIMEOUT}"

kubectl -n "${NAMESPACE}" rollout status "statefulset/${FULLNAME}-timescaledb" --timeout="${WAIT_TIMEOUT}"
kubectl -n "${NAMESPACE}" rollout status "deployment/${FULLNAME}-redis" --timeout="${WAIT_TIMEOUT}"
kubectl -n "${NAMESPACE}" rollout status "deployment/${FULLNAME}-api" --timeout="${WAIT_TIMEOUT}"
kubectl -n "${NAMESPACE}" rollout status "deployment/${FULLNAME}-frontend" --timeout="${WAIT_TIMEOUT}"
kubectl -n "${NAMESPACE}" rollout status "deployment/${FULLNAME}-worker" --timeout="${WAIT_TIMEOUT}"
if kubectl -n "${NAMESPACE}" get deployment "${FULLNAME}-simulator" >/dev/null 2>&1; then
  kubectl -n "${NAMESPACE}" rollout status "deployment/${FULLNAME}-simulator" --timeout="${WAIT_TIMEOUT}"
fi

if [[ "${SKIP_SMOKE}" != "true" ]]; then
  if [[ "${KEEP_PORT_FORWARDS}" == "true" ]] && command -v screen >/dev/null 2>&1; then
    screen -S redfish-api-pf -X quit >/dev/null 2>&1 || true
    screen -S redfish-frontend-pf -X quit >/dev/null 2>&1 || true
    stop_stale_redfish_port_forward "${API_LOCAL_PORT}"
    stop_stale_redfish_port_forward "${FRONTEND_LOCAL_PORT}"
    wait_for_port_release "${API_LOCAL_PORT}" "kubectl"
    wait_for_port_release "${FRONTEND_LOCAL_PORT}" "kubectl"
    (cd /tmp && screen -c /dev/null -dmS redfish-api-pf sh -c \
      "kubectl -n '${NAMESPACE}' port-forward 'svc/${FULLNAME}-api' '${API_LOCAL_PORT}:8000' >/tmp/redfish-api-port-forward.log 2>&1")
    (cd /tmp && screen -c /dev/null -dmS redfish-frontend-pf sh -c \
      "kubectl -n '${NAMESPACE}' port-forward 'svc/${FULLNAME}-frontend' '${FRONTEND_LOCAL_PORT}:3000' >/tmp/redfish-frontend-port-forward.log 2>&1")
  else
    nohup kubectl -n "${NAMESPACE}" port-forward "svc/${FULLNAME}-api" "${API_LOCAL_PORT}:8000" \
      >/tmp/redfish-api-port-forward.log 2>&1 &
    API_PF_PID=$!
    nohup kubectl -n "${NAMESPACE}" port-forward "svc/${FULLNAME}-frontend" "${FRONTEND_LOCAL_PORT}:3000" \
      >/tmp/redfish-frontend-port-forward.log 2>&1 &
    FRONTEND_PF_PID=$!
    trap 'kill "${API_PF_PID}" "${FRONTEND_PF_PID}" >/dev/null 2>&1 || true' EXIT
  fi

  for _ in {1..30}; do
    if curl --fail --silent --show-error "http://127.0.0.1:${API_LOCAL_PORT}/healthz" >/dev/null 2>&1 \
      && curl --fail --silent --show-error "http://127.0.0.1:${FRONTEND_LOCAL_PORT}/" >/dev/null 2>&1; then
      break
    fi
    sleep 1
  done

  curl --fail --silent --show-error "http://127.0.0.1:${API_LOCAL_PORT}/healthz" >/dev/null
  curl --fail --silent --show-error "http://127.0.0.1:${API_LOCAL_PORT}/readyz" >/dev/null
  curl --fail --silent --show-error "http://127.0.0.1:${FRONTEND_LOCAL_PORT}/" >/dev/null

  REDFISH_API_BASE="http://127.0.0.1:${API_LOCAL_PORT}" \
    REDFISH_PLATFORM_ADMIN_TOKEN="local-kind-platform-admin-token" \
    RELEASE_NAME="${RELEASE_NAME}" \
    REDFISH_HELM_FULLNAME="${FULLNAME}" \
    ./scripts/kind-smoke.py
fi

cat <<EOF

Kind install verified.

Frontend:
  http://127.0.0.1:${FRONTEND_LOCAL_PORT}

API docs:
  http://127.0.0.1:${API_LOCAL_PORT}/docs

API health:
  http://127.0.0.1:${API_LOCAL_PORT}/healthz

API readiness:
  http://127.0.0.1:${API_LOCAL_PORT}/readyz

Bootstrap a live test login:
  TENANT_ID="\$(curl -s http://127.0.0.1:${API_LOCAL_PORT}/api/v1/tenants \\
    -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \\
    | python3 -c 'import json,sys; tenants=json.load(sys.stdin); print(next((t["id"] for t in tenants if t["slug"]=="test"), ""))')"
  if [ -z "\${TENANT_ID}" ]; then
    TENANT_ID="\$(curl -s -X POST http://127.0.0.1:${API_LOCAL_PORT}/api/v1/tenants \\
      -H 'Content-Type: application/json' \\
      -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \\
      -d '{"name":"Test Tenant","slug":"test"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
  fi
  USER_ID="\$(curl -s -X POST "http://127.0.0.1:${API_LOCAL_PORT}/api/v1/tenants/\${TENANT_ID}/memberships" \\
    -H 'Content-Type: application/json' \\
    -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \\
    -d '{"email":"operator@example.com","display_name":"Operator","roles":["tenant_admin"],"permissions":[]}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["user_id"])')"
  curl -s -X POST "http://127.0.0.1:${API_LOCAL_PORT}/api/v1/users/\${USER_ID}/password" \\
    -H 'Content-Type: application/json' \\
    -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \\
    -d '{"password":"local-test-password-12345"}'

Or use Local setup in the frontend with platform token
local-kind-platform-admin-token. Then sign in as operator@example.com,
tenant test, password local-test-password-12345.

Run the repeatable API smoke test:
  RELEASE_NAME="${RELEASE_NAME}" REDFISH_API_BASE="http://127.0.0.1:${API_LOCAL_PORT}" ./scripts/kind-smoke.py

EOF
