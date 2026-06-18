# Redfish Controller Architecture

This repository starts a Kubernetes-first, multi-tenant Redfish controller for production use.

## Runtime Services

- `frontend`: Next.js/React operator UI.
- `api`: FastAPI service exposing REST and WebSocket endpoints.
- `worker`: Celery workers for discovery, polling, firmware workflows, exports, and bulk operations.
- `scheduler`: Celery beat process for recurring polling and subscription reconciliation.
- `timescaledb`: PostgreSQL with TimescaleDB extension for relational data and telemetry history.
- `redis`: queue broker, cache, distributed locks, and future WebSocket fanout.

## Security Model

- Every tenant-owned resource carries `tenant_id`.
- Local and OIDC users are represented in the same membership model.
- App credentials are encrypted before storage with `CREDENTIAL_MASTER_KEY`.
- Audit records are created for writes and sensitive reads.
- Insecure TLS trust settings are tenant/group scoped and auditable.

The current scaffold uses `X-Tenant-ID` and optional `X-User-ID` headers as development plumbing. The next milestone is full JWT/OIDC middleware, role evaluation, and group-scoped authorization enforcement.

## Redfish Strategy

The controller treats vendors equally. It starts with Redfish service-root discovery and capability detection, then stores observed service-root metadata as inventory. NVIDIA DGX/GPU behavior should be implemented through detected Redfish and OEM resources instead of vendor-first branching.

## MVP Implementation Order

1. Authentication, OIDC provider configuration, and RBAC enforcement.
2. Endpoint details view with inventory/resource navigation.
3. Credential candidate resolution and authenticated Redfish collection.
4. Discovery worker persistence for auto-created groups and duplicate matching.
5. Polling scheduler with distributed leases.
6. EventService subscription reconciliation and listener validation.
7. Bulk operations with confirmation, cancellation, retry policy, and per-endpoint results.
8. Firmware artifact upload/PV storage, compatibility advisory checks, and update workflows.

