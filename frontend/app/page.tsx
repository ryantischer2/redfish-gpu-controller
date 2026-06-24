import {
  Activity,
  Bot,
  Boxes,
  ChartNoAxesColumn,
  BellRing,
  FileUp,
  Gauge,
  KeyRound,
  Layers3,
  Network,
  PlayCircle,
  RadioTower,
  RefreshCcw,
  ScrollText,
  ShieldCheck,
  TriangleAlert,
  Upload
} from "lucide-react";
import { getControllerSession, loadControllerState, sessionHasPermission } from "@/lib/api";
import { AuthPanel } from "./auth-panel";
import { WorkflowForms } from "./workflow-forms";

export const dynamic = "force-dynamic";

export default async function Home() {
  const {
    endpoints,
    groups,
    credentials,
    trustBundles,
    jobs,
    agentPlans,
    capabilitySnapshots,
    gpuInventory,
    firmwarePlans,
    firmwareArtifacts,
    approvals,
    dashboards,
    auditLogs,
    redfishEvents,
    endpointInventory,
    usingDemoData
  } = await loadControllerState();
  const session = await getControllerSession();
  const reachable = endpoints.filter((endpoint) => endpoint.status === "reachable").length;
  const degraded = endpoints.filter((endpoint) => endpoint.status === "degraded").length;
  const unreachable = endpoints.filter((endpoint) => endpoint.status === "unreachable").length;
  const gpuSystems = endpoints.filter((endpoint) => endpoint.labels.platform === "nvidia").length;
  const localSetupEnabled = process.env.LOCAL_SETUP_ENABLED === "true";
  const testFixturesEnabled = process.env.TEST_FIXTURES_ENABLED === "true";
  const canWriteEndpoints = sessionHasPermission(session, "endpoint:write");
  const canQueueDiscovery = sessionHasPermission(session, "discovery:write");
  const canWriteCredentials = sessionHasPermission(session, "credential:write");
  const canManageTrust = sessionHasPermission(session, "trust:write");
  const canUseInsecureTrust = sessionHasPermission(session, "trust:insecure");
  const canUseAgent = sessionHasPermission(session, "agent:plan:create");
  const canCreateDashboards = sessionHasPermission(session, "dashboard:write");
  const canCreateFirmwarePlans = sessionHasPermission(session, "firmware:plan:create");
  const canRunRedfishOperations = sessionHasPermission(session, "redfish:write");

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">
          <RadioTower size={22} />
          Redfish Controller
        </div>
        <nav className="nav" aria-label="Primary navigation">
          <a href="#endpoints" title="Endpoint inventory">
            <Network size={18} /> Endpoints
          </a>
          {canUseAgent ? (
            <a href="#agent-request" title="Agent planner">
              <Bot size={18} /> Agent
            </a>
          ) : null}
          <a href="#groups" title="Endpoint groups">
            <Layers3 size={18} /> Groups
          </a>
          <a href="#gpu-inventory" title="NVIDIA GPU inventory">
            <Gauge size={18} /> GPU Inventory
          </a>
          <a href="#credentials" title="Credential vault">
            <KeyRound size={18} /> Credentials
          </a>
          {canManageTrust ? (
            <a href="#trust-settings" title="BMC TLS trust settings">
              <ShieldCheck size={18} /> Trust
            </a>
          ) : null}
          <a href="#approvals" title="Firmware approvals">
            <TriangleAlert size={18} /> Approvals
          </a>
          <a href="#dashboard-draft" title="Dashboards and reports">
            <ChartNoAxesColumn size={18} /> Reports
          </a>
          <a href="#jobs" title="Discovery and polling jobs">
            <Activity size={18} /> Jobs
          </a>
          <a href="#events" title="Redfish events">
            <BellRing size={18} /> Events
          </a>
          <a href="#audit" title="Audit log">
            <ShieldCheck size={18} /> Audit
          </a>
        </nav>
        <AuthPanel session={session} usingDemoData={usingDemoData} localSetupEnabled={localSetupEnabled} />
      </aside>

      <section className="workspace">
        <header className="topbar">
          <div>
            <h1>Endpoint Operations</h1>
            <span className="subtle">Inventory, discovery, credentials, firmware, and Redfish actions</span>
          </div>
          <div className="toolbar">
            {canWriteEndpoints ? (
              <a className="button" href="#csv-import" title="Import endpoints from CSV">
                <FileUp size={17} /> CSV Import
              </a>
            ) : null}
            <a className="button" href="/" title="Refresh dashboard data">
              <RefreshCcw size={17} /> Refresh
            </a>
            {canQueueDiscovery ? (
              <a className="button primary" href="#subnet-discovery" title="Create a discovery job">
                <PlayCircle size={17} /> Discover
              </a>
            ) : null}
          </div>
        </header>

        <div className="content">
          <section className="status-grid" aria-label="Fleet status">
            <div className="stat">
              <span>Total endpoints</span>
              <strong>{endpoints.length.toLocaleString()}</strong>
            </div>
            <div className="stat">
              <span>Reachable</span>
              <strong>{reachable.toLocaleString()}</strong>
            </div>
            <div className="stat">
              <span>Needs attention</span>
              <strong>{(degraded + unreachable).toLocaleString()}</strong>
            </div>
            <div className="stat">
              <span>GPU systems</span>
              <strong>{gpuSystems.toLocaleString()}</strong>
            </div>
          </section>

          <section className="grid">
            <div className="panel" id="endpoints">
              <div className="panel-header">
                <h2>Endpoints</h2>
                <div className="toolbar">
                  <span className="subtle">
                    loaded {endpointInventory.loaded.toLocaleString()}
                    {endpointInventory.hasMore ? ` of at least ${endpointInventory.loadLimit.toLocaleString()}` : ""}
                  </span>
                  {canRunRedfishOperations ? (
                    <a className="button" href="#redfish-operation" title="Run a bulk Redfish operation">
                      <Boxes size={16} /> Bulk Action
                    </a>
                  ) : null}
                  {canCreateFirmwarePlans ? (
                    <a className="button" href="#firmware-plan" title="Draft firmware plan">
                      <Upload size={16} /> Firmware
                    </a>
                  ) : null}
                </div>
              </div>
              {endpointInventory.hasMore ? (
                <div className="panel-note">
                  Endpoint list reached the UI testing cap. Use search/API exports or paste endpoint UUIDs in workflow
                  forms to target endpoints outside the loaded window.
                </div>
              ) : null}
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Select</th>
                      <th>Status</th>
                      <th>Host</th>
                      <th>Address</th>
                      <th>Vendor / Model</th>
                      <th>Capabilities</th>
                      <th>Labels</th>
                    </tr>
                  </thead>
                  <tbody>
                    {endpoints.map((endpoint) => (
                      <tr id={`endpoint-${endpoint.id}`} key={endpoint.id}>
                        <td>
                          <a className="button" href={`/endpoints/${endpoint.id}`} title={`Open ${endpoint.hostname}`}>
                            Open
                          </a>
                        </td>
                        <td>
                          <span className={`status ${endpoint.status}`}>
                            <span className="dot" />
                            {endpoint.status}
                          </span>
                        </td>
                        <td>
                          <strong>{endpoint.hostname}</strong>
                        </td>
                        <td>
                          {endpoint.scheme}://{endpoint.address}:{endpoint.port}
                        </td>
                        <td>
                          {endpoint.vendor ?? "Unknown"}
                          <br />
                          <span className="subtle">{endpoint.model ?? "Model pending"}</span>
                        </td>
                        <td>
                          <div className="chips">
                            {Object.entries(endpoint.capabilities)
                              .filter(([, enabled]) => enabled)
                              .slice(0, 4)
                              .map(([name]) => (
                                <span className="chip" key={name}>
                                  {name.replaceAll("_", " ")}
                                </span>
                              ))}
                          </div>
                        </td>
                        <td>
                          <div className="chips">
                            {Object.entries(endpoint.labels)
                              .slice(0, 3)
                              .map(([key, value]) => (
                                <span className="chip" key={key}>
                                  {key}: {value}
                                </span>
                              ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="side-stack">
              {canUseAgent ? (
                <div className="panel" id="agent-plan">
                  <div className="panel-header">
                    <h2>Agent Plan</h2>
                    <span className="subtle">{agentPlans.length} recent</span>
                  </div>
                  <div className="list">
                    {agentPlans.length === 0 ? (
                      <div className="list-row">
                        <strong>No agent plans yet</strong>
                        <span className="subtle">Submit an agent request to create a constrained, policy-checked plan.</span>
                      </div>
                    ) : (
                      agentPlans.slice(0, 4).map((plan) => (
                        <div className="list-row" key={plan.id}>
                          <div className="row-title">
                            <strong>{plan.prompt}</strong>
                            <span className="subtle">{new Date(plan.createdAt).toLocaleString()}</span>
                          </div>
                          <span className="subtle">{plan.response}</span>
                          <div className="chips">
                            <span className={plan.requiresApproval ? "chip warn-chip" : "chip"}>
                              {plan.requiresApproval ? "approval required" : "advisory"}
                            </span>
                            <span className="chip">{plan.intent.replaceAll("_", " ")}</span>
                            {plan.toolCalls.slice(0, 4).map((tool) => (
                              <span className="chip" key={`${plan.id}-${tool}`}>
                                {tool}
                              </span>
                            ))}
                          </div>
                          <span className="subtle">{plan.policy}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              ) : null}

              <div className="panel" id="groups">
                <div className="panel-header">
                  <h2>Groups</h2>
                  <span className="subtle">{groups.length} active</span>
                </div>
                <div className="list">
                  {groups.map((group) => (
                    <div className="list-row" key={group.id}>
                      <strong>{group.name}</strong>
                      <span className="subtle">
                        {group.source} · {group.description ?? "No description"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="panel" id="credentials">
                <div className="panel-header">
                  <h2>Credentials</h2>
                  <span className="subtle">showing {Math.min(credentials.length, 6)} of {credentials.length} loaded</span>
                </div>
                <div className="list">
                  {credentials.length === 0 ? (
                    <div className="list-row">
                      <strong>No credentials saved</strong>
                      <span className="subtle">Store tenant, group, or endpoint-scoped BMC credentials.</span>
                    </div>
                  ) : (
                    credentials.slice(0, 6).map((credential) => (
                      <div className="list-row" key={credential.id}>
                        <div className="row-title">
                          <strong>{credential.name}</strong>
                          <span className="subtle">priority {credential.priority}</span>
                        </div>
                        <span className="subtle">{credential.scope}</span>
                        <div className="chips">
                          <span className={credential.enabled ? "chip" : "chip warn-chip"}>
                            {credential.enabled ? "enabled" : "disabled"}
                          </span>
                          <span className="chip">secret material hidden</span>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {canManageTrust ? (
                <div className="panel" id="trust-inventory">
                  <div className="panel-header">
                    <h2>Trust Settings</h2>
                    <span className="subtle">showing {Math.min(trustBundles.length, 6)} of {trustBundles.length} loaded</span>
                  </div>
                  <div className="list">
                    {trustBundles.length === 0 ? (
                      <div className="list-row">
                        <strong>No trust settings saved</strong>
                        <span className="subtle">Add tenant or group-scoped CA bundles for self-signed BMCs.</span>
                      </div>
                    ) : (
                      trustBundles.slice(0, 6).map((trustBundle) => (
                        <div className="list-row" key={trustBundle.id}>
                          <div className="row-title">
                            <strong>{trustBundle.name}</strong>
                            <span className="subtle">{trustBundle.scope}</span>
                          </div>
                          <div className="chips">
                            <span className={trustBundle.allowInsecure ? "chip warn-chip" : "chip"}>
                              {trustBundle.allowInsecure ? "TLS verification disabled" : "TLS verified"}
                            </span>
                            <span className="chip">
                              {trustBundle.pemConfigured ? "CA bundle configured" : "no CA bundle"}
                            </span>
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              ) : null}

              <div className="panel" id="jobs">
                <div className="panel-header">
                  <h2>Jobs</h2>
                  <span className="subtle">Live queue</span>
                </div>
                <div className="list">
                  {jobs.map((job) => (
                    <div className="list-row" key={job.id}>
                      <strong>{job.job_type}</strong>
                      <span className="subtle">
                        {job.status} · {job.progress}%
                      </span>
                      <div className="job-progress" aria-label={`${job.progress}% complete`}>
                        <span style={{ width: `${job.progress}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </section>

          <section className="grid">
            <div className="panel" id="gpu-inventory">
              <div className="panel-header">
                <h2>NVIDIA GPU Inventory</h2>
                <span className="subtle">Normalized plugin view</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Endpoint</th>
                      <th>Class</th>
                      <th>GPUs</th>
                      <th>Health</th>
                      <th>Firmware</th>
                      <th>Power</th>
                      <th>Components</th>
                    </tr>
                  </thead>
                  <tbody>
                    {gpuInventory.length === 0 ? (
                      <tr>
                        <td colSpan={7}>
                          <span className="subtle">No live GPU inventory yet.</span>
                        </td>
                      </tr>
                    ) : (
                      gpuInventory.map((gpu) => (
                      <tr key={gpu.id}>
                        <td>
                          <strong>{gpu.endpoint}</strong>
                        </td>
                        <td>{gpu.platformClass}</td>
                        <td>{gpu.gpuCount}</td>
                        <td>{gpu.health}</td>
                        <td>{gpu.firmware}</td>
                        <td>
                          {gpu.averagePowerWatts} W avg
                          <br />
                          <span className="subtle">{gpu.powerLimitWatts} W limit</span>
                        </td>
                        <td>
                          <div className="chips">
                            {gpu.components.slice(0, 5).map((component) => (
                              <span className="chip" key={component}>
                                {component}
                              </span>
                            ))}
                          </div>
                        </td>
                      </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="side-stack">
              <div className="panel" id="capabilities">
                <div className="panel-header">
                  <h2>Capabilities</h2>
                  <span className="subtle">Snapshots and diffs</span>
                </div>
                <div className="list">
                  {capabilitySnapshots.length === 0 ? (
                    <div className="list-row">
                      <strong>No snapshots yet</strong>
                      <span className="subtle">Run discovery or polling to persist Redfish capability evidence.</span>
                    </div>
                  ) : (
                    capabilitySnapshots.map((snapshot) => (
                    <div className="list-row" key={snapshot.id}>
                      <strong>{snapshot.endpoint}</strong>
                      <span className="subtle">
                        {snapshot.resourceCount} resources · {snapshot.actionCount} actions ·{" "}
                        {snapshot.telemetryMetricCount} metrics
                      </span>
                      <div className="chips">
                        {snapshot.addedMetrics.map((metric) => (
                          <span className="chip" key={metric}>
                            + {metric}
                          </span>
                        ))}
                        {snapshot.unknownActions.map((action) => (
                          <span className="chip" key={action}>
                            unknown action
                          </span>
                        ))}
                      </div>
                    </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </section>

          <section className="grid">
            <div className="panel" id="firmware-plans">
              <div className="panel-header">
                <h2>Firmware Plans</h2>
                <span className="subtle">Drafts, readiness, and task tracking</span>
              </div>
              <div className="list">
                {firmwarePlans.length === 0 ? (
                  <div className="list-row">
                    <strong>No firmware plans</strong>
                    <span className="subtle">Create a plan after inventory and artifact checks are available.</span>
                  </div>
                ) : (
                  firmwarePlans.map((plan) => (
                  <div className="list-row" key={plan.id}>
                    <strong>
                      {plan.componentClass} to {plan.targetVersion}
                    </strong>
                    <span className="subtle">
                      {plan.status} · {plan.targets} targets · risk {plan.risk}
                    </span>
                    <div className="chips">
                      {plan.readiness.map((check) => (
                        <span className="chip" key={check}>
                          {check}
                        </span>
                      ))}
                    </div>
                  </div>
                  ))
                )}
              </div>
            </div>

            <div className="side-stack">
              <div className="panel" id="firmware-artifacts">
                <div className="panel-header">
                  <h2>Firmware Artifacts</h2>
                  <span className="subtle">{firmwareArtifacts.length} recent</span>
                </div>
                <div className="list">
                  {firmwareArtifacts.length === 0 ? (
                    <div className="list-row">
                      <strong>No artifacts yet</strong>
                      <span className="subtle">Create a firmware plan to register an external URL or persistent volume artifact.</span>
                    </div>
                  ) : (
                    firmwareArtifacts.slice(0, 5).map((artifact) => (
                      <div className="list-row" key={artifact.id}>
                        <div className="row-title">
                          <strong>{artifact.name}</strong>
                          <span className="subtle">{artifact.version}</span>
                        </div>
                        <span className="subtle">
                          {artifact.sourceType} · {artifact.sourceSummary}
                        </span>
                        <div className="chips">
                          {artifact.compatibility.map((item) => (
                            <span className="chip" key={`${artifact.id}-${item}`}>
                              {item}
                            </span>
                          ))}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="panel" id="approvals">
                <div className="panel-header">
                  <h2>Approvals</h2>
                  <span className="subtle">High-risk queue</span>
                </div>
                <div className="list">
                  {approvals.length === 0 ? (
                    <div className="list-row">
                      <strong>No pending approvals</strong>
                      <span className="subtle">High-risk operations require preview, confirmation, and audit evidence.</span>
                    </div>
                  ) : (
                    approvals.map((approval) => (
                    <div className="list-row" key={approval.id}>
                      <strong>{approval.subject}</strong>
                      <span className="subtle">
                        {approval.severity} · {approval.affectedEndpoints} endpoints
                      </span>
                      <span className="subtle">{approval.requiredConfirmation}</span>
                    </div>
                    ))
                  )}
                </div>
              </div>

              <div className="panel" id="dashboard-reports">
                <div className="panel-header">
                  <h2>Dashboards & Reports</h2>
                  <span className="subtle">Constrained DSL</span>
                </div>
                <div className="list">
                  {dashboards.length === 0 ? (
                    <div className="list-row">
                      <strong>No dashboard drafts</strong>
                      <span className="subtle">Draft constrained reports after live inventory is collected.</span>
                    </div>
                  ) : (
                    dashboards.map((dashboard) => (
                    <div className="list-row" key={dashboard.id}>
                      <strong>{dashboard.name}</strong>
                      <span className="subtle">{dashboard.validation}</span>
                      <div className="chips">
                        {dashboard.widgets.map((widget) => (
                          <span className="chip" key={widget}>
                            {widget}
                          </span>
                        ))}
                      </div>
                    </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </section>

          <section className="grid">
            <div className="panel" id="events">
              <div className="panel-header">
                <h2>Redfish Events</h2>
                <span className="subtle">showing {Math.min(redfishEvents.length, 8)} of {redfishEvents.length} recent</span>
              </div>
              <div className="list">
                {redfishEvents.length === 0 ? (
                  <div className="list-row">
                    <strong>No events received</strong>
                    <span className="subtle">Configure BMC event subscriptions to post Redfish events into this tenant.</span>
                  </div>
                ) : (
                  redfishEvents.slice(0, 8).map((event) => (
                    <div className="list-row" key={event.id}>
                      <div className="row-title">
                        <strong>{event.eventType}</strong>
                        <span className="subtle">{new Date(event.createdAt).toLocaleString()}</span>
                      </div>
                      <span className="subtle">{event.message}</span>
                      <div className="chips">
                        <span className={event.severity.toLowerCase() === "critical" ? "chip warn-chip" : "chip"}>
                          {event.severity}
                        </span>
                        {event.origin ? <span className="chip">{event.origin}</span> : null}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="panel" id="audit">
              <div className="panel-header">
                <h2>Audit Log</h2>
                <span className="subtle">{auditLogs.length} recent records</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Action</th>
                      <th>Resource</th>
                      <th>Result</th>
                      <th>Sensitivity</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditLogs.length === 0 ? (
                      <tr>
                        <td colSpan={5}>
                          <span className="subtle">No audit records yet.</span>
                        </td>
                      </tr>
                    ) : (
                      auditLogs.map((entry) => (
                        <tr key={entry.id}>
                          <td>{new Date(entry.created_at).toLocaleString()}</td>
                          <td>{entry.action}</td>
                          <td>
                            {entry.resource_type}
                            <br />
                            <span className="subtle">{entry.resource_id ?? "tenant"}</span>
                          </td>
                          <td>{entry.result}</td>
                          <td>{entry.sensitivity}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </section>

          <WorkflowForms
            groups={groups}
            endpoints={endpoints}
            testFixturesEnabled={testFixturesEnabled}
            canWriteEndpoints={canWriteEndpoints}
            canQueueDiscovery={canQueueDiscovery}
            canWriteCredentials={canWriteCredentials}
            canUseAgent={canUseAgent}
            canManageTrust={canManageTrust}
            canUseInsecureTrust={canUseInsecureTrust}
            canCreateDashboards={canCreateDashboards}
            canCreateFirmwarePlans={canCreateFirmwarePlans}
            canRunRedfishOperations={canRunRedfishOperations}
          />
        </div>
      </section>
    </main>
  );
}
