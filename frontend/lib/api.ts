import { cookies } from "next/headers";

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

type EndpointPage = {
  items: Endpoint[];
  next_cursor: string | null;
  page_size: number;
};

export type EndpointInventory = {
  items: Endpoint[];
  loaded: number;
  hasMore: boolean;
  nextCursor: string | null;
  pageSize: number;
  loadLimit: number;
};

export type Group = {
  id: string;
  name: string;
  source: string;
  description: string | null;
  labels: Record<string, string>;
};

export type CredentialRecord = {
  id: string;
  name: string;
  scope: string;
  priority: number;
  enabled: boolean;
  updatedAt: string;
};

export type TrustBundleRecord = {
  id: string;
  name: string;
  scope: string;
  allowInsecure: boolean;
  pemConfigured: boolean;
  updatedAt: string;
};

type ApiCredentialRecord = {
  id: string;
  name: string;
  group_id: string | null;
  endpoint_id: string | null;
  priority: number;
  enabled: boolean;
  updated_at: string;
};

type ApiTrustBundleRecord = {
  id: string;
  name: string;
  group_id: string | null;
  allow_insecure: boolean;
  pem_configured: boolean;
  updated_at: string;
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

export type RedfishOperationName =
  | "power_on"
  | "power_off"
  | "power_cycle"
  | "reset"
  | "boot_override"
  | "bios_settings"
  | "virtual_media_attach"
  | "virtual_media_detach";

export type RedfishOperationPreview = {
  operation: RedfishOperationName;
  endpoint_ids: string[];
  advisory_only: boolean;
  execution_enabled: boolean;
  confirmation_token: string;
  expires_at: string;
  required_permissions: string[];
  required_capabilities: string[];
  policy: {
    requires_preview?: boolean;
    requires_confirmation?: boolean;
    mode?: string;
    capability_check?: {
      allowed: boolean;
      required_capabilities: string[];
      blocked: Record<string, string[]>;
    };
  };
};

export type AgentSession = {
  id: string;
  prompt: string;
  response: string;
  intent: string;
  toolCalls: string[];
  policy: string;
  createdAt: string;
  safeToExecute: boolean;
  requiresApproval: boolean;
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

type ApiCapabilitySnapshot = {
  id: string;
  discovered_at: string;
  resource_count: number;
  action_count: number;
  firmware_inventory_count: number;
  telemetry_metric_count: number;
  unknown_actions: { name?: string }[];
};

type ApiAgentPlan = {
  id: string;
  actor_user_id: string | null;
  message: string;
  intent: string;
  safe_to_execute: boolean;
  requires_approval: boolean;
  response: string;
  tool_calls: { tool_name?: string; risk?: string; arguments?: Record<string, unknown> }[];
  policy: {
    allowed?: boolean;
    severity?: string;
    reasons?: string[];
    required_actions?: string[];
  } | null;
  created_at: string;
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

type ApiGpuInventory = {
  id: string;
  endpoint_id: string;
  gpu_id: string;
  model: string | null;
  firmware_version: string | null;
  health: string | null;
  power_limit_watts: number | null;
  average_power_watts: number | null;
  components: string[];
};

export type ResourceNode = {
  uri: string;
  odata_type: string | null;
  name: string | null;
  resource_kind: string;
  status_health: string | null;
  last_seen_at: string;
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

export type FirmwareArtifact = {
  id: string;
  name: string;
  version: string;
  sourceType: string;
  sourceSummary: string;
  compatibility: string[];
  updatedAt: string;
};

type ApiFirmwarePlan = {
  id: string;
  status: string;
  component_class: string;
  target_version: string;
  target_device_ids: string[];
  apply_time: string;
  approval_required: boolean;
  risk_summary: {
    severity?: string;
    reasons?: string[];
    required_actions?: string[];
  };
  updated_at: string;
};

type ApiFirmwareArtifact = {
  id: string;
  name: string;
  version: string | null;
  source_type: string;
  source_summary: string;
  compatibility: Record<string, unknown>;
  updated_at: string;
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

type ApiDashboardDefinition = {
  id: string;
  name: string;
  visibility: string;
  version: number;
  definition: {
    widgets?: {
      id?: string;
      type?: string;
      title?: string;
      dataset?: string;
    }[];
  };
  is_draft: boolean;
  updated_at: string;
};

export type AuditLog = {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  result: string;
  sensitivity: string;
  created_at: string;
};

export type RedfishEvent = {
  id: string;
  endpointId: string | null;
  eventType: string;
  severity: string;
  message: string;
  origin: string | null;
  createdAt: string;
};

type ApiRedfishEvent = {
  id: string;
  endpoint_id: string | null;
  event_type: string;
  severity: string | null;
  message: string;
  origin: string | null;
  created_at: string;
};

export type Tenant = {
  id: string;
  name: string;
  slug: string;
  status: "active" | "suspended";
  retention_policy: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type TenantMembership = {
  id: string;
  tenant_id: string;
  user_id: string;
  email: string;
  display_name: string;
  roles: string[];
  permissions: string[];
  endpoint_group_ids: string[];
  created_at: string;
  updated_at: string;
};

export type LoginResult = {
  access_token: string;
  token_type: "bearer";
  expires_at: string;
  tenant_id: string;
  user_id: string;
  roles: string[];
  permissions: string[];
};

export type ControllerSession = {
  tenantId: string;
  userId: string;
  roles: string[];
  permissions: string[];
  expiresAt: string;
};

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const tenantId = process.env.NEXT_PUBLIC_DEMO_TENANT_ID ?? "";
const apiToken = process.env.REDFISH_API_TOKEN ?? "";
const endpointPageSize = 1000;
const endpointLoadLimit = 5000;
const accessTokenCookie = "redfish_access_token";
const sessionTenantCookie = "redfish_tenant_id";
const sessionUserCookie = "redfish_user_id";
const sessionRolesCookie = "redfish_roles";
const sessionPermissionsCookie = "redfish_permissions";
const sessionExpiresCookie = "redfish_expires_at";

export async function hasLiveTenant(): Promise<boolean> {
  const session = await getControllerSession();
  return Boolean(session || tenantId || apiToken);
}

async function apiHeaders(extra?: Record<string, string>): Promise<Record<string, string>> {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  const cookieStore = await cookies();
  const cookieToken = cookieStore.get(accessTokenCookie)?.value;
  const bearerToken = cookieToken || apiToken;
  if (bearerToken) {
    headers.Authorization = `Bearer ${bearerToken}`;
  } else if (tenantId) {
    headers["X-Tenant-ID"] = tenantId;
  }
  return headers;
}

function platformHeaders(platformAdminToken: string, extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  if (platformAdminToken) {
    headers["X-Platform-Admin-Token"] = platformAdminToken;
  }
  return headers;
}

async function apiGet<T>(path: string): Promise<T | null> {
  if (!(await hasLiveTenant())) {
    return null;
  }

  const response = await fetch(`${apiBase}${path}`, {
    headers: await apiHeaders(),
    cache: "no-store"
  });

  if (!response.ok) {
    throw new Error(`API request failed: ${response.status}`);
  }

  return response.json();
}

async function apiGetOptional<T>(path: string, allowedStatuses: number[]): Promise<T | null> {
  if (!(await hasLiveTenant())) {
    return null;
  }

  const response = await fetch(`${apiBase}${path}`, {
    headers: await apiHeaders(),
    cache: "no-store"
  });

  if (allowedStatuses.includes(response.status)) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`API request failed: ${response.status}`);
  }

  return response.json();
}

export async function apiPostJson<T>(path: string, payload: Record<string, unknown>): Promise<T | null> {
  if (!(await hasLiveTenant())) {
    return null;
  }

  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: await apiHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
    cache: "no-store"
  });

  if (!response.ok) {
    throw new Error(await apiErrorMessage(response));
  }

  return response.json();
}

export async function apiPostForm<T>(path: string, body: FormData): Promise<T | null> {
  if (!(await hasLiveTenant())) {
    return null;
  }

  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: await apiHeaders(),
    body,
    cache: "no-store"
  });

  if (!response.ok) {
    throw new Error(await apiErrorMessage(response));
  }

  return response.json();
}

