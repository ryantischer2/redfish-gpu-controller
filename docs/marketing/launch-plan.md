# Launch Plan

## Launch Objective

Introduce Redfish Controller as a test-ready control plane for Redfish endpoint discovery, inventory, credential scoping, and safe operations across multi-vendor AI infrastructure.

## Launch Audience

- AI infrastructure operators
- Platform engineering teams
- Datacenter operations teams
- Security/compliance reviewers
- Lab teams validating DGX and GPU system management workflows

## Announcement Copy

Redfish Controller is now ready for lab testing.

It gives infrastructure teams a Kubernetes-first application for discovering Redfish BMC endpoints, learning capabilities, organizing endpoints into groups, assigning scoped credentials, handling self-signed BMC trust, normalizing GPU inventory, and previewing Redfish operations behind RBAC and audit controls.

Start with the Kind deployment and simulator workflow, then connect a small real fleet to validate vendor behavior.

## Short Social Copy

Redfish Controller turns scattered BMC scripts into a governed control plane: discovery, inventory, groups, credentials, trust, advisory operations, audit logs, and Helm deployment for multi-vendor Redfish fleets.

## Release Checklist

- Local `./scripts/check.sh` passes.
- GitHub Actions are green.
- Kind UI e2e passes.
- Kind simulator smoke path passes.
- README includes current setup and test instructions.
- Marketing page is available at `/marketing`.
- Demo script has been walked through once with a clean Kind deployment.
- First real-hardware pilot targets are identified.

## Channels

- GitHub README and release notes
- Internal platform engineering channel
- AI infrastructure operations channel
- Security architecture review packet
- Recorded demo using the Kind simulator
- Follow-up lab pilot with real BMC endpoints

## First Pilot Plan

1. Deploy with Helm in an isolated Kind or lab Kubernetes cluster.
2. Validate simulator workflow.
3. Add a lab tenant and admin user.
4. Add one manual endpoint.
5. Import a small CSV.
6. Run subnet discovery on a limited lab range.
7. Add scoped credentials and trust settings.
8. Validate capability snapshots and GPU inventory.
9. Preview advisory Redfish operations.
10. Review audit logs and RBAC behavior.

## Success Criteria

- Operators can discover and inspect endpoints without direct scripts.
- Credential and trust workflows work for tenant, group, and endpoint scopes.
- DGX/GPU inventory appears where the endpoint exposes usable Redfish/OEM data.
- Group-scoped users cannot see out-of-scope data.
- Redfish operations remain advisory-safe during pilot testing.
- Audit logs are useful and do not expose secrets.
