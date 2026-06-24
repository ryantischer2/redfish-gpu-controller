import {
  ArrowRight,
  Boxes,
  FileText,
  Gauge,
  KeyRound,
  Network,
  Radar,
  ShieldCheck,
  TerminalSquare
} from "lucide-react";

const pillars = [
  {
    icon: Radar,
    title: "Discover",
    copy: "Add endpoints manually, import CSVs, or scan lab subnets. Record what each Redfish service actually exposes."
  },
  {
    icon: Gauge,
    title: "Understand",
    copy: "Capture capability snapshots, firmware inventory, resource graphs, telemetry-ready metrics, and GPU platform details."
  },
  {
    icon: ShieldCheck,
    title: "Control",
    copy: "Use tenant-aware groups, scoped credentials, trust settings, RBAC, previews, confirmations, and audit logs."
  }
];

const capabilities = [
  "Manual, CSV, and subnet endpoint onboarding",
  "Capability detection before vendor-specific behavior",
  "NVIDIA DGX and GPU platform normalization",
  "Tenant, group, and endpoint credential scope",
  "Tenant and group trust settings for self-signed BMC TLS",
  "Advisory Redfish operation previews and confirmations",
  "Group-scoped RBAC and redacted audit trails",
  "Helm deployment with Redis, TimescaleDB, worker, and simulator"
];

const audiences = [
  "AI infrastructure teams operating DGX, HGX, GB-series, H-series, and mixed GPU platforms",
  "Platform engineering teams standardizing internal bare-metal and BMC workflows",
  "Datacenter operations teams replacing scripts with controlled multi-user workflows",
  "Security reviewers who need tenant isolation, least privilege, and accountable changes"
];

export const metadata = {
  title: "Redfish Controller | Multi-Tenant Redfish Control Plane",
  description:
    "Discover, inventory, group, audit, and safely operate Redfish BMC endpoints across multi-vendor GPU and datacenter fleets."
};

export default function MarketingPage() {
  return (
    <main className="marketing-shell">
      <section className="marketing-hero" aria-label="Redfish Controller overview">
        <div className="marketing-nav">
          <a className="marketing-wordmark" href="/marketing" title="Redfish Controller marketing page">
            <Network size={22} />
            Redfish Controller
          </a>
          <div className="marketing-nav-actions">
            <a href="/marketing#architecture" title="View deployment architecture">
              Architecture
            </a>
            <a href="/" title="Open the controller application">
              Open App
            </a>
          </div>
        </div>

        <div className="hero-copy">
          <p className="eyebrow">Multi-tenant Redfish control plane</p>
          <h1>Redfish Controller</h1>
          <p className="hero-lede">One control plane for every Redfish endpoint in your AI infrastructure.</p>
          <p className="hero-body">
            Discover BMCs, learn their capabilities, normalize GPU inventory, assign scoped credentials, and run
            safe Redfish workflows from a Kubernetes-first GUI built for production operations.
          </p>
          <div className="hero-actions">
            <a className="marketing-button primary" href="/" title="Open the Redfish Controller application">
              Start Testing <ArrowRight size={18} />
            </a>
            <a className="marketing-button" href="/marketing#architecture" title="View deployment model">
              View Architecture
            </a>
          </div>
        </div>
      </section>

      <section className="marketing-band proof-strip" aria-label="Operational proof points">
        <div>
          <strong>Multi-vendor</strong>
          <span>Capability detection first, vendor normalization second.</span>
        </div>
        <div>
          <strong>GPU aware</strong>
          <span>NVIDIA DGX/GPU inventory where Redfish and OEM data expose it.</span>
        </div>
        <div>
          <strong>Kubernetes first</strong>
          <span>Helm chart, Kind path, worker, Redis, TimescaleDB, and simulator.</span>
        </div>
      </section>

      <section className="marketing-section problem-section">
        <div>
          <p className="eyebrow">The operational gap</p>
          <h2>Redfish gives you an API. Fleets give you variance.</h2>
        </div>
        <p>
          Real BMC environments mix vendors, firmware versions, self-signed certificates, OEM resources, incomplete
          capability exposure, and high-risk power or firmware actions. Scripts work until they need RBAC, audit
          trails, delegation, credential scoping, and repeatable testing.
        </p>
      </section>

      <section className="marketing-section pillar-grid" aria-label="Product pillars">
        {pillars.map((pillar) => {
          const Icon = pillar.icon;
          return (
            <article className="marketing-panel" key={pillar.title}>
              <Icon size={26} />
              <h3>{pillar.title}</h3>
              <p>{pillar.copy}</p>
            </article>
          );
        })}
      </section>

      <section className="marketing-section feature-layout">
        <div>
          <p className="eyebrow">Built for the teams who own the metal</p>
          <h2>A governed operational surface for BMC fleets.</h2>
          <p>
            Redfish Controller turns discovery, inventory, credentials, trust, firmware planning, events, jobs, and
            Redfish actions into one tenant-aware workflow.
          </p>
        </div>
        <div className="capability-list">
          {capabilities.map((capability) => (
            <div className="capability-row" key={capability}>
              <ShieldCheck size={18} />
              <span>{capability}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="marketing-section audience-section">
        <div className="section-heading">
          <p className="eyebrow">Best fit</p>
          <h2>Designed for serious infrastructure operations.</h2>
        </div>
        <div className="audience-grid">
          {audiences.map((audience) => (
            <div className="audience-item" key={audience}>
              <Boxes size={18} />
              <span>{audience}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="marketing-section architecture-section" id="architecture">
        <div>
          <p className="eyebrow">Deployment model</p>
          <h2>Everything needed for a testable Kubernetes control plane.</h2>
          <p>
            The Helm chart installs the application stack with API, frontend, worker, Redis, TimescaleDB, firmware
            storage, ingress options, secrets, and an optional simulator for Kind validation.
          </p>
        </div>
        <div className="architecture-steps" aria-label="Deployment components">
          <div>
            <TerminalSquare size={20} />
            <strong>Kind test path</strong>
            <span>Deploy locally, seed a tenant, and validate simulator-backed workflows.</span>
          </div>
          <div>
            <KeyRound size={20} />
            <strong>Production controls</strong>
            <span>Bring real auth, strong secrets, scoped credentials, and trust policies.</span>
          </div>
          <div>
            <FileText size={20} />
            <strong>Audit-ready operations</strong>
            <span>Track jobs, events, Redfish previews, firmware plans, and administrative changes.</span>
          </div>
        </div>
      </section>

      <section className="marketing-cta">
        <div>
          <p className="eyebrow">Pilot-ready path</p>
          <h2>Bring a small BMC fleet under control first.</h2>
          <p>
            Start with the simulator, connect a lab subnet, then validate discovery, grouping, credentials, trust,
            advisory operations, and audit logs against real Redfish endpoints.
          </p>
        </div>
        <a className="marketing-button primary" href="/" title="Open Redfish Controller">
          Open The App <ArrowRight size={18} />
        </a>
      </section>
    </main>
  );
}