export async function platformGet<T>(path: string, platformAdminToken: string): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    headers: platformHeaders(platformAdminToken),
    cache: "no-store"
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response));
  }
  return response.json();
}

export async function platformPostJson<T>(
  path: string,
  payload: Record<string, unknown>,
  platformAdminToken: string
): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: platformHeaders(platformAdminToken, { "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
    cache: "no-store"
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response));
  }
  return response.json();
}

async function apiErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") {
      return body.detail;
    }
    if (body.detail && typeof body.detail === "object") {
      return operationDetailMessage(body.detail as Record<string, unknown>);
    }
  } catch {
    // Keep the status fallback below.
  }
  return `API request failed: ${response.status}`;
}

function operationDetailMessage(detail: Record<string, unknown>): string {
  const blocked = detail.blocked;
  const requiredCapabilities = detail.required_capabilities;
  if (blocked && typeof blocked === "object") {
    const blockedCount = Object.keys(blocked).length;
    const capabilities = Array.isArray(requiredCapabilities) ? requiredCapabilities.join(", ") : "required capability";
    return `Operation blocked: ${blockedCount} endpoint${blockedCount === 1 ? "" : "s"} missing ${capabilities}.`;
  }
  return JSON.stringify(detail);
}

export async function loginToController(payload: {
  email: string;
  password: string;
  tenant_slug?: string;
  tenant_id?: string;
}): Promise<LoginResult> {
  const response = await fetch(`${apiBase}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    cache: "no-store"
  });
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response));
  }
  return response.json();
}

export async function getControllerSession(): Promise<ControllerSession | null> {
  const cookieStore = await cookies();
  const token = cookieStore.get(accessTokenCookie)?.value;
  const tenant = cookieStore.get(sessionTenantCookie)?.value;
  const user = cookieStore.get(sessionUserCookie)?.value;
  const expires = cookieStore.get(sessionExpiresCookie)?.value;
  if (!token || !tenant || !user || !expires) {
    return null;
  }
  const roles = (cookieStore.get(sessionRolesCookie)?.value ?? "")
    .split(",")
    .map((role) => role.trim())
    .filter(Boolean);
  const permissions = (cookieStore.get(sessionPermissionsCookie)?.value ?? "")
    .split(",")
    .map((permission) => permission.trim())
    .filter(Boolean);
  return { tenantId: tenant, userId: user, roles, permissions, expiresAt: expires };
}

export function controllerSessionCookieNames() {
  return {
    accessTokenCookie,
    sessionTenantCookie,
    sessionUserCookie,
    sessionRolesCookie,
    sessionPermissionsCookie,
    sessionExpiresCookie
  };
}

export function sessionHasPermission(session: ControllerSession | null, permission: string): boolean {
  if (!session) {
    return true;
  }
  if (session.permissions.length > 0) {
    return session.permissions.includes("*") || session.permissions.includes(permission);
  }
  return fallbackRolePermissions(session.roles).has("*") || fallbackRolePermissions(session.roles).has(permission);
}

function fallbackRolePermissions(roles: string[]): Set<string> {
  const permissions = new Set<string>();
  for (const role of roles) {
    if (role === "tenant_admin") {
      permissions.add("*");
    }
    if (role === "operator") {
      [
        "agent:plan:create",
        "agent:plan:read",
        "credential:write",
        "dashboard:write",
        "discovery:write",
        "endpoint:write",
        "firmware:artifact:write",
        "firmware:plan:create",
        "redfish:write",
        "redfish:operation:bios_settings",
        "redfish:operation:boot_override",
        "redfish:operation:power_cycle",
        "redfish:operation:power_off",
        "redfish:operation:power_on",
        "redfish:operation:reset",
        "redfish:operation:virtual_media_attach",
        "redfish:operation:virtual_media_detach",
        "trust:insecure",
        "trust:write"
      ].forEach((permission) => permissions.add(permission));
    }
    if (role === "viewer") {
      ["dashboard:read", "endpoint:read", "events:read", "job:read"].forEach((permission) =>
        permissions.add(permission)
      );
    }
  }
  return permissions;
}

export async function previewRedfishOperation(payload: {
  operation: RedfishOperationName;
  endpoint_ids: string[];
  parameters: Record<string, unknown>;
}): Promise<RedfishOperationPreview | null> {
  return apiPostJson<RedfishOperationPreview>("/api/v1/jobs/operations/preview", payload);
}

export async function submitRedfishOperation(payload: {
  operation: RedfishOperationName;
  endpoint_ids: string[];
  parameters: Record<string, unknown>;
  confirmation_token: string;
}): Promise<Job | null> {
  return apiPostJson<Job>("/api/v1/jobs/operations", payload);
}

export async function loadControllerState() {
  const liveTenant = await hasLiveTenant();
  const [
    endpointInventory,
    groups,
    credentials,
    trustBundles,
    jobs,
    auditLogs,
    redfishEvents,
    dashboardDrafts,
    firmwarePlanResponse,
    firmwareArtifactResponse,
    agentPlanResponse
  ] =
    await Promise.all([
      loadEndpointInventory(),
      apiGet<Group[]>("/api/v1/groups"),
      apiGetOptional<ApiCredentialRecord[]>("/api/v1/credentials?limit=100", [403]),
      apiGetOptional<ApiTrustBundleRecord[]>("/api/v1/trust-bundles?limit=100", [403]),
      apiGet<Job[]>("/api/v1/jobs"),
      apiGet<AuditLog[]>("/api/v1/audit-logs?limit=25"),
      apiGet<ApiRedfishEvent[]>("/api/v1/events?limit=25"),
      apiGetOptional<ApiDashboardDefinition[]>("/api/v1/dashboards/drafts?limit=25", [403]),
      apiGet<ApiFirmwarePlan[]>("/api/v1/firmware/plans?limit=25"),
      apiGet<ApiFirmwareArtifact[]>("/api/v1/firmware/artifacts?limit=25"),
      apiGetOptional<ApiAgentPlan[]>("/api/v1/agent/plans?limit=10", [403])
    ]);
  const endpoints = endpointInventory?.items;
  const liveCapabilitySnapshots = endpoints ? await loadCapabilitySnapshots(endpoints) : null;
  const liveGpuInventory = endpoints ? await loadGpuInventory(endpoints) : null;
  const liveFirmwarePlans = (firmwarePlanResponse ?? []).map(toFirmwarePlan);
  const liveFirmwareArtifacts = (firmwareArtifactResponse ?? []).map(toFirmwareArtifact);
  const liveAgentPlans = (agentPlanResponse ?? []).map(toAgentSession);
  const liveCredentials =
    endpoints && groups ? (credentials ?? []).map((credential) => toCredentialRecord(credential, endpoints, groups)) : [];
  const liveTrustBundles = groups
    ? (trustBundles ?? []).map((trustBundle) => toTrustBundleRecord(trustBundle, groups))
    : [];

  return {
    endpoints: endpoints ?? demoEndpoints,
    groups: groups ?? demoGroups,
    credentials: liveTenant ? liveCredentials : demoCredentials,
    trustBundles: liveTenant ? liveTrustBundles : demoTrustBundles,
    jobs: jobs ?? demoJobs,
    agentPlans: liveTenant ? liveAgentPlans : demoAgentPlans,
    capabilitySnapshots: liveTenant ? liveCapabilitySnapshots ?? [] : demoCapabilitySnapshots,
    gpuInventory: liveTenant ? liveGpuInventory ?? [] : demoGpuInventory,
    firmwarePlans: liveTenant ? liveFirmwarePlans : demoFirmwarePlans,
    firmwareArtifacts: liveTenant ? liveFirmwareArtifacts : demoFirmwareArtifacts,
    approvals: liveTenant ? liveFirmwarePlans.filter(isApprovalRequest).map(toApprovalRequest) : demoApprovals,
    dashboards: liveTenant ? (dashboardDrafts ?? []).map(toDashboardDefinition) : demoDashboards,
    auditLogs: auditLogs ?? [],
    redfishEvents: liveTenant ? (redfishEvents ?? []).map(toRedfishEvent) : demoRedfishEvents,
    usingDemoData: !liveTenant,
    endpointInventory: endpointInventory ?? {
      items: demoEndpoints,
      loaded: demoEndpoints.length,
      hasMore: false,
      nextCursor: null,
      pageSize: endpointPageSize,
      loadLimit: endpointLoadLimit
    }
  };
}

export async function loadEndpointDetail(endpointId: string) {
  const endpoint = await apiGetOptional<Endpoint>(`/api/v1/endpoints/${endpointId}`, [404]);
  if (!endpoint) {
    return null;
  }
  const [snapshots, resources] = await Promise.all([
    apiGet<ApiCapabilitySnapshot[]>(`/api/v1/endpoints/${endpointId}/capability-snapshots`),
    apiGet<ResourceNode[]>(`/api/v1/endpoints/${endpointId}/resources?limit=500`)
  ]);
  return {
    endpoint,
    snapshots: (snapshots ?? []).map((snapshot) => toCapabilitySnapshot(snapshot, endpoint)),
    resources: resources ?? []
  };
}

async function loadEndpointInventory(): Promise<EndpointInventory | null> {
  if (!(await hasLiveTenant())) {
    return null;
  }

  const items: Endpoint[] = [];
  let cursor: string | null = null;
  let hasMore = false;

  do {
    const query = new URLSearchParams({ page_size: String(endpointPageSize) });
    if (cursor) {
      query.set("cursor", cursor);
    }
    const response = await apiGet<Endpoint[] | EndpointPage>(`/api/v1/endpoints?${query.toString()}`);
    if (!response) {
      break;
    }
    if (Array.isArray(response)) {
      items.push(...response);
      cursor = null;
      hasMore = false;
    } else {
      items.push(...response.items);
      cursor = response.next_cursor;
      hasMore = Boolean(cursor);
    }
  } while (cursor && items.length < endpointLoadLimit);

  return {
    items,
    loaded: items.length,
    hasMore,
    nextCursor: cursor,
    pageSize: endpointPageSize,
    loadLimit: endpointLoadLimit
  };
}

async function loadCapabilitySnapshots(endpoints: Endpoint[]): Promise<CapabilitySnapshot[]> {
  const pairs = await Promise.all(
    endpoints.slice(0, 50).map(async (endpoint) => {
      const snapshots = await apiGet<ApiCapabilitySnapshot[]>(
        `/api/v1/endpoints/${endpoint.id}/capability-snapshots?limit=1`
      );
      return (snapshots ?? []).map((snapshot) => toCapabilitySnapshot(snapshot, endpoint));
    })
  );
  return pairs.flat();
}

async function loadGpuInventory(endpoints: Endpoint[]): Promise<GpuInventory[]> {
  const endpointById = new Map(endpoints.map((endpoint) => [endpoint.id, endpoint]));
  const inventory = await apiGet<ApiGpuInventory[]>("/api/v1/gpu-inventory");
  return (inventory ?? []).map((gpu) => {
    const endpoint = endpointById.get(gpu.endpoint_id);
    return {
      id: gpu.id,
      endpoint: endpoint?.hostname ?? gpu.endpoint_id,
      platformClass: "gpu",
      gpuCount: 1,
      health: gpu.health ?? "unknown",
      firmware: gpu.firmware_version ?? "unknown",
      averagePowerWatts: gpu.average_power_watts ?? 0,
      powerLimitWatts: gpu.power_limit_watts ?? 0,
      components: gpu.components.length > 0 ? gpu.components : [gpu.gpu_id]
    };
  });
}

function toCapabilitySnapshot(snapshot: ApiCapabilitySnapshot, endpoint: Endpoint): CapabilitySnapshot {
  return {
    id: snapshot.id,
    endpoint: endpoint.hostname,
    discoveredAt: snapshot.discovered_at,
    resourceCount: snapshot.resource_count,
    actionCount: snapshot.action_count,
    firmwareInventoryCount: snapshot.firmware_inventory_count,
    telemetryMetricCount: snapshot.telemetry_metric_count,
    addedMetrics: [],
    unknownActions: snapshot.unknown_actions.map((action) => action.name ?? "unknown action")
  };
}

function toAgentSession(plan: ApiAgentPlan): AgentSession {
  const policyDetails = [
    plan.policy?.severity ? `severity ${plan.policy.severity}` : null,
    ...(plan.policy?.reasons ?? []),
    ...(plan.policy?.required_actions ?? [])
  ].filter(Boolean);
  return {
    id: plan.id,
    prompt: plan.message,
    response: plan.response,
    intent: plan.intent,
    toolCalls: plan.tool_calls.map((tool) => tool.tool_name ?? "unknown_tool"),
    policy:
      policyDetails.length > 0
        ? policyDetails.join(" · ")
        : plan.requires_approval
          ? "Approval required before execution"
          : "Read-only or advisory plan",
    createdAt: plan.created_at,
    safeToExecute: plan.safe_to_execute,
    requiresApproval: plan.requires_approval
  };
}

function toCredentialRecord(
  credential: ApiCredentialRecord,
  endpoints: Endpoint[],
  groups: Group[]
): CredentialRecord {
  const endpoint = credential.endpoint_id
    ? endpoints.find((item) => item.id === credential.endpoint_id)
    : null;
  const group = credential.group_id ? groups.find((item) => item.id === credential.group_id) : null;
  const scope = endpoint
    ? `endpoint: ${endpoint.hostname}`
    : credential.endpoint_id
      ? `endpoint: ${credential.endpoint_id}`
      : group
        ? `group: ${group.name}`
        : credential.group_id
          ? `group: ${credential.group_id}`
          : "tenant default";
  return {
    id: credential.id,
    name: credential.name,
    scope,
    priority: credential.priority,
    enabled: credential.enabled,
    updatedAt: credential.updated_at
  };
}

function toTrustBundleRecord(trustBundle: ApiTrustBundleRecord, groups: Group[]): TrustBundleRecord {
  const group = trustBundle.group_id ? groups.find((item) => item.id === trustBundle.group_id) : null;
  const scope = group
    ? `group: ${group.name}`
    : trustBundle.group_id
      ? `group: ${trustBundle.group_id}`
      : "tenant default";
  return {
    id: trustBundle.id,
    name: trustBundle.name,
    scope,
    allowInsecure: trustBundle.allow_insecure,
    pemConfigured: trustBundle.pem_configured,
    updatedAt: trustBundle.updated_at
  };
}

function toDashboardDefinition(dashboard: ApiDashboardDefinition): DashboardDefinition {
  const widgets = dashboard.definition.widgets ?? [];
  return {
    id: dashboard.id,
    name: dashboard.name,
    validation: `${dashboard.visibility} draft · v${dashboard.version}`,
    widgets:
      widgets.length > 0
        ? widgets.map((widget) => widget.title ?? widget.id ?? widget.type ?? "Widget")
        : ["No widgets"]
  };
}

function toFirmwarePlan(plan: ApiFirmwarePlan): FirmwarePlan {
  const readiness = [
    ...(plan.risk_summary.reasons ?? []),
    ...(plan.risk_summary.required_actions ?? []),
    `apply ${plan.apply_time.replaceAll("_", " ")}`
  ];
  return {
    id: plan.id,
    status: plan.status,
    componentClass: plan.component_class,
    targetVersion: plan.target_version,
    targets: plan.target_device_ids.length,
    readiness: readiness.length > 0 ? readiness : ["readiness pending"],
    risk: plan.risk_summary.severity ?? "unknown"
  };
}

function toFirmwareArtifact(artifact: ApiFirmwareArtifact): FirmwareArtifact {
  const compatibility = Object.entries(artifact.compatibility ?? {})
    .slice(0, 4)
    .map(([key, value]) => `${key}: ${formatCompatibilityValue(value)}`);
  return {
    id: artifact.id,
    name: artifact.name,
    version: artifact.version ?? "unversioned",
    sourceType: artifact.source_type.replaceAll("_", " "),
    sourceSummary: artifact.source_summary,
    compatibility: compatibility.length > 0 ? compatibility : ["compatibility pending"],
    updatedAt: artifact.updated_at
  };
}

function toRedfishEvent(event: ApiRedfishEvent): RedfishEvent {
  return {
    id: event.id,
    endpointId: event.endpoint_id,
    eventType: event.event_type,
    severity: event.severity ?? "unknown",
    message: event.message,
    origin: event.origin,
    createdAt: event.created_at
  };
}

function formatCompatibilityValue(value: unknown): string {
  if (Array.isArray(value)) {
    return value.map(formatCompatibilityValue).join(", ");
  }
  if (value && typeof value === "object") {
    const serialized = JSON.stringify(value);
    return serialized.length > 80 ? `${serialized.slice(0, 77)}...` : serialized;
  }
  return String(value ?? "unknown");
}

function isApprovalRequest(plan: FirmwarePlan): boolean {
  return plan.status === "awaiting_approval";
}

function toApprovalRequest(plan: FirmwarePlan): ApprovalRequest {
  return {
    id: `approval-${plan.id}`,
    subject: `Firmware plan ${plan.id.slice(0, 8)}`,
    severity: plan.risk,
    affectedEndpoints: plan.targets,
    requiredConfirmation: `Approve ${plan.componentClass} to ${plan.targetVersion}`
  };
}

const demoAgentPlans: AgentSession[] = [{
  id: "demo-agent-plan",
  prompt: "Prepare a Q2 firmware update plan for lab DGX systems.",
  response: "Draft plan only. Execution requires image approval, fresh inventory, readiness checks, and user approval.",
  intent: "firmware_plan",
  toolCalls: ["search_inventory", "search_firmware", "create_firmware_update_plan"],
  policy: "Awaiting target version, image checksum, maintenance window, and approval",
  createdAt: "2026-06-10T15:20:00Z",
  safeToExecute: false,
  requiresApproval: true
}];

const demoCredentials: CredentialRecord[] = [
  {
    id: "cred-tenant",
    name: "Production BMC read",
    scope: "tenant default",
    priority: 100,
    enabled: true,
    updatedAt: "2026-06-10T15:13:00Z"
  },
  {
    id: "cred-ring1",
    name: "Firmware Ring 1 override",
    scope: "group: Firmware Ring 1",
    priority: 50,
    enabled: true,
    updatedAt: "2026-06-10T15:14:00Z"
  }
];

const demoTrustBundles: TrustBundleRecord[] = [
  {
    id: "trust-tenant",
    name: "Production BMC CA",
    scope: "tenant default",
    allowInsecure: false,
    pemConfigured: true,
    updatedAt: "2026-06-10T15:16:00Z"
  },
  {
    id: "trust-lab",
    name: "Lab self-signed BMCs",
    scope: "group: Lab BMCs",
    allowInsecure: true,
    pemConfigured: false,
    updatedAt: "2026-06-10T15:17:00Z"
  }
];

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

const demoFirmwareArtifacts: FirmwareArtifact[] = [
  {
    id: "fw-artifact-1",
    name: "DGX GPU tray bundle",
    version: "24.09.1",
    sourceType: "external url",
    sourceSummary: "external URL artifact",
    compatibility: ["component_class: gpu_tray", "platform: nvidia_dgx"],
    updatedAt: "2026-06-10T15:18:00Z"
  }
];

const demoApprovals: ApprovalRequest[] = [
  {
    id: "approval-1",
    subject: "Firmware plan fw-plan-1",
    severity: "high_risk",
    affectedEndpoints: 42,
    requiredConfirmation: "Preview and confirmation required"
  }
];

const demoRedfishEvents: RedfishEvent[] = [
  {
    id: "event-1",
    endpointId: null,
    eventType: "StatusChange",
    severity: "OK",
    message: "Simulator event stream ready",
    origin: "/redfish/v1/Systems/system",
    createdAt: "2026-06-10T15:20:00Z"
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
