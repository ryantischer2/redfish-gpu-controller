#!/usr/bin/env bash
set -euo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-redfish-dev}"
RELEASE_NAME="${RELEASE_NAME:-redfish}"
NAMESPACE="${NAMESPACE:-redfish-controller}"
API_IMAGE="${API_IMAGE:-redfish-controller-api:0.1.0}"
FRONTEND_IMAGE="${FRONTEND_IMAGE:-redfish-controller-frontend:0.1.0}"
TENANT_ID="${TENANT_ID:-}"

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

if ! kind get clusters | grep -qx "${CLUSTER_NAME}"; then
  kind create cluster --name "${CLUSTER_NAME}"
fi

docker build -t "${API_IMAGE}" backend
docker build -t "${FRONTEND_IMAGE}" frontend

kind load docker-image --name "${CLUSTER_NAME}" "${API_IMAGE}"
kind load docker-image --name "${CLUSTER_NAME}" "${FRONTEND_IMAGE}"

helm upgrade --install "${RELEASE_NAME}" charts/redfish-controller \
  --namespace "${NAMESPACE}" \
  --create-namespace \
  --values charts/redfish-controller/values-kind.yaml \
  --set api.image="${API_IMAGE}" \
  --set worker.image="${API_IMAGE}" \
  --set scheduler.image="${API_IMAGE}" \
  --set frontend.image="${FRONTEND_IMAGE}" \
  --set frontend.demoTenantId="${TENANT_ID}"

cat <<EOF

Kind install submitted.

Watch rollout:
  kubectl -n ${NAMESPACE} get pods -w

Open the frontend:
  kubectl -n ${NAMESPACE} port-forward svc/${RELEASE_NAME}-redfish-controller-frontend 3000:3000
  open http://localhost:3000

Open the API:
  kubectl -n ${NAMESPACE} port-forward svc/${RELEASE_NAME}-redfish-controller-api 8000:8000
  open http://localhost:8000/docs

Create a live test tenant:
  curl -s -X POST http://localhost:8000/api/v1/tenants \\
    -H 'Content-Type: application/json' \\
    -d '{"name":"Test Tenant","slug":"test"}'

Then reinstall with that tenant id:
  TENANT_ID=<returned-id> ./scripts/kind-dev.sh

EOF
