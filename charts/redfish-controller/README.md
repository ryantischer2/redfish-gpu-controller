# Redfish Controller Helm Chart

This chart installs Redfish Controller and all required in-cluster components:

- FastAPI backend
- Next.js frontend
- Celery worker
- scheduler
- Redis
- TimescaleDB metrics/event store
- Alembic migration hook
- firmware artifact persistent volume
- Kubernetes secrets/config
- optional ingress and NetworkPolicies
- optional Redfish simulator for Kind/lab testing

## Requirements

- Kubernetes cluster with a default storage class, or explicit storage classes set in values.
- Helm 3.
- `kubectl` access to the target cluster.
- Docker or another image builder for the API and frontend images.
- `curl` and `python3` for the bootstrap commands.
- Container registry that the cluster can pull from.
- Image pull secret if your registry is private.
- Ingress controller and a pre-created TLS secret if `ingress.enabled=true`.
- Network access from worker/API pods to Redfish BMC management networks.

## Install With Chart-Managed Dependencies

Run these commands from the repository root.

Build and push images:

```bash
docker build -t registry.example.com/redfish-controller-api:0.1.0 backend
docker build -t registry.example.com/redfish-controller-frontend:0.1.0 frontend
docker push registry.example.com/redfish-controller-api:0.1.0
docker push registry.example.com/redfish-controller-frontend:0.1.0
```

Create a values file:

```bash
cp charts/redfish-controller/values-cluster-example.yaml my-values.yaml
```

Edit `my-values.yaml` and replace:

- image references
- `imagePullSecrets` when your registry is private
- storage class names
- ingress host/class/TLS secret
- all `REPLACE_WITH_*` secrets
- NetworkPolicy CIDRs or explicit allow-all settings
- CORS origin

Production-mode Helm installs fail fast if any `REPLACE_WITH_*` placeholder
remains. The example enables broad ingress and Redfish egress policy overrides
as a portable bootstrap fallback; replace them with explicit ingress and BMC
management network CIDRs before production use when your cluster networking
allows it.

For a private registry, create the target namespace first, create a pull secret
in that namespace, and add it to `my-values.yaml`:

```bash
kubectl create namespace redfish-controller --dry-run=client -o yaml | kubectl apply -f -
kubectl -n redfish-controller create secret docker-registry redfish-controller-registry \
  --docker-server=registry.example.com \
  --docker-username="$REGISTRY_USERNAME" \
  --docker-password="$REGISTRY_PASSWORD"
```

```yaml
imagePullSecrets:
  - name: redfish-controller-registry
```

Install:

```bash
helm upgrade --install redfish-controller ./charts/redfish-controller \
  --namespace redfish-controller \
  --create-namespace \
  --values ./my-values.yaml \
  --wait \
  --timeout 20m
```

## Install With External TimescaleDB Or Redis

For an external database:

```yaml
database:
  internal:
    enabled: false
  external:
    host: timescaledb.example.internal
    port: 5432
    database: redfish
    username: redfish
    passwordSecretName: redfish-database
    passwordSecretKey: password
    timescaleEnabled: true
```

For external Redis:

```yaml
redis:
  internal:
    enabled: false
  external:
    url: redis://:password@redis.example.internal:6379/0
```

External database deployments must use TimescaleDB and allow the migration job
to create the `timescaledb` extension and hypertables.

## Access

With ingress enabled, open the configured host:

```text
https://redfish-controller.example.com
```

Without ingress:

```bash
kubectl -n redfish-controller port-forward svc/redfish-controller-redfish-controller-frontend 3001:3000
kubectl -n redfish-controller port-forward svc/redfish-controller-redfish-controller-api 8001:8000
```

Then open:

```text
http://127.0.0.1:3001
```

## Bootstrap First Tenant Admin

Use the configured `secrets.platformAdminToken` to create a tenant, assign a
tenant admin, and set a local password:

```bash
export API_BASE="http://127.0.0.1:8001"
export PLATFORM_TOKEN="REPLACE_WITH_PLATFORM_ADMIN_TOKEN"

TENANT_ID="$(curl -s -X POST "${API_BASE}/api/v1/tenants" \
  -H "Content-Type: application/json" \
  -H "X-Platform-Admin-Token: ${PLATFORM_TOKEN}" \
  -d '{"name":"Operations","slug":"ops"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"

USER_ID="$(curl -s -X POST "${API_BASE}/api/v1/tenants/${TENANT_ID}/memberships" \
  -H "Content-Type: application/json" \
  -H "X-Platform-Admin-Token: ${PLATFORM_TOKEN}" \
  -d '{"email":"operator@example.com","display_name":"Operator","roles":["tenant_admin"],"permissions":[]}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["user_id"])')"

curl -s -X POST "${API_BASE}/api/v1/users/${USER_ID}/password" \
  -H "Content-Type: application/json" \
  -H "X-Platform-Admin-Token: ${PLATFORM_TOKEN}" \
  -d '{"password":"replace-with-a-long-random-password"}'
```

Sign in with tenant `ops`, email `operator@example.com`, and the password you set.

## Verify

```bash
kubectl -n redfish-controller get pods,jobs,pvc
kubectl -n redfish-controller rollout status deployment/redfish-controller-redfish-controller-api
kubectl -n redfish-controller rollout status deployment/redfish-controller-redfish-controller-frontend
kubectl -n redfish-controller rollout status deployment/redfish-controller-redfish-controller-worker
```

## Local Kind

For local development and simulator-backed smoke testing, use:

```bash
./scripts/kind-dev.sh
```

That script builds local images, loads them into Kind, installs this chart with
`values-kind.yaml`, starts port-forwards, and runs `scripts/kind-smoke.py`.
