export type Endpoint = {
  id: string;
  hostname: string;
  address: string;
  scheme: string;
  port: number;
  vendor: string | null;
  model: string | null;
  status: "unknown" | "reachable" | "degraded" | "unreachable";
  capabilities: Record<string, boolean>;
  labels: Record<string, string>;
  updated_at: string;
};

export type Group = {
  id: string;
  name: string;
  source: string;
  description: string | null;
  labels: Record<string, string>;
};

export type Job = {
  id: string;
  job_type: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number;
  parameters: Record<string, unknown>;
  result: Record<string, unknown>;
  error: string | null;
  created_at: string;
};

export type AgentSession = {
  prompt: string;
  response: string;
  intent: string;
  toolCalls: string[];
  policy: string;
};

export type CapabilitySnapshot = {
  id: string;
  endpoint: string;
  discoveredAt: string;
  resourceCount: number;
  actionCount: number;
  firmwareInventoryCount: number;
  telemetryMetricCount: number;
  addedMetrics: string[];
  unknownActions: string[];
};

export type GpuInventory = {
  id: string;
  endpoint: string;
  platformClass: string;
  gpuCount: number;
  health: string;
  firmware: string;
  averagePowerWatts: number;
  powerLimitWatts: number;
  components: string[];
};

export type FirmwarePlan = {
  id: string;
  status: string;
  componentClass: string;
  targetVersion: string;
  targets: number;
  readiness: string[];
  risk: string;
};

export type ApprovalRequest = {
  id: string;
  subject: string;
  severity: string;
  affectedEndpoints: number;
  requiredConfirmation: string;
};

export type DashboardDefinition = {
  id: string;
  name: string;
  validation: string;
  widgets: string[];
};

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const tenantId = process.env.NEXT_PUBLIC_DEMO_TENANT_ID ?? "";

export const hasLiveTenant = Boolean(tenantId);

async function apiGet<T>(path: string): Promise<T | null> {
  if (!tenantId) {
    return null;
  }

  const response = await fetch(`${apiBase}${path}`, {
    headers: { "X-Tenant-ID": tenantId },
    cache: "no-store"
  });

  if (!response.ok) {
    throw new Error(`API request failed: ${response.status}`);
  }

  return response.json();
}

export async function apiPostJson<T>(path: string, payload: Record<string, unknown>): Promise<T | null> {
  if (!tenantId) {
    return null;
  }

  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Tenant-ID": tenantId
    },
    body: JSON.stringify(payload),
    cache: "no-store"
  });

  if (!response.ok) {
    throw new Error(`API request failed: ${response.status}`);
  }

  return response.json();
}

export async function apiPostForm<T>(path: string, body: FormData): Promise<T | null> {
  if (!tenantId) {
    return null;
  }

  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: { "X-Tenant-ID": tenantId },
    body,
    cache: "no-store"
  });

  if (!response.ok) {
    throw new Error(`API request failed: ${response.status}`);
  }

  return response.json();
}

export async function loadControllerState() {
  const [endpoints, groups, jobs] = await Promise.all([
    apiGet<Endpoint[]>("/api/v1/endpoints"),
    apiGet<Group[]>("/api/v1/groups"),
    apiGet<Job[]>("/api/v1/jobs")
  ]);

  return {
    endpoints: endpoints ?? demoEndpoints,
    groups: groups ?? demoGroups,
    jobs: jobs ?? demoJobs,
    agentSession: demoAgentSession,
    capabilitySnapshots: demoCapabilitySnapshots,
    gpuInventory: demoGpuInventory,
    firmwarePlans: demoFirmwarePlans,
    approvals: demoApprovals,
    dashboards: demoDashboards,
    usingDemoData: !tenantId
  };
}

const demoAgentSession: AgentSession = {
  prompt: "Prepare a Q2 firmware update plan for lab DGX systems.",
  response: "Draft plan only. Execution requires image approval, fresh inventory, readiness checks, and user approval.",
  intent: "firmware_plan",
  toolCalls: ["search_inventory", "search_firmware", "create_firmware_update_plan"],
  policy: "Awaiting target version, image checksum, maintenance window, and approval"
};

const demoCapabilitySnapshots: CapabilitySnapshot[] = [
  {
    id: "snap-1",
    endpoint: "dgx-a100-07",
    discoveredAt: "2026-06-10T15:12:00Z",
    resourceCount: 418,
    actionCount: 9,
    firmwareInventoryCount: 36,
    telemetryMetricCount: 74,
    addedMetrics: ["average_power_watts", "power_limit_watts"],
    unknownActions: ["#Nvidia.UpdateService.OemStageBundle"]
  },
  {
    id: "snap-2",
    endpoint: "compute-ilo-231",
    discoveredAt: "2026-06-10T15:05:00Z",
    resourceCount: 236,
    actionCount: 6,
    firmwareInventoryCount: 18,
    telemetryMetricCount: 22,
    addedMetrics: [],
    unknownActions: []
  }
];

