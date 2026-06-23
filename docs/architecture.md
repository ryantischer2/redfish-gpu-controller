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
- Signed bearer tokens identify the tenant and actor; optional development header auth is disabled by default and cannot be used for production live operations.
- Tenant memberships derive action permissions from roles plus additive explicit permissions.
- `TenantMembership.group_permissions.endpoint_group_ids` can constrain non-admin users to specific endpoint groups; missing scope means tenant-wide access, while an explicit empty scope fails closed.
- App credentials are encrypted before storage with `CREDENTIAL_MASTER_KEY`.
- Audit records are created for writes and sensitive reads.
- Insecure TLS trust settings are tenant/group scoped and auditable.

## Redfish Strategy

The controller treats vendors equally. It starts with Redfish service-root discovery and capability detection, then stores observed service-root metadata as inventory. NVIDIA DGX/GPU behavior should be implemented through detected Redfish and OEM resources instead of vendor-first branching.

## MVP Implementation Order

1. OIDC provider configuration and external identity mapping.
2. Endpoint details view with inventory/resource navigation.
3. Authenticated Redfish collection using resolved credentials.
4. Discovery worker persistence for auto-created groups and duplicate matching.
5. Polling scheduler with distributed leases.
6. EventService subscription reconciliation and listener validation.
7. Bulk operations with cancellation, retry policy, and per-endpoint results.
8. Firmware artifact upload/PV storage, compatibility advisory checks, and update workflows.
9. Fine-grained group-scoped write policies beyond the current fail-closed tenant-level write guard.
