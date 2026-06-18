# Repository Guidance

## Product Context

This is a multi-tenant Redfish controller for thousands of endpoints across vendors, including NVIDIA DGX/GPU systems. Vendor differences should be handled through capability detection and plugins, with broad Redfish discovery as the fallback.

## Engineering Rules

- Use the repo skill `$redfish-dev-loop` for substantial app, security, Redfish, frontend, Helm, or test-readiness changes.
- Preserve tenant isolation on every persisted object and API route.
- Keep Redfish writes fail-closed: policy check, capability check, explicit permission, confirmation token, and audit record.
- Never return decrypted credentials or secret material from APIs, logs, test fixtures, or UI.
- Prefer capability-driven behavior over vendor-specific branches. NVIDIA support belongs in normalized plugins unless a Redfish/OEM schema requires explicit handling.
- Keep Kubernetes/Helm and local Kind testing working as first-class paths.

## Verification

Run the broad check before handoff when feasible:

```bash
./scripts/check.sh
```

Use focused checks while iterating:

```bash
.venv312/bin/python -m pytest backend/tests
.venv312/bin/python -m ruff check backend/app backend/tests
(cd frontend && npm run lint && npm run build)
helm lint charts/redfish-controller
```
