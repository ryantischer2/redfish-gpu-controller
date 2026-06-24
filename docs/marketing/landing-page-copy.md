# Landing Page Copy

## SEO

Title: Redfish Controller | Multi-Tenant Redfish Control Plane for AI Infrastructure

Description: Discover, inventory, group, audit, and safely operate Redfish BMC endpoints across multi-vendor GPU and datacenter fleets with a Kubernetes-first control plane.

## Hero

Headline: Redfish Controller

Subheadline: One control plane for every Redfish endpoint in your AI infrastructure.

Body: Discover BMCs, learn their capabilities, normalize GPU inventory, assign scoped credentials, and run safe Redfish workflows from a tenant-aware GUI built for production operations.

Primary CTA: Start Testing

Secondary CTA: View Architecture

Trust Line: Built for multi-vendor Redfish fleets, NVIDIA DGX/GPU systems, tenant isolation, RBAC, audit trails, and Kubernetes deployment.

## Problem Section

Headline: Redfish gives you an API. Fleets give you variance.

Body: Real BMC environments mix vendors, firmware versions, self-signed certificates, OEM resources, incomplete capability exposure, and high-risk power or firmware actions. Scripts work until they need RBAC, audit trails, delegation, credential scoping, and repeatable testing.

## Solution Section

Headline: A governed operational surface for BMC fleets.

Cards:

- Discover: Add endpoints manually, import CSVs, or scan subnets. Record what each endpoint actually exposes.
- Organize: Group systems manually or automatically from discovered Redfish metadata. Place endpoints in more than one group.
- Secure: Assign tenant, group, or endpoint credentials. Keep secrets out of responses and audit records.
- Operate: Preview Redfish actions, enforce policy, require permissions, and keep every operation advisory-safe until explicitly approved.
- Normalize: Capture capability snapshots, inventory, firmware, telemetry-ready metrics, and NVIDIA GPU platform details.
- Deploy: Install with Helm into Kubernetes, including API, frontend, worker, Redis, TimescaleDB, and simulator support.

## Audience Section

Headline: Built for the teams who own the metal.

Bullets:

- AI infrastructure teams operating DGX, HGX, GB-series, H-series, and other GPU systems.
- Platform teams standardizing internal bare-metal workflows.
- Datacenter teams moving from scripts to controlled multi-user operations.
- Security teams that need tenant isolation, audit logging, and least-privilege access.

## Feature Section

Headline: Everything needed for a testable Redfish control plane.

Feature Groups:

- Endpoint onboarding: manual add, CSV import, subnet discovery, simulator-backed testing.
- Inventory and capability learning: service root probing, graph exploration, firmware inventory, GPU normalization.
- Group model: tenant-aware groups, auto-discovered groups, editable groups, many-to-many endpoint assignment.
- Credential model: tenant, group, and endpoint credentials with resolution previews and secret redaction.
- Trust model: tenant and group trust settings for self-signed BMC certificates.
- Safety model: RBAC, operation previews, confirmation tokens, advisory execution, policy checks, audit logs.
- Kubernetes model: Helm chart, worker deployment, Redis, TimescaleDB metrics store, persistent firmware volume, Kind smoke tests.

## Proof Section

Headline: Designed to be tested before it touches real hardware.

Body: The local Kind path deploys the full stack and runs simulator-backed smoke tests. Backend tests cover route scoping, audit redaction, operation safety, discovery, trust, credentials, firmware planning, and NVIDIA plugin normalization.

## Final CTA

Headline: Bring your BMC fleet under control.

Body: Start with Kind, connect a small lab subnet, then validate discovery and advisory workflows against real Redfish endpoints.

CTA: Start the Kind test path
