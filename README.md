# Redfish Controller

A multi-tenant production web application for centrally managing Redfish endpoints across vendors, including NVIDIA DGX/GPU systems exposed through Redfish/OEM resources.

## What Is Included

- FastAPI backend with tenant-scoped models, endpoint/group/credential/job APIs, audit logging, WebSocket placeholder, and Redfish discovery services.
- Safe agent scaffolding with deterministic tool registry, planner, firmware policy draft flow, dashboard DSL validation, Redfish graph explorer, and NVIDIA GPU plugin normalization.
- Next.js frontend shell for endpoint operations, groups, credentials, discovery, firmware, and bulk actions.
- Celery worker scaffold for subnet discovery jobs.
- Alembic schema with TimescaleDB hypertables for telemetry and events.
- Helm chart with API, frontend, worker, scheduler, Redis, TimescaleDB, firmware PVC, ingress, secrets, and migration hook.

## Local Backend

```bash
cd backend
pip install -e .
uvicorn app.main:app --reload
```

The backend expects PostgreSQL/TimescaleDB and Redis for full operation. Configure:

```bash
DATABASE_URL=postgresql+asyncpg://redfish:redfish@localhost:5432/redfish
REDIS_URL=redis://localhost:6379/0
CREDENTIAL_MASTER_KEY=replace-with-random-secret
JWT_SECRET=replace-with-random-secret
```

## Local Frontend

```bash
cd frontend
npm install
npm run dev
```

Without a signed-in user or `NEXT_PUBLIC_DEMO_TENANT_ID`, the UI renders demo data. Set `NEXT_PUBLIC_API_BASE_URL` to point at the API, then sign in with a tenant slug and local user password. `NEXT_PUBLIC_DEMO_TENANT_ID` remains available for explicit local smoke/demo mode only.

## Kubernetes

```bash
helm install redfish-controller ./charts/redfish-controller
```

Use `values.yaml` to switch to external PostgreSQL/TimescaleDB or Redis, configure ingress/TLS, storage classes, replicas, and secrets.

For local Kind testing, use the repo script:

```bash
./scripts/kind-dev.sh
```

The script creates or reuses a Kind cluster named `redfish-dev`, builds the API and frontend images, loads them into Kind, and installs the chart with `charts/redfish-controller/values-kind.yaml`.

To bootstrap a local user and test against live API data:

```bash
kubectl -n redfish-controller port-forward svc/redfish-redfish-controller-api 8000:8000
TENANT_ID="$(curl -s -X POST http://localhost:8000/api/v1/tenants \
  -H 'Content-Type: application/json' \
  -d '{"name":"Test Tenant","slug":"test"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
USER_ID="$(curl -s -X POST "http://localhost:8000/api/v1/tenants/${TENANT_ID}/memberships" \
  -H 'Content-Type: application/json' \
  -d '{"email":"operator@example.com","display_name":"Operator","roles":["tenant_admin"],"permissions":[]}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["user_id"])')"
curl -s -X POST "http://localhost:8000/api/v1/users/${USER_ID}/password" \
  -H 'Content-Type: application/json' \
  -d '{"password":"local-test-password-12345"}'
```

Open the frontend and sign in as `operator@example.com`, tenant `test`, password `local-test-password-12345`.

External database deployments must use TimescaleDB with permission to create the `timescaledb` extension and hypertables. Plain PostgreSQL is not sufficient for the metrics store migrations.

Production installs must provide strong secrets and real auth integration:

```bash
helm upgrade --install redfish-controller ./charts/redfish-controller \
  --set secrets.jwtSecret="$(openssl rand -hex 32)" \
  --set secrets.credentialMasterKey="$(openssl rand -hex 32)" \
  --set secrets.platformAdminToken="$(openssl rand -hex 32)" \
  --set config.devHeaderAuthEnabled=false
```

## Development Loop

See [docs/development-loop.md](docs/development-loop.md) for the multi-agent review loop covering architecture, security, Redfish safety, maintainability, tests, and frontend workflow checks.
