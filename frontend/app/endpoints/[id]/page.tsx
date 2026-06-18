import { ArrowLeft, Boxes, Cpu, Gauge, RadioTower } from "lucide-react";
import { loadEndpointDetail } from "@/lib/api";

export const dynamic = "force-dynamic";

type EndpointPageProps = {
  params: Promise<{ id: string }>;
};

export default async function EndpointDetailPage({ params }: EndpointPageProps) {
  const { id } = await params;
  const detail = await loadEndpointDetail(id);

  if (!detail) {
    return (
      <main className="detail-shell">
        <a className="button" href="/">
          <ArrowLeft size={16} /> Back
        </a>
        <section className="panel detail-panel">
          <h1>Endpoint Not Found</h1>
          <span className="subtle">The endpoint is not available in the active tenant.</span>
        </section>
      </main>
    );
  }

  const { endpoint, snapshots, resources } = detail;
  const latestSnapshot = snapshots[0];

  return (
    <main className="detail-shell">
      <a className="button" href="/">
        <ArrowLeft size={16} /> Back
      </a>

      <section className="panel detail-panel">
        <div className="detail-heading">
          <div>
            <span className={`status ${endpoint.status}`}>
              <span className="dot" />
              {endpoint.status}
            </span>
            <h1>{endpoint.hostname}</h1>
            <span className="subtle">
              {endpoint.scheme}://{endpoint.address}:{endpoint.port}
            </span>
          </div>
          <div className="chips">
            <span className="chip">{endpoint.vendor ?? "Unknown vendor"}</span>
            <span className="chip">{endpoint.model ?? "Model pending"}</span>
          </div>
        </div>

        <div className="status-grid detail-stats">
          <div className="stat">
            <span>Resources</span>
            <strong>{latestSnapshot?.resourceCount ?? resources.length}</strong>
          </div>
          <div className="stat">
            <span>Actions</span>
            <strong>{latestSnapshot?.actionCount ?? 0}</strong>
          </div>
          <div className="stat">
            <span>Firmware</span>
            <strong>{latestSnapshot?.firmwareInventoryCount ?? 0}</strong>
          </div>
          <div className="stat">
            <span>Telemetry</span>
            <strong>{latestSnapshot?.telemetryMetricCount ?? 0}</strong>
          </div>
        </div>
      </section>

      <section className="grid detail-grid">
        <div className="panel">
          <div className="panel-header">
            <h2>
              <Boxes size={16} /> Resource Graph
            </h2>
            <span className="subtle">{resources.length} loaded</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>URI</th>
                  <th>Kind</th>
                  <th>Name</th>
                  <th>Health</th>
                </tr>
              </thead>
              <tbody>
                {resources.length === 0 ? (
                  <tr>
                    <td colSpan={4}>
                      <span className="subtle">No resource graph has been collected for this endpoint yet.</span>
                    </td>
                  </tr>
                ) : (
                  resources.map((resource) => (
                    <tr key={resource.uri}>
                      <td>{resource.uri}</td>
                      <td>{resource.resource_kind}</td>
                      <td>{resource.name ?? resource.odata_type ?? "Unnamed"}</td>
                      <td>{resource.status_health ?? "unknown"}</td>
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
              <h2>
                <RadioTower size={16} /> Capabilities
              </h2>
            </div>
            <div className="list">
              {Object.entries(endpoint.capabilities).map(([name, enabled]) => (
                <div className="list-row" key={name}>
                  <strong>{name.replaceAll("_", " ")}</strong>
                  <span className="subtle">{enabled ? "supported" : "not detected"}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <h2>
                <Gauge size={16} /> Snapshots
              </h2>
            </div>
            <div className="list">
              {snapshots.length === 0 ? (
                <div className="list-row">
                  <strong>No snapshots</strong>
                  <span className="subtle">Discovery has not persisted capability evidence yet.</span>
                </div>
              ) : (
                snapshots.map((snapshot) => (
                  <div className="list-row" key={snapshot.id}>
                    <strong>{new Date(snapshot.discoveredAt).toLocaleString()}</strong>
                    <span className="subtle">
                      {snapshot.resourceCount} resources · {snapshot.actionCount} actions
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <h2>
                <Cpu size={16} /> Labels
              </h2>
            </div>
            <div className="chips detail-chips">
              {Object.entries(endpoint.labels).map(([key, value]) => (
                <span className="chip" key={key}>
                  {key}: {value}
                </span>
              ))}
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}
