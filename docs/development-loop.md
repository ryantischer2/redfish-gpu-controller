# Multi-Agent Development Loop

Use this loop for changes that affect Redfish access, firmware workflows, agent behavior, security boundaries, or production deployment.

## Required Review Agents

- `ArchitectureReviewer`: module boundaries, persistence design, worker responsibilities, migration risk.
- `SecurityReviewer`: auth, tenant isolation, RBAC, credential handling, auditability, TLS trust, Kubernetes defaults.
- `RedfishSafetyReviewer`: no arbitrary Redfish HTTP exposure, read-only exploration, action allowlists, task tracking, firmware fail-closed behavior.
- `MaintainabilityReviewer`: typing, service boundaries, duplication, clear interfaces, manageable worker code.
- `TestReviewer`: fixtures, unit/integration coverage, policy tests, worker idempotency, regression tests.
- `FrontendReviewer`: operator workflow clarity, safety approvals, plan review, dashboard/report DSL presentation.

## Loop

1. Implement a narrow change behind safe defaults or feature flags.
2. Run automated checks:
   - backend syntax and tests
   - frontend typecheck/build
   - npm audit
   - Helm lint/template when Helm is available
3. Ask review agents to inspect their scopes in parallel.
4. Classify findings:
   - `P0`: must fix before merge
   - `P1`: should fix in the same iteration unless blocked
   - `P2`: track as follow-up
5. Fix P0/P1 items.
6. Re-run checks.
7. Record unresolved risks in the final handoff.

## Current P0 Guardrails

- The agent only plans deterministic tool calls from `backend/app/agent/tool_registry.py`.
- Redfish graph exploration uses read-only `GET` requests through `backend/app/redfish/client.py`.
- Generic operation jobs are allowlisted and require server-side confirmation tokens.
- Firmware execution remains disabled by default with `FIRMWARE_EXECUTION_ENABLED=false`.
- Dashboard/report generation uses a constrained JSON DSL, not generated SQL.

## Known Required Hardening

- Replace development `X-Tenant-ID` / `X-User-ID` plumbing with real JWT/OIDC session auth.
- Enforce RBAC and group-scoped permissions on every agent tool and route.
- Add immutable audit storage or append-only audit controls.
- Add EventService subscription token validation.
- Add worker leases for exploration, polling, firmware execution, and task monitoring.
- Add Helm/Kubernetes hardening: NetworkPolicies, pod security contexts, Redis auth, TLS-on ingress defaults, and secret validation.

