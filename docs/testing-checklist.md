# Testing Checklist

Use this checklist for the local Kind handoff pass before testing against real BMCs.

## Environment

- Run `./scripts/kind-dev.sh`.
- Confirm `http://127.0.0.1:8001/readyz` returns `{"status":"ready"}`.
- Open `http://127.0.0.1:3001/`.
- Use local setup with platform token `local-kind-platform-admin-token`.
- Confirm the auth panel changes from demo data to a live tenant and shows `tenant_admin`.
- Run the browser smoke pass with `./scripts/kind-ui-e2e.sh`.

## Inventory And Navigation

- Confirm fleet status totals match the endpoint table.
- Confirm the endpoint table shows the loaded endpoint count.
- If the UI reaches the endpoint load cap, confirm the cap note is visible.
- Open at least one endpoint detail page.
- Confirm empty graph states render cleanly when no resource graph exists.
- Confirm a missing endpoint URL renders `Endpoint Not Found`, not a framework error page.
- Confirm sidebar anchors land on Endpoints, Agent, Groups, GPU Inventory, Credentials, Trust, Approvals, Reports, Jobs, Events, and Audit.

## Intake Workflows

- Create a manual endpoint with hostname, address, and port.
- Create a group and verify it appears in group dropdowns.
- Preview a valid CSV import and confirm created, updated, skipped, and error counts.
- Preview an invalid CSV and confirm row or column errors are visible.
- Import only after a successful preview token exists.
- Queue discovery by direct address.
- Queue discovery by CIDR in a disposable lab range only.
- Verify group assignment and self-signed TLS options are present only for users with the right permissions.

## Credentials And Trust

- Save tenant-scoped credentials.
- Save group-scoped credentials.
- Save endpoint-scoped credentials.
- Confirm password values never appear in the credential list, jobs, or audit display.
- Save a CA-bundle trust setting.
- Save an insecure/self-signed trust setting only with `trust:insecure`.
- Confirm users without trust permissions cannot see trust write controls.

## Redfish Operation Safety

- Preview with no selected endpoint and confirm a validation error.
- Seed the local reset fixture for the simulator endpoint.
- Preview an advisory reset and confirm required permissions, required capabilities, and blockers render.
- Submit the preview and confirm the UI says no Redfish write was dispatched in advisory mode.
- Confirm the job list and audit log show the advisory operation.
- Try a capability-mismatched operation and confirm preview reports blockers.
- Paste additional endpoint UUIDs and confirm they are included in preview.
- Confirm invalid pasted endpoint IDs are rejected before the API call.
- Confirm reused, tampered, or expired confirmation tokens are rejected through API tests.

## Firmware, Agent, And Reports

- Draft a firmware plan with at least one selected endpoint.
- Confirm maintenance-window plans require a maintenance window.
- Confirm external artifact URL metadata appears in firmware artifacts.
- Confirm high-risk plans appear in approvals.
- Create an agent plan and confirm it remains advisory/approval-gated.
- Create a dashboard draft and confirm it appears in Dashboards & Reports.

## RBAC And Tenant Isolation

- Sign in as tenant admin and confirm all expected controls are visible.
- Sign in as operator and confirm write controls match granted permissions.
- Sign in as viewer and confirm write forms are hidden.
- Test a group-scoped user and confirm endpoint detail, credentials, jobs, audit logs, GPU inventory, firmware plans, and capability routes hide out-of-scope resources.
- Confirm denied writes produce API errors and audit denial records where expected.
- Confirm suspended tenants cannot access authenticated routes.

## Events, Audit, And Secret Redaction

- In production config, confirm missing `EVENT_INGEST_SECRET` returns 503.
- Confirm wrong event ingest secret returns 403.
- Confirm correct event ingest secret accepts a test event.
- Confirm a foreign-tenant `EndpointId` is ignored.
- Confirm audit logs do not expose passwords, PEM bodies, confirmation tokens, CSV preview tokens, virtual-media image credentials, or encrypted execution parameters.

## Scale Pass

- Seed or import more than 1,000 endpoints in a disposable tenant.
- Confirm the UI follows endpoint cursors beyond the first backend page.
- Confirm operation and firmware forms can target endpoints outside the visible picker by pasted UUID.
- Confirm page render remains usable with thousands of loaded endpoints.
- Run `./scripts/check.sh` after any code or chart change.
- Run `./scripts/kind-smoke.py` against the live Kind port-forward before handing off.
- Run `./scripts/kind-ui-e2e.sh` against the live Kind port-forward before handing off UI changes.
