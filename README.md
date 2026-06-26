# Redfish Controller

A multi-tenant production web application for centrally managing Redfish endpoints across vendors, including NVIDIA DGX/GPU systems exposed through Redfish/OEM resources.

## What Is Included

- FastAPI backend with tenant-scoped models, endpoint/group/credential/trust/job APIs, audit logging, authenticated event WebSockets, and Redfish discovery services.
- Safe agent scaffolding with deterministic tool registry, planner, firmware policy draft flow, dashboard DSL validation, Redfish graph explorer, and NVIDIA GPU plugin normalization.
- Next.js frontend shell for endpoint operations, groups, credentials, discovery, firmware, and bulk actions.
- Celery worker scaffold for subnet discovery jobs.
- Alembic schema with TimescaleDB hypertables for telemetry and events.
- Helm chart with API, frontend, worker, scheduler, Redis, TimescaleDB, firmware PVC, ingress, secrets, migration hook, and an opt-in Redfish simulator for Kind testing.
- Marketing assets in [docs/marketing](docs/marketing), plus a web-ready marketing page at `/marketing` in the frontend.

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

For local Kubernetes testing, prefer the Kind path below. It builds the local
images, loads them into Kind, installs every required dependency, starts
port-forwards, and runs the smoke test.

For a non-Kind cluster, build and push the API/frontend images to a registry
that the cluster can pull, then pass those image references to Helm:

```bash
docker build -t registry.example.com/redfish-controller-api:0.1.0 backend
docker build -t registry.example.com/redfish-controller-frontend:0.1.0 frontend
docker push registry.example.com/redfish-controller-api:0.1.0
docker push registry.example.com/redfish-controller-frontend:0.1.0

helm upgrade --install redfish-controller ./charts/redfish-controller \
  --set api.image=registry.example.com/redfish-controller-api:0.1.0 \
  --set worker.image=registry.example.com/redfish-controller-api:0.1.0 \
  --set scheduler.image=registry.example.com/redfish-controller-api:0.1.0 \
  --set frontend.image=registry.example.com/redfish-controller-frontend:0.1.0
```

Use `values.yaml` to switch to external PostgreSQL/TimescaleDB or Redis, configure ingress/TLS, storage classes, replicas, and secrets.

For local Kind testing, use the repo script:

```bash
./scripts/kind-dev.sh
```

The script creates or reuses a Kind cluster named `redfish-dev`, builds the API and frontend images, loads them into Kind, installs the chart with `charts/redfish-controller/values-kind.yaml`, starts local port-forwards, and runs the repeatable smoke test. The Kind values enable an in-cluster Redfish simulator service named `redfish-redfish-controller-simulator`.

For Kind, open the frontend and use **Local setup** with platform token
`local-kind-platform-admin-token`. This creates or reuses a tenant, creates a
tenant admin user, sets the local password, and signs you in.

Once signed in, the UI supports the local test path:

1. Create an endpoint group.
2. Add a manual endpoint.
3. Optionally seed the endpoint with the local reset-capability fixture when no real BMC is available.
4. Store a tenant, group, or endpoint-scoped credential.
5. Save tenant or group-scoped trust settings for self-signed BMC TLS.
6. Queue subnet discovery or direct address discovery, including self-signed lab BMC TLS.
7. Preview and submit advisory Redfish operations.
8. Check jobs and audit records from the dashboard.

Use [docs/testing-checklist.md](docs/testing-checklist.md) for the full manual handoff pass, including RBAC, negative cases, audit/event assertions, and scale checks.

After `./scripts/kind-dev.sh` is running with its default local port-forwards,
rerun the same readiness path from the command line:

```bash
./scripts/kind-smoke.py
```

The smoke script discovers the simulator through the API/worker path, verifies
graph exploration persisted a reset action, previews an advisory reset, checks
credential resolution, and verifies audit records. If you changed the API port, set `REDFISH_API_BASE`, for example
`REDFISH_API_BASE=http://127.0.0.1:18001 ./scripts/kind-smoke.py`.
The smoke script is intentionally limited to loopback targets unless
`REDFISH_ALLOW_NON_LOCAL_SMOKE=true` is set for a disposable non-production
environment.

For scripted setup:

```bash
kubectl -n redfish-controller port-forward svc/redfish-redfish-controller-api 8001:8000
TENANT_ID="$(curl -s http://localhost:8001/api/v1/tenants \
  -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \
  | python3 -c 'import json,sys; tenants=json.load(sys.stdin); print(next((t["id"] for t in tenants if t["slug"]=="test"), ""))')"
if [ -z "$TENANT_ID" ]; then
  TENANT_ID="$(curl -s -X POST http://localhost:8001/api/v1/tenants \
  -H 'Content-Type: application/json' \
  -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \
  -d '{"name":"Test Tenant","slug":"test"}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
fi
USER_ID="$(curl -s -X POST "http://localhost:8001/api/v1/tenants/${TENANT_ID}/memberships" \
  -H 'Content-Type: application/json' \
  -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \
  -d '{"email":"operator@example.com","display_name":"Operator","roles":["tenant_admin"],"permissions":[]}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["user_id"])')"
curl -s -X POST "http://localhost:8001/api/v1/users/${USER_ID}/password" \
  -H 'Content-Type: application/json' \
  -H 'X-Platform-Admin-Token: local-kind-platform-admin-token' \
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

## License

Redfish Controller is released under the [MIT License](LICENSE).
