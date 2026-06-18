import {
  Activity,
  Bot,
  Boxes,
  ChartNoAxesColumn,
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
import { loadControllerState } from "@/lib/api";
import { WorkflowForms } from "./workflow-forms";

export const dynamic = "force-dynamic";

export default async function Home() {
  const {
    endpoints,
    groups,
    jobs,
    agentSession,
    capabilitySnapshots,
    gpuInventory,
    firmwarePlans,
    approvals,
    dashboards,
    usingDemoData
  } = await loadControllerState();
  const reachable = endpoints.filter((endpoint) => endpoint.status === "reachable").length;
  const degraded = endpoints.filter((endpoint) => endpoint.status === "degraded").length;
  const unreachable = endpoints.filter((endpoint) => endpoint.status === "unreachable").length;
  const gpuSystems = endpoints.filter((endpoint) => endpoint.labels.platform === "nvidia").length;

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">
          <RadioTower size={22} />
          Redfish Controller
        </div>
        <nav className="nav" aria-label="Primary navigation">
          <button title="Endpoint inventory">
            <Network size={18} /> Endpoints
          </button>
          <button title="Agent planner">
            <Bot size={18} /> Agent
          </button>
          <button title="Endpoint groups">
            <Layers3 size={18} /> Groups
          </button>
          <button title="NVIDIA GPU inventory">
            <Gauge size={18} /> GPU Inventory
          </button>
          <button title="Credential vault">
            <KeyRound size={18} /> Credentials
          </button>
          <button title="Firmware approvals">
            <TriangleAlert size={18} /> Approvals
          </button>
          <button title="Dashboards and reports">
            <ChartNoAxesColumn size={18} /> Reports
          </button>
          <button title="Discovery and polling jobs">
            <Activity size={18} /> Jobs
          </button>
          <button title="Audit log">
            <ShieldCheck size={18} /> Audit
          </button>
        </nav>
        <div className="tenant-box">
          <strong>Tenant</strong>
          <span className="subtle">{usingDemoData ? "Demo tenant data" : "Live API tenant"}</span>
        </div>
      </aside>

      <section className="workspace">
        <header className="topbar">
          <div>
            <h1>Endpoint Operations</h1>
            <span className="subtle">Inventory, discovery, credentials, firmware, and Redfish actions</span>
          </div>
          <div className="toolbar">
            <button className="button" title="Import endpoints from CSV">
              <FileUp size={17} /> CSV Import
            </button>
            <button className="button" title="Refresh selected endpoints">
              <RefreshCcw size={17} /> Refresh
            </button>
            <button className="button primary" title="Create a discovery job">
              <PlayCircle size={17} /> Discover
            </button>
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
            <div className="panel">
              <div className="panel-header">
                <h2>Endpoints</h2>
                <div className="toolbar">
                  <button className="button" title="Run a bulk Redfish operation">
                    <Boxes size={16} /> Bulk Action
                  </button>
                  <button className="button" title="Upload firmware artifact">
                    <Upload size={16} /> Firmware
                  </button>
                </div>
              </div>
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
              <div className="panel">
                <div className="panel-header">
                  <h2>Agent Plan</h2>
                  <span className="subtle">{agentSession.intent}</span>
                </div>
                <div className="list">
                  <div className="list-row">
                    <strong>{agentSession.prompt}</strong>
                    <span className="subtle">{agentSession.response}</span>
                    <div className="chips">
                      {agentSession.toolCalls.map((tool) => (
                        <span className="chip" key={tool}>
                          {tool}
                        </span>
                      ))}
                    </div>
                  </div>
                  <div className="list-row">
                    <strong>Policy</strong>
                    <span className="subtle">{agentSession.policy}</span>
                  </div>
                </div>
              </div>

              <div className="panel">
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

              <div className="panel">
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
            <div className="panel">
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
              <div className="panel">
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
            <div className="panel">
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
              <div className="panel">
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

              <div className="panel">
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

          <WorkflowForms groups={groups} endpoints={endpoints} />
        </div>
      </section>
    </main>
  );
}
