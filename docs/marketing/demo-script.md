# Demo Script

## Demo Goal

Show that Redfish Controller can onboard endpoints, organize them, resolve credentials, discover capabilities, and safely preview Redfish operations with auditability.

## Setup

Use the Kind deployment with the simulator enabled, or connect to a small lab subnet with disposable BMC targets.

Recommended starting point:

```bash
./scripts/kind-dev.sh
```

Then open the frontend and use Local setup with the platform token:

```text
local-kind-platform-admin-token
```

## 8-Minute Walkthrough

### 1. Frame The Problem

Script: "Redfish is the standard, but real fleets still vary by vendor, firmware, certificate setup, and operational policy. This app gives operators one governed place to discover and safely operate BMC endpoints."

### 2. Show The Fleet Dashboard

Point out:

- Endpoint status
- Reachable vs degraded systems
- GPU systems
- Jobs, events, and audit sections

### 3. Create A Group

Create a group such as `lab-gpu-rack-a`.

Script: "Groups are tenant-aware and editable. Discovered metadata can auto-place endpoints, but operators can still curate group membership."

### 4. Add Or Discover An Endpoint

Use a simulator endpoint or manually add a lab BMC.

Script: "Endpoints can come from manual entry, CSV import, or subnet discovery."

### 5. Add Credentials And Trust

Add a tenant, group, or endpoint credential. Add a trust setting for self-signed lab BMC certificates if needed.

Script: "Credentials resolve by endpoint, group, then tenant scope. Secrets are stored encrypted and never echoed back."

### 6. Open Endpoint Detail

Show capability snapshots and resource graph details.

Script: "The app learns what the endpoint exposes instead of assuming every BMC behaves the same."

### 7. Preview A Redfish Operation

Run an advisory reset preview against the simulator or disposable target.

Script: "This is the safety model: permissions, preview, policy checks, advisory behavior, confirmation, and audit trail before dangerous mutation."

### 8. Show Audit Logs

Open audit logs and point out that sensitive material is redacted.

Script: "The security story is not only authentication. It is tenant isolation, group scope, redaction, and durable accountability."

## Demo Close

Script: "The next step is to connect a small real fleet and let discovery show which vendor-specific capabilities need normalization rules or plugins."
