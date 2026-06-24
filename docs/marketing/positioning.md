# Positioning

## Product Name

Redfish Controller

## Category

Multi-tenant Redfish endpoint control plane for GPU, AI, and datacenter infrastructure operations.

## Tagline

One control plane for every Redfish endpoint in your AI infrastructure.

## One-Sentence Description

Redfish Controller discovers BMC endpoints, learns their capabilities, organizes them by tenant and group, and gives operators a safe, audited GUI for inventory, credentials, firmware planning, and advisory Redfish actions.

## Elevator Pitch

Modern AI infrastructure is full of BMC endpoints, vendor-specific Redfish behavior, GPU platform details, and operational risk. Redfish Controller gives platform and infrastructure teams one Kubernetes-first application to discover endpoints, normalize GPU and system inventory, manage credentials and trust settings, and run Redfish workflows behind RBAC, confirmation, advisory safeguards, and audit logging.

## Ideal Users

- AI infrastructure operations teams managing DGX, HGX, GB200, H100/H200, B-series, or other GPU systems.
- Platform engineering teams building internal control planes for bare-metal and accelerated compute.
- Datacenter operations teams standardizing Redfish workflows across mixed BMC vendors.
- Security and compliance teams that need tenant isolation, RBAC, audit trails, and credential controls.

## Core Buyer Pain

Redfish is standardized, but real fleets are not. Operators still deal with vendor differences, self-signed BMC TLS, credential sprawl, risky bulk actions, incomplete inventory, and scripts that are difficult to audit or delegate safely.

## Value Proposition

Redfish Controller turns a scattered BMC fleet into a governed operational surface:

- Find endpoints through manual add, CSV import, or subnet discovery.
- Learn capabilities from the endpoint instead of hard-coding vendor assumptions.
- Normalize inventory and GPU platform details where Redfish and OEM resources expose them.
- Assign credentials at tenant, group, or endpoint scope without echoing secrets.
- Protect Redfish mutations with RBAC, previews, advisory mode, confirmations, and audit logs.
- Deploy the whole stack with Helm, including API, frontend, worker, Redis, TimescaleDB, and simulator support for Kind testing.

## Messaging Pillars

### Discover

Automatically find and onboard Redfish endpoints across subnets, CSV files, and manually entered targets.

### Understand

Capture capability snapshots, inventory, GPU details, firmware state, and Redfish resource graphs from each endpoint.

### Control

Use tenant-aware groups, scoped credentials, trust settings, RBAC, and safe Redfish operation previews.

### Prove

Keep audit trails, event logs, job history, and testable Kubernetes deployments for operational accountability.

## Differentiators

- Capability detection first, vendor-specific handling second.
- NVIDIA DGX/GPU normalization without treating NVIDIA as privileged over other vendors.
- Multi-tenant design with tenant and group isolation built into the data model and route tests.
- Advisory Redfish action workflow designed for safe testing before mutation.
- Kubernetes-first packaging with Helm and Kind verification.
- Local Redfish simulator path for demos, smoke tests, and CI-friendly validation.

## Proof Points

- Backend, frontend, Helm, audit, security, and Kind UI e2e checks are automated.
- The test suite covers RBAC, group-scoped data access, audit redaction, operation guards, capability discovery, credential resolution, trust settings, and NVIDIA plugin normalization.
- The product can run locally in Kind with bundled dependencies and a simulator-backed smoke path.

## Tone

Direct, technical, and operational. This is not a generic fleet dashboard; it is a control plane for people responsible for expensive, risky infrastructure.
