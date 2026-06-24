# FAQ

## What is Redfish Controller?

Redfish Controller is a multi-tenant application for managing Redfish BMC endpoints through a GUI and API. It supports discovery, grouping, credential scoping, trust settings, inventory, GPU normalization, advisory operations, firmware planning, events, jobs, and audit logs.

## Is it only for NVIDIA DGX systems?

No. NVIDIA DGX and GPU systems are an important use case, but the product is designed around Redfish capability detection and multi-vendor support. NVIDIA-specific behavior is handled through normalization and plugin logic rather than special-casing the entire product around one vendor.

## Does it discover new Redfish endpoints?

Yes. Endpoints can be added manually, imported from CSV, or discovered from CIDR/subnet and address inputs. Discovery probes Redfish endpoints and records capabilities and metadata that can be used for grouping and workflows.

## What does "learn capabilities" mean?

It means the application records what each endpoint exposes through Redfish service roots, resource links, actions, inventory, firmware, telemetry-related resources, and OEM data where available. It does not mean unsupervised AI training; behavior still comes from deterministic discovery, normalization, and tested plugins.

## How are credentials handled?

Credentials can be assigned at tenant, group, or endpoint scope. Credential values are encrypted and are not returned after creation. Preview endpoints can show whether a credential resolves without exposing username or password values.

## Can it handle self-signed BMC certificates?

Yes. Trust settings can be applied at tenant or group level. Operators can store CA bundles or allow insecure/self-signed behavior where policy permits it.

## Does it support multi-tenancy?

Yes. The application uses a shared application and database with tenant isolation. Group-scoped routes and RBAC are tested at the backend route level.

## Are Redfish write operations safe?

Redfish mutations are protected by RBAC, capability checks, operation previews, policy decisions, advisory mode, confirmation requirements, and audit logging. The test path is designed to validate workflows before enabling real mutation against hardware.

## How is it deployed?

The preferred deployment is Kubernetes through Helm. The chart includes the backend API, frontend, worker, Redis, TimescaleDB, migration job, firmware persistent volume, ingress options, secrets, and an optional simulator for Kind testing.

## Can I test it without real BMCs?

Yes. The Kind path can enable an in-cluster Redfish simulator and run smoke/e2e tests against the full application stack.

## What should be tested first with real hardware?

Start with a small lab set:

- One generic Redfish BMC
- One NVIDIA DGX/GPU system if available
- One endpoint with self-signed TLS
- One endpoint with limited or unusual capability exposure

Validate discovery, inventory, grouping, credential resolution, trust settings, advisory operations, and audit logs.