const demoGpuInventory: GpuInventory[] = [
  {
    id: "gpu-fleet-1",
    endpoint: "dgx-a100-07",
    platformClass: "nvidia_dgx",
    gpuCount: 8,
    health: "OK",
    firmware: "HGX_0 24.04.2",
    averagePowerWatts: 5140,
    powerLimitWatts: 5600,
    components: ["HGX_0", "HostBMC_0", "HostBIOS_0", "EROT_BMC_0", "NVSwitch_0"]
  }
];

const demoFirmwarePlans: FirmwarePlan[] = [
  {
    id: "fw-plan-1",
    status: "awaiting_approval",
    componentClass: "gpu_tray",
    targetVersion: "Q2-baseline",
    targets: 42,
    readiness: ["inventory fresh", "image checksum present", "maintenance window required"],
    risk: "warning"
  }
];

const demoApprovals: ApprovalRequest[] = [
  {
    id: "approval-1",
    subject: "Firmware plan fw-plan-1",
    severity: "high_risk",
    affectedEndpoints: 42,
    requiredConfirmation: "confirm:firmware_update:42"
  }
];

const demoDashboards: DashboardDefinition[] = [
  {
    id: "dash-1",
    name: "GPU Firmware Operations Overview",
    validation: "valid constrained DSL",
    widgets: ["firmware_compliance_matrix", "line_chart: GPU Average Power", "task_progress_list"]
  }
];

const demoGroups: Group[] = [
  {
    id: "grp-prod",
    name: "Production GPU Nodes",
    source: "discovered",
    description: "NVIDIA and accelerator systems found from Redfish/OEM resources",
    labels: { platform: "nvidia", environment: "production" }
  },
  {
    id: "grp-dr",
    name: "Datacenter DR",
    source: "manual",
    description: "Operator-owned recovery site systems",
    labels: { site: "dr" }
  },
  {
    id: "grp-firmware",
    name: "Firmware Ring 1",
    source: "manual",
    description: "First production firmware rollout cohort",
    labels: { ring: "1" }
  }
];

const demoEndpoints: Endpoint[] = [
  {
    id: "ep-1",
    hostname: "dgx-a100-07",
    address: "10.44.12.17",
    scheme: "https",
    port: 443,
    vendor: "NVIDIA",
    model: "DGX A100",
    status: "reachable",
    capabilities: {
      systems: true,
      update_service: true,
      telemetry_service: true,
      event_service: true,
      account_service: true
    },
    labels: { rack: "R14", platform: "nvidia", group: "Production GPU Nodes" },
    updated_at: "2026-06-10T15:12:00Z"
  },
  {
    id: "ep-2",
    hostname: "compute-ilo-231",
    address: "10.44.18.231",
    scheme: "https",
    port: 443,
    vendor: "HPE",
    model: "ProLiant DL380 Gen11",
    status: "degraded",
    capabilities: {
      systems: true,
      update_service: true,
      telemetry_service: true,
      event_service: true,
      account_service: true
    },
    labels: { rack: "R22", environment: "production" },
    updated_at: "2026-06-10T15:05:00Z"
  },
  {
    id: "ep-3",
    hostname: "idrac-edge-044",
    address: "10.50.3.44",
    scheme: "https",
    port: 443,
    vendor: "Dell",
    model: "PowerEdge R760",
    status: "unreachable",
    capabilities: {
      systems: true,
      update_service: true,
      telemetry_service: false,
      event_service: true,
      account_service: true
    },
    labels: { site: "edge", ring: "1" },
    updated_at: "2026-06-10T14:48:00Z"
  }
];

const demoJobs: Job[] = [
  {
    id: "job-1",
    job_type: "discovery.subnet_scan",
    status: "running",
    progress: 62,
    parameters: { cidrs: ["10.44.0.0/18"], ports: [443, 8443] },
    result: { discovered: 918 },
    error: null,
    created_at: "2026-06-10T15:01:00Z"
  },
  {
    id: "job-2",
    job_type: "redfish.operation.firmware_update",
    status: "queued",
    progress: 0,
    parameters: { endpoints: 42, artifact: "DGX_BMC_24.04.2" },
    result: {},
    error: null,
    created_at: "2026-06-10T14:54:00Z"
  }
];
