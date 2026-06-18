"use client";

import { useActionState } from "react";
import { Bot, DatabaseZap, FileUp, KeyRound, PlayCircle, ScrollText } from "lucide-react";
import {
  createCredentialCandidate,
  createManualEndpoint,
  previewEndpointCsv,
  queueSubnetDiscovery
} from "./actions";
import type { WorkflowActionState } from "./actions";
import type { Group } from "@/lib/api";

type WorkflowFormsProps = {
  groups: Group[];
};

const initialWorkflowActionState: WorkflowActionState = {
  status: "idle",
  message: ""
};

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

export function WorkflowForms({ groups }: WorkflowFormsProps) {
  const [endpointState, endpointAction, endpointPending] = useActionState(
    createManualEndpoint,
    initialWorkflowActionState
  );
  const [discoveryState, discoveryAction, discoveryPending] = useActionState(
    queueSubnetDiscovery,
    initialWorkflowActionState
  );
  const [credentialState, credentialAction, credentialPending] = useActionState(
    createCredentialCandidate,
    initialWorkflowActionState
  );
  const [csvState, csvAction, csvPending] = useActionState(previewEndpointCsv, initialWorkflowActionState);

  return (
    <section className="forms" aria-label="Primary workflows">
      <form className="form-block" action={endpointAction}>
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

      <form className="form-block" action={discoveryAction}>
        <h3>Subnet Discovery</h3>
        <div className="field">
          <label htmlFor="cidrs">CIDR</label>
          <input id="cidrs" name="cidrs" placeholder="10.44.0.0/18" required />
        </div>
        <div className="field">
          <label htmlFor="ports">Ports</label>
          <input id="ports" name="ports" placeholder="443,80,8443" defaultValue="443,80,8443" />
        </div>
        <input type="hidden" name="concurrency" value="128" />
        <input type="hidden" name="timeout_seconds" value="3" />
        <button className="button primary" title="Start discovery" disabled={discoveryPending}>
          <PlayCircle size={16} /> {discoveryPending ? "Queueing" : "Queue Scan"}
        </button>
        <FormStatus message={discoveryState.message} status={discoveryState.status} />
      </form>

      <form className="form-block" action={credentialAction}>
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

      <form className="form-block" action={csvAction}>
        <h3>CSV Preview</h3>
        <div className="field">
          <label htmlFor="csv-file">File</label>
          <input id="csv-file" name="file" type="file" accept=".csv,text/csv" required />
        </div>
        <button className="button primary" title="Preview endpoint CSV" disabled={csvPending}>
          <FileUp size={16} /> {csvPending ? "Previewing" : "Preview CSV"}
        </button>
        <FormStatus message={csvState.message} status={csvState.status} />
      </form>

      <div className="form-block">
        <h3>Agent Request</h3>
        <div className="field">
          <label htmlFor="agent">Prompt</label>
          <input id="agent" placeholder="Show DGX systems below firmware baseline" />
        </div>
        <button className="button primary" title="Create a safe agent plan">
          <Bot size={16} /> Plan
        </button>
      </div>

      <div className="form-block">
        <h3>Dashboard Draft</h3>
        <div className="field">
          <label htmlFor="dashboard">Request</label>
          <input id="dashboard" placeholder="GPU firmware compliance by site" />
        </div>
        <button className="button primary" title="Draft constrained dashboard DSL">
          <ScrollText size={16} /> Draft
        </button>
      </div>
    </section>
  );
}
