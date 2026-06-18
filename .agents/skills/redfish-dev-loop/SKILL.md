---
name: redfish-dev-loop
description: Use for substantial work on this Redfish controller app, especially Redfish access, endpoint discovery, credentials, multi-tenancy, RBAC, Kubernetes, Helm, frontend workflows, or production test readiness. Runs a specialist-agent review loop before final handoff.
---

# Redfish Development Loop

Use this workflow for any non-trivial change to the Redfish controller. Keep the main agent responsible for implementation and final decisions; use subagents to reduce blind spots.

## Agent Lanes

Spawn parallel subagents when the user asks for the loop, subagents, production readiness, security review, or a substantial app change.

- **Security/RBAC reviewer**: auth, tenant isolation, credential handling, TLS trust, audit logs, Redfish write authorization.
- **Maintainability/API reviewer**: module boundaries, route shape, schemas, service responsibilities, scale risks, frontend/API fit.
- **K8s/Test reviewer**: Helm, Kind path, migrations, workers, metrics store, local scripts, CI-quality checks.
- **Redfish safety reviewer**: capability detection, read-only discovery defaults, mutation allowlists, dry-run/confirmation behavior.

Use explorers for read-only review and workers only when write scopes are disjoint. Tell workers they are not alone in the codebase and must not revert unrelated edits.

## Main Loop

1. Inspect the current tree and active git status before editing.
2. Make the smallest useful production-facing change.
3. Run focused checks while agents review in parallel.
4. Classify findings:
   - `P0`: fix before test handoff.
   - `P1`: fix in the same iteration unless blocked.
   - `P2`: create or reference a follow-up issue.
5. Integrate P0/P1 fixes.
6. Re-run verification and report remaining risk.

## Required Verification

Prefer `./scripts/check.sh` for the full local pass. When narrowing scope, run the relevant commands:

```bash
.venv312/bin/python -m pytest backend/tests
.venv312/bin/python -m ruff check backend/app backend/tests
(cd frontend && npm run lint && npm run build)
helm lint charts/redfish-controller
```

For user-visible frontend changes, start the dev server and verify the page in a browser.

## Product Guardrails

- Treat all vendors equally; NVIDIA/DGX behavior must come from capability detection or plugin normalization, not hard-coded privilege.
- Endpoints can belong to multiple groups; auto-discovered groups must remain editable by users.
- Credentials can apply at tenant, group, or endpoint scope and must never be echoed after creation.
- Redfish mutation must be advisory/dry-run safe unless explicit policy, permission, confirmation, and audit requirements are met.
- Tenant isolation is mandatory; every data route must scope by tenant.
- Kubernetes-first testing must stay viable with Kind and Helm.
