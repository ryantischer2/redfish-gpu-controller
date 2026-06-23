"use client";

import { useActionState } from "react";
import { Bot, DatabaseZap, FileUp, KeyRound, PlayCircle, ScrollText, ShieldCheck, Zap } from "lucide-react";
import {
  createAgentPlanAction,
  createCredentialCandidate,
  createDashboardDraftAction,
  createEndpointGroup,
  createFirmwarePlanAction,
  createTrustBundleAction,
  createManualEndpoint,
  previewRedfishOperationAction,
  queueSubnetDiscovery,
  reviewEndpointCsvAction,
  seedResetFixture,
  submitRedfishOperationAction
} from "./actions";
import type { CsvImportActionState, OperationActionState, WorkflowActionState } from "./actions";
import type { Endpoint, Group, RedfishOperationName } from "@/lib/api";

type WorkflowFormsProps = {
  groups: Group[];
  endpoints: Endpoint[];
  testFixturesEnabled: boolean;
  canUseAgent: boolean;
  canManageTrust: boolean;
  canCreateDashboards: boolean;
};

const initialWorkflowActionState: WorkflowActionState = {
  status: "idle",
  message: ""
};

const initialOperationActionState: OperationActionState = {
  status: "idle",
  message: ""
};

const initialCsvActionState: CsvImportActionState = {
  status: "idle",
  message: ""
};

const operationOptions: { value: RedfishOperationName; label: string }[] = [
  { value: "reset", label: "Reset" },
  { value: "power_on", label: "Power on" },
  { value: "power_off", label: "Power off" },
  { value: "power_cycle", label: "Power cycle" },
  { value: "boot_override", label: "Boot override" },
  { value: "bios_settings", label: "BIOS settings" },
  { value: "virtual_media_attach", label: "Attach virtual media" },
  { value: "virtual_media_detach", label: "Detach virtual media" }
];

function FormStatus({ message, status }: { message: string; status: string }) {
  if (!message) {
    return null;
  }

  return (
    <span className="subtle" role={status === "error" ? "alert" : "status"}>
      {message}
    </span>
  );
}

