# Sales One-Pager

## Redfish Controller

One control plane for every Redfish endpoint in your AI infrastructure.

## What It Does

Redfish Controller is a multi-tenant web application for discovering, inventorying, grouping, securing, and safely operating Redfish BMC endpoints across mixed datacenter and GPU fleets. It is especially useful for AI infrastructure teams managing NVIDIA DGX/GPU systems alongside other Redfish-compatible platforms.

## Why Teams Need It

Infrastructure teams often start with scripts for BMC discovery, power actions, firmware checks, and inventory collection. Those scripts become fragile when the fleet grows, more users need access, credentials need scoping, and security teams ask who changed what. Redfish Controller adds the missing operational layer: GUI workflows, RBAC, credential scoping, audit logs, capability learning, and Kubernetes deployment.

## Key Capabilities

- Discover endpoints manually, by CSV import, or by subnet scan.
- Learn endpoint capabilities from Redfish service roots and resource graphs.
- Normalize system, firmware, and GPU details where available.
- Support tenant, group, and endpoint-scoped credentials.
- Support tenant and group trust settings for self-signed BMC certificates.
- Organize endpoints into editable groups, including auto-discovered groups.
- Preview Redfish operations before advisory or approved execution.
- Maintain jobs, events, audit logs, and operation history.
- Deploy with Helm, including API, frontend, worker, Redis, TimescaleDB, and optional simulator.

## Best-Fit Environments

- AI clusters with NVIDIA DGX, HGX, GB200, B200, H100, H200, or similar GPU platforms.
- Multi-vendor Redfish BMC fleets.
- Kubernetes-first platform teams.
- Environments that need multi-user access, tenant isolation, and auditability.
- Labs moving toward production-grade BMC operations.

## Differentiation

Redfish Controller is not just a dashboard. It is designed as a control plane:

- Capability detection drives behavior.
- Vendor-specific differences are normalized through plugins and discovery.
- Redfish mutations are guarded by permission, preview, policy, confirmation, and audit requirements.
- Multi-tenancy and group-scoped access are built into the backend, not bolted onto the UI.
- The entire local validation path can run in Kind before touching real BMCs.

## Security Story

- Tenant isolation for all core data routes.
- Group-scoped endpoint access.
- RBAC permissions for endpoint, credential, trust, firmware, job, audit, and Redfish operations.
- Credential values are encrypted and never returned after creation.
- Audit records redact secret-like values at storage and response boundaries.
- Agent plan history is scoped and sanitized.
- Redfish write workflows remain advisory-safe unless explicitly enabled and approved.

## Deployment

Redfish Controller is Kubernetes-first and ships with a Helm chart for the full application stack:

- FastAPI backend
- Next.js frontend
- Celery worker
- Redis
- TimescaleDB metrics/event store
- Firmware artifact persistent volume
- Optional simulator for Kind smoke testing

## Call To Action

Start with the Kind deployment, validate the simulator workflow, then connect a small lab subnet or a few real BMC endpoints for discovery and advisory operation testing.