export function WorkflowForms({
  groups,
  endpoints,
  testFixturesEnabled,
  canUseAgent,
  canManageTrust,
  canCreateDashboards
}: WorkflowFormsProps) {
  const [endpointState, endpointAction, endpointPending] = useActionState(
    createManualEndpoint,
    initialWorkflowActionState
  );
  const [discoveryState, discoveryAction, discoveryPending] = useActionState(
    queueSubnetDiscovery,
    initialWorkflowActionState
  );
  const [groupState, groupAction, groupPending] = useActionState(createEndpointGroup, initialWorkflowActionState);
  const [credentialState, credentialAction, credentialPending] = useActionState(
    createCredentialCandidate,
    initialWorkflowActionState
  );
  const [trustState, trustAction, trustPending] = useActionState(createTrustBundleAction, initialWorkflowActionState);
  const [csvState, csvAction, csvPending] = useActionState(reviewEndpointCsvAction, initialCsvActionState);
  const [fixtureState, fixtureAction, fixturePending] = useActionState(seedResetFixture, initialWorkflowActionState);
  const [agentState, agentAction, agentPending] = useActionState(createAgentPlanAction, initialWorkflowActionState);
  const [dashboardState, dashboardAction, dashboardPending] = useActionState(
    createDashboardDraftAction,
    initialWorkflowActionState
  );
  const [firmwarePlanState, firmwarePlanAction, firmwarePlanPending] = useActionState(
    createFirmwarePlanAction,
    initialWorkflowActionState
  );
  const [operationPreviewState, operationPreviewAction, operationPreviewPending] = useActionState(
    previewRedfishOperationAction,
    initialOperationActionState
  );
  const [operationSubmitState, operationSubmitAction, operationSubmitPending] = useActionState(
    submitRedfishOperationAction,
    initialOperationActionState
  );
  const preview = operationPreviewState.preview;

  return (
    <section className="forms" aria-label="Primary workflows">
      <form className="form-block operation-block" id="redfish-operation" action={operationPreviewAction}>
        <div className="operation-heading">
          <div>
            <h3>Redfish Operation Preview</h3>
            <span className="subtle">Preview first; submit remains advisory unless execution is explicitly enabled.</span>
          </div>
          <ShieldCheck size={18} />
        </div>
        <div className="operation-grid">
          <div className="field">
            <label htmlFor="operation">Operation</label>
            <select id="operation" name="operation" defaultValue={preview?.operation ?? "reset"}>
              {operationOptions.map((operation) => (
                <option key={operation.value} value={operation.value}>
                  {operation.label}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="boot-target">Boot target</label>
            <input id="boot-target" name="boot_target" placeholder="Pxe, Hdd, UefiTarget" />
          </div>
          <div className="field">
            <label htmlFor="virtual-media-image">Media image</label>
            <input id="virtual-media-image" name="virtual_media_image" placeholder="https://repo/image.iso" />
          </div>
          <div className="field">
            <label htmlFor="bios-attribute-name">BIOS attribute</label>
            <input id="bios-attribute-name" name="bios_attribute_name" placeholder="ProcTurboMode" />
          </div>
          <div className="field">
            <label htmlFor="bios-attribute-value">BIOS value</label>
            <input id="bios-attribute-value" name="bios_attribute_value" placeholder="Enabled" />
          </div>
        </div>
        <div className="endpoint-picker" aria-label="Operation target endpoints">
          {endpoints.slice(0, 12).map((endpoint) => (
            <label className="check-row" key={endpoint.id}>
              <input
                type="checkbox"
                name="endpoint_ids"
                value={endpoint.id}
                defaultChecked={preview?.endpoint_ids.includes(endpoint.id) ?? false}
              />
              <span>
                <strong>{endpoint.hostname}</strong>
                <span className="subtle">
                  {endpoint.status} · {endpoint.vendor ?? "Unknown"} · {endpoint.address}
                </span>
              </span>
            </label>
          ))}
        </div>
        <button className="button primary" title="Preview Redfish operation" disabled={operationPreviewPending}>
          <Zap size={16} /> {operationPreviewPending ? "Previewing" : "Preview Operation"}
        </button>
        <FormStatus message={operationPreviewState.message} status={operationPreviewState.status} />
        {preview ? <OperationPreviewSummary endpoints={endpoints} state={operationPreviewState} /> : null}
      </form>

      {preview ? (
        <form className="form-block operation-submit-block" action={operationSubmitAction}>
          <h3>Submit Previewed Operation</h3>
          <input type="hidden" name="operation" value={preview.operation} />
          <input type="hidden" name="confirmation_token" value={preview.confirmation_token} />
          <input type="hidden" name="parameters_json" value={operationPreviewState.parameterJson ?? "{}"} />
          <input type="hidden" name="advisory_only" value={String(preview.advisory_only)} />
          {preview.endpoint_ids.map((endpointId) => (
            <input key={endpointId} type="hidden" name="endpoint_ids" value={endpointId} />
          ))}
          <button className="button primary" title="Submit previewed operation" disabled={operationSubmitPending}>
            <ShieldCheck size={16} /> {operationSubmitPending ? "Submitting" : "Submit Preview"}
          </button>
          <FormStatus message={operationSubmitState.message} status={operationSubmitState.status} />
        </form>
      ) : null}

      <form className="form-block" id="manual-endpoint" action={endpointAction}>
        <h3>Manual Endpoint</h3>
        <div className="field">
          <label htmlFor="hostname">Hostname</label>
          <input id="hostname" name="hostname" placeholder="bmc-hostname" required />
        </div>
        <div className="field">
          <label htmlFor="address">Address</label>
          <input id="address" name="address" placeholder="10.0.0.15" required />
        </div>
        <div className="field">
          <label htmlFor="port">Port</label>
          <input id="port" name="port" defaultValue="443" inputMode="numeric" />
        </div>
        <input type="hidden" name="scheme" value="https" />
        <input type="hidden" name="verify_tls" value="on" />
        <button className="button primary" title="Add endpoint" disabled={endpointPending}>
          <DatabaseZap size={16} /> {endpointPending ? "Adding" : "Add Endpoint"}
        </button>
        <FormStatus message={endpointState.message} status={endpointState.status} />
      </form>

      <form className="form-block" id="create-group" action={groupAction}>
        <h3>Endpoint Group</h3>
        <div className="field">
          <label htmlFor="group-name">Name</label>
          <input id="group-name" name="name" placeholder="Lab BMCs" required />
        </div>
        <div className="field">
          <label htmlFor="group-description">Description</label>
          <input id="group-description" name="description" placeholder="Local test discovery cohort" />
        </div>
        <button className="button primary" title="Create endpoint group" disabled={groupPending}>
          <DatabaseZap size={16} /> {groupPending ? "Creating" : "Create Group"}
        </button>
        <FormStatus message={groupState.message} status={groupState.status} />
      </form>

      <form className="form-block" id="subnet-discovery" action={discoveryAction}>
        <h3>Discovery</h3>
        <div className="field">
          <label htmlFor="cidrs">CIDRs</label>
          <input id="cidrs" name="cidrs" placeholder="10.44.0.0/18" />
        </div>
        <div className="field">
          <label htmlFor="addresses">Addresses</label>
          <input
            id="addresses"
            name="addresses"
            placeholder="bmc-01.example.com, 10.44.2.10"
          />
        </div>
        <div className="field">
          <label htmlFor="ports">Ports</label>
          <input id="ports" name="ports" placeholder="443,80,8443" defaultValue="443,80,8443" />
        </div>
        <div className="field">
          <label htmlFor="assign-group">Assign group</label>
          <select id="assign-group" name="assign_group_id">
            <option value="">No group</option>
            {groups.map((group) => (
              <option value={group.id} key={group.id}>
                {group.name}
              </option>
            ))}
          </select>
        </div>
        <label className="check-row compact-check" htmlFor="allow-insecure-tls">
          <input id="allow-insecure-tls" name="allow_insecure_tls" type="checkbox" />
          <span>Allow self-signed lab BMC certificates</span>
        </label>
        <input type="hidden" name="concurrency" value="128" />
        <input type="hidden" name="timeout_seconds" value="3" />
        <button className="button primary" title="Start discovery" disabled={discoveryPending}>
          <PlayCircle size={16} /> {discoveryPending ? "Queueing" : "Queue Scan"}
        </button>
        <FormStatus message={discoveryState.message} status={discoveryState.status} />
      </form>

      <form className="form-block" id="credential-candidate" action={credentialAction}>
        <h3>Credential Candidate</h3>
        <div className="field">
          <label htmlFor="credential-name">Name</label>
          <input id="credential-name" name="name" placeholder="Production BMC read" required />
        </div>
        <div className="field">
          <label htmlFor="group">Group</label>
          <select id="group" name="group_id">
            <option value="">Tenant default</option>
            {groups.map((group) => (
              <option value={group.id} key={group.id}>
                {group.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="credential-endpoint">Endpoint override</label>
          <select id="credential-endpoint" name="endpoint_id">
            <option value="">No endpoint override</option>
            {endpoints.map((endpoint) => (
              <option value={endpoint.id} key={endpoint.id}>
                {endpoint.hostname}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="username">Username</label>
          <input id="username" name="username" autoComplete="username" required />
        </div>
        <div className="field">
          <label htmlFor="password">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" required />
        </div>
        <div className="field">
          <label htmlFor="priority">Priority</label>
          <input id="priority" name="priority" defaultValue="100" inputMode="numeric" />
        </div>
        <button className="button primary" title="Store encrypted credential" disabled={credentialPending}>
          <KeyRound size={16} /> {credentialPending ? "Saving" : "Save Credential"}
        </button>
        <FormStatus message={credentialState.message} status={credentialState.status} />
      </form>

      {canManageTrust ? (
        <form className="form-block" id="trust-settings" action={trustAction}>
          <h3>Trust Settings</h3>
          <div className="field">
            <label htmlFor="trust-name">Name</label>
            <input id="trust-name" name="name" placeholder="Lab BMC trust" required />
          </div>
          <div className="field">
            <label htmlFor="trust-group">Group</label>
            <select id="trust-group" name="group_id">
              <option value="">Tenant default</option>
              {groups.map((group) => (
                <option value={group.id} key={group.id}>
                  {group.name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="pem-bundle">CA certificate bundle</label>
            <textarea id="pem-bundle" name="pem_bundle" rows={5} placeholder="-----BEGIN CERTIFICATE-----" />
          </div>
          <label className="check-row compact-check" htmlFor="trust-allow-insecure">
            <input id="trust-allow-insecure" name="allow_insecure" type="checkbox" />
            <span>High-risk: disable TLS certificate verification for this scope</span>
          </label>
          <button className="button primary" title="Save BMC TLS trust setting" disabled={trustPending}>
            <ShieldCheck size={16} /> {trustPending ? "Saving" : "Save Trust"}
          </button>
          <FormStatus message={trustState.message} status={trustState.status} />
        </form>
      ) : null}

      <form className="form-block" id="csv-import" action={csvAction}>
        <h3>CSV Import</h3>
        <div className="field">
          <label htmlFor="csv-file">File</label>
          <input id="csv-file" name="file" type="file" accept=".csv,text/csv" required />
        </div>
        <CsvPreviewSummary state={csvState} />
        <div className="button-row">
          <button className="button" name="csv_intent" value="preview" title="Preview endpoint CSV" disabled={csvPending}>
            <FileUp size={16} /> {csvPending ? "Checking" : "Preview"}
          </button>
          <button
            className="button primary"
            name="csv_intent"
            value="import"
            title="Import reviewed endpoint CSV"
            disabled={csvPending || !csvState.preview?.preview_token}
          >
            <PlayCircle size={16} /> {csvPending ? "Importing" : "Import Reviewed CSV"}
          </button>
        </div>
        <FormStatus message={csvState.message} status={csvState.status} />
      </form>

      {testFixturesEnabled ? (
        <form className="form-block" id="test-fixture" action={fixtureAction}>
          <h3>Local Test Fixture</h3>
          <div className="field">
            <label htmlFor="fixture-endpoint">Endpoint</label>
            <select id="fixture-endpoint" name="endpoint_id">
              <option value="">Choose endpoint</option>
              {endpoints.map((endpoint) => (
                <option value={endpoint.id} key={endpoint.id}>
                  {endpoint.hostname}
                </option>
              ))}
            </select>
          </div>
          <button className="button primary" title="Seed local Redfish reset capability" disabled={fixturePending}>
            <ShieldCheck size={16} /> {fixturePending ? "Seeding" : "Seed Reset Fixture"}
          </button>
          <FormStatus message={fixtureState.message} status={fixtureState.status} />
        </form>
      ) : null}

      <form className="form-block" id="firmware-plan" action={firmwarePlanAction}>
        <h3>Firmware Plan</h3>
        <div className="field">
          <label htmlFor="firmware-component-class">Component</label>
          <select id="firmware-component-class" name="component_class" defaultValue="gpu_tray">
            <option value="gpu_tray">GPU tray</option>
            <option value="bmc">BMC</option>
            <option value="bios">BIOS</option>
            <option value="erot">EROT</option>
            <option value="nvlink_switch">NVLink switch</option>
            <option value="firmware">Generic firmware</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="firmware-target-version">Target version</label>
          <input id="firmware-target-version" name="target_version" placeholder="Q3-baseline" required />
        </div>
        <div className="field">
          <label htmlFor="firmware-artifact-name">Artifact name</label>
          <input id="firmware-artifact-name" name="artifact_name" placeholder="DGX GPU tray bundle" required />
        </div>
        <div className="field">
          <label htmlFor="firmware-artifact-version">Artifact version</label>
          <input id="firmware-artifact-version" name="artifact_version" placeholder="24.09.1" />
        </div>
        <div className="field">
          <label htmlFor="firmware-artifact-uri">Artifact URI</label>
          <input id="firmware-artifact-uri" name="artifact_uri" placeholder="https://repo.example/fw.bin" required />
        </div>
        <div className="field">
          <label htmlFor="firmware-apply-time">Apply time</label>
          <select id="firmware-apply-time" name="apply_time" defaultValue="maintenance_window">
            <option value="maintenance_window">Maintenance window</option>
            <option value="on_reset">On reset</option>
            <option value="immediate">Immediate</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="maintenance-window-id">Maintenance window</label>
          <input id="maintenance-window-id" name="maintenance_window_id" placeholder="mw-2026-q3-ring1" />
        </div>
        <div className="field">
          <label htmlFor="manual-target-device-ids">Additional endpoint IDs</label>
          <input
            id="manual-target-device-ids"
            name="manual_target_device_ids"
            placeholder="uuid-1, uuid-2"
          />
        </div>
        <div className="endpoint-picker">
          {endpoints.length === 0 ? (
            <span className="subtle">Add or discover endpoints before drafting firmware plans.</span>
          ) : (
            endpoints.slice(0, 8).map((endpoint) => (
              <label className="check-row" key={endpoint.id}>
                <input name="target_device_ids" type="checkbox" value={endpoint.id} />
                <span>
                  {endpoint.hostname}
                  <small>{endpoint.vendor ?? "Unknown"} · {endpoint.status}</small>
                </span>
              </label>
            ))
          )}
        </div>
        <button className="button primary" title="Create firmware plan" disabled={firmwarePlanPending}>
          <Zap size={16} /> {firmwarePlanPending ? "Drafting" : "Draft Plan"}
        </button>
        <FormStatus message={firmwarePlanState.message} status={firmwarePlanState.status} />
      </form>

      {canUseAgent ? (
        <form className="form-block" id="agent-request" action={agentAction}>
          <h3>Agent Request</h3>
          <div className="field">
            <label htmlFor="agent">Prompt</label>
            <input id="agent" name="prompt" placeholder="Show DGX systems below firmware baseline" />
          </div>
          <button className="button primary" title="Create a safe agent plan" disabled={agentPending}>
            <Bot size={16} /> {agentPending ? "Planning" : "Plan"}
          </button>
          <FormStatus message={agentState.message} status={agentState.status} />
        </form>
      ) : null}

      {canCreateDashboards ? (
        <form className="form-block" id="dashboard-draft" action={dashboardAction}>
          <h3>Dashboard Draft</h3>
          <div className="field">
            <label htmlFor="dashboard">Request</label>
            <input id="dashboard" name="request" placeholder="GPU firmware compliance by site" />
          </div>
          <button className="button primary" title="Draft constrained dashboard DSL" disabled={dashboardPending}>
            <ScrollText size={16} /> {dashboardPending ? "Drafting" : "Draft"}
          </button>
          <FormStatus message={dashboardState.message} status={dashboardState.status} />
        </form>
      ) : null}
    </section>
  );
}

function OperationPreviewSummary({ endpoints, state }: { endpoints: Endpoint[]; state: OperationActionState }) {
  const preview = state.preview;
  if (!preview) {
    return null;
  }
  const capabilityCheck = preview.policy.capability_check;
  const blockers = capabilityCheck?.blocked ?? {};
  const blockedEntries = Object.entries(blockers);
  const endpointNameById = new Map(endpoints.map((endpoint) => [endpoint.id, endpoint.hostname]));

  return (
    <div className="operation-preview" aria-live="polite">
      <div className="preview-row">
        <strong>{preview.advisory_only ? "Advisory mode" : "Execution mode"}</strong>
        <span className="subtle">
          {preview.endpoint_ids.length} endpoint{preview.endpoint_ids.length === 1 ? "" : "s"} · expires{" "}
          {new Date(preview.expires_at).toLocaleTimeString()}
        </span>
      </div>
      <div className="chips">
        {preview.required_permissions.map((permission) => (
          <span className="chip" key={permission}>
            {permission}
          </span>
        ))}
        {preview.required_capabilities.map((capability) => (
          <span className="chip" key={capability}>
            capability: {capability}
          </span>
        ))}
      </div>
      {blockedEntries.length > 0 ? (
        <div className="preview-blockers">
          <strong>Blocked by capability evidence</strong>
          {blockedEntries.slice(0, 6).map(([endpointId, missing]) => (
            <span className="subtle" key={endpointId}>
              {endpointNameById.get(endpointId) ?? endpointId}: missing {missing.join(", ")}
            </span>
          ))}
        </div>
      ) : (
        <span className="subtle">No capability blockers returned by preview.</span>
      )}
    </div>
  );
}

function CsvPreviewSummary({ state }: { state: CsvImportActionState }) {
  const preview = state.preview;
  if (!preview) {
    return null;
  }

  return (
    <div className="operation-preview" aria-live="polite">
      <div className="preview-row">
        <strong>{preview.filename}</strong>
        <span className="subtle">
          {preview.rows_seen} row{preview.rows_seen === 1 ? "" : "s"} · {preview.columns.length} column
          {preview.columns.length === 1 ? "" : "s"}
        </span>
      </div>
      <div className="preview-counts">
        <span>{preview.created} create</span>
        <span>{preview.updated} update</span>
        <span>{preview.skipped} skipped</span>
      </div>
      <div className="preview-row">
        <span className="subtle">
          Columns: {preview.columns.length > 0 ? preview.columns.join(", ") : "none detected"}
        </span>
        {preview.expires_at ? (
          <span className="subtle">Preview expires {new Date(preview.expires_at).toLocaleTimeString()}</span>
        ) : null}
      </div>
      {preview.errors.length > 0 ? (
        <div className="preview-blockers">
          {preview.errors.slice(0, 4).map((error) => (
            <span className="pill warn" key={error}>
              {error}
            </span>
          ))}
          {preview.errors.length > 4 ? (
            <span className="subtle">
              {preview.errors.length - 4} more issue{preview.errors.length - 4 === 1 ? "" : "s"}
            </span>
          ) : null}
        </div>
      ) : (
        <span className="subtle">No row blockers returned by preview.</span>
      )}
    </div>
  );
}
