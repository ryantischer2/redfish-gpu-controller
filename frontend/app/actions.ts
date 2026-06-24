"use server";

import { cookies } from "next/headers";
import { revalidatePath } from "next/cache";
import {
  apiPostForm,
  apiPostJson,
  controllerSessionCookieNames,
  getControllerSession,
  hasLiveTenant,
  loginToController,
  platformGet,
  platformPostJson,
  previewRedfishOperation,
  submitRedfishOperation,
  type Job,
  type RedfishOperationName,
  type RedfishOperationPreview,
  type Tenant,
  type TenantMembership,
  type LoginResult
} from "@/lib/api";

export type WorkflowActionState = {
  status: "idle" | "success" | "error";
  message: string;
};

export type OperationActionState = WorkflowActionState & {
  preview?: RedfishOperationPreview;
  parameterJson?: string;
};

export type CsvImportActionState = WorkflowActionState & {
  preview?: CsvImportPreview;
};

type CsvImportPreview = {
  filename: string;
  rows_seen: number;
  columns: string[];
  required_columns_present: boolean;
  created: number;
  updated: number;
  skipped: number;
  errors: string[];
  preview_token: string | null;
  expires_at: string | null;
};

type CsvImportResult = {
  filename: string;
  rows_seen: number;
  created: number;
  updated: number;
  skipped: number;
  errors: string[];
};

function value(formData: FormData, key: string): string {
  const field = formData.get(key);
  return typeof field === "string" ? field.trim() : "";
}

function numericValue(formData: FormData, key: string, fallback: number): number {
  const parsed = Number.parseInt(value(formData, key), 10);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function csvValues(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function csvNumbers(raw: string, fallback: number[]): number[] {
  const parsed = csvValues(raw)
    .map((item) => Number.parseInt(item, 10))
    .filter((item) => Number.isInteger(item) && item > 0 && item <= 65535);
  return parsed.length > 0 ? parsed : fallback;
}

function formValues(formData: FormData, key: string): string[] {
  return formData
    .getAll(key)
    .map((field) => (typeof field === "string" ? field.trim() : ""))
    .filter(Boolean);
}

function uuidValues(raw: string): string[] {
  const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
  return csvValues(raw).filter((item) => uuidPattern.test(item));
}

function csvUpload(formData: FormData): File | null {
  const file = formData.get("file");
  if (!(file instanceof File) || file.size === 0) {
    return null;
  }
  return file;
}

function formWithFile(file: File): FormData {
  const upload = new FormData();
  upload.set("file", file);
  return upload;
}

function redfishOperationValue(raw: string): RedfishOperationName | null {
  const allowed: RedfishOperationName[] = [
    "power_on",
    "power_off",
    "power_cycle",
    "reset",
    "boot_override",
    "bios_settings",
    "virtual_media_attach",
    "virtual_media_detach"
  ];
  if (allowed.includes(raw as RedfishOperationName)) {
    return raw as RedfishOperationName;
  }
  return null;
}

function operationParameters(formData: FormData, operation: RedfishOperationName): Record<string, unknown> {
  if (operation === "boot_override") {
    const target = value(formData, "boot_target");
    return target ? { target, enabled: "Once" } : {};
  }
  if (operation === "bios_settings") {
    const name = value(formData, "bios_attribute_name");
    const attributeValue = value(formData, "bios_attribute_value");
    return name && attributeValue ? { attributes: { [name]: attributeValue } } : {};
  }
  if (operation === "virtual_media_attach") {
    const image = value(formData, "virtual_media_image");
    return image ? { image } : {};
  }
  return {};
}

function errorState(error: unknown): WorkflowActionState {
  return {
    status: "error",
    message: error instanceof Error ? error.message : "Request failed"
  };
}

async function setSessionCookies(result: LoginResult): Promise<void> {
  const cookieStore = await cookies();
  const names = controllerSessionCookieNames();
  const expires = new Date(result.expires_at);
  const secure = process.env.NODE_ENV === "production";
  cookieStore.set(names.accessTokenCookie, result.access_token, {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    expires
  });
  cookieStore.set(names.sessionTenantCookie, result.tenant_id, {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    expires
  });
  cookieStore.set(names.sessionUserCookie, result.user_id, {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    expires
  });
  cookieStore.set(names.sessionRolesCookie, result.roles.join(","), {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    expires
  });
  cookieStore.set(names.sessionPermissionsCookie, result.permissions.join(","), {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    expires
  });
  cookieStore.set(names.sessionExpiresCookie, result.expires_at, {
    httpOnly: true,
    sameSite: "lax",
    secure,
    path: "/",
    expires
  });
}

export async function loginController(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const email = value(formData, "email").toLowerCase();
  const password = value(formData, "password");
  const tenant = value(formData, "tenant");

  if (!email || !password || !tenant) {
    return { status: "error", message: "Email, password, and tenant are required." };
  }

  try {
    const result = await loginToController({
      email,
      password,
      tenant_slug: tenant
    });
    await setSessionCookies(result);
    revalidatePath("/");
    return { status: "success", message: "Signed in." };
  } catch (error) {
    return errorState(error);
  }
}

export async function bootstrapTenantAdmin(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  if (process.env.LOCAL_SETUP_ENABLED !== "true") {
    return { status: "error", message: "Local setup is disabled for this deployment." };
  }

  const tenantName = value(formData, "tenant_name");
  const tenantSlug = value(formData, "tenant_slug").toLowerCase();
  const email = value(formData, "email").toLowerCase();
  const displayName = value(formData, "display_name");
  const password = value(formData, "password");
  const platformToken = value(formData, "platform_token");

  if (!tenantName || !tenantSlug || !email || !displayName || !password || !platformToken) {
    return { status: "error", message: "Tenant, user, password, and platform token are required." };
  }
  if (!/^[a-z0-9-]{2,80}$/.test(tenantSlug)) {
    return { status: "error", message: "Tenant slug must use lowercase letters, numbers, and hyphens." };
  }
  if (password.length < 12) {
    return { status: "error", message: "Password must be at least 12 characters." };
  }

  try {
    const tenants = await platformGet<Tenant[]>("/api/v1/tenants", platformToken);
    let tenant = tenants.find((item) => item.slug === tenantSlug);
    if (!tenant) {
      tenant = await platformPostJson<Tenant>("/api/v1/tenants", {
        name: tenantName,
        slug: tenantSlug
      }, platformToken);
    }
    const membership = await platformPostJson<TenantMembership>(`/api/v1/tenants/${tenant.id}/memberships`, {
      email,
      display_name: displayName,
      roles: ["tenant_admin"],
      permissions: [],
      is_active: true
    }, platformToken);
    await platformPostJson(`/api/v1/users/${membership.user_id}/password`, { password }, platformToken);
    const login = await loginToController({
      email,
      password,
      tenant_slug: tenant.slug
    });
    await setSessionCookies(login);
    revalidatePath("/");
    return { status: "success", message: `Tenant ${tenant.slug} is ready and signed in.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function logoutController(): Promise<void> {
  const cookieStore = await cookies();
  const names = controllerSessionCookieNames();
  for (const name of Object.values(names)) {
    cookieStore.delete(name);
  }
  revalidatePath("/");
}

export async function createManualEndpoint(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const hostname = value(formData, "hostname");
  const address = value(formData, "address");

  if (!hostname || !address) {
    return { status: "error", message: "Hostname and address are required." };
  }

  if (!(await hasLiveTenant())) {
    return { status: "success", message: `Demo endpoint staged: ${hostname} (${address}).` };
  }

  try {
    await apiPostJson("/api/v1/endpoints", {
      hostname,
      address,
      scheme: value(formData, "scheme") || "https",
      port: numericValue(formData, "port", 443),
      verify_tls: formData.get("verify_tls") === "on",
      labels: {}
    });
    revalidatePath("/");
    return { status: "success", message: `Endpoint created: ${hostname}.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function createEndpointGroup(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const name = value(formData, "name");
  const description = value(formData, "description");
  if (!name) {
    return { status: "error", message: "Group name is required." };
  }
  if (!(await hasLiveTenant())) {
    return { status: "success", message: `Demo group staged: ${name}.` };
  }
  try {
    await apiPostJson("/api/v1/groups", {
      name,
      description: description || null,
      source: "manual",
      labels: {}
    });
    revalidatePath("/");
    return { status: "success", message: `Group created: ${name}.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function queueSubnetDiscovery(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const cidrs = csvValues(value(formData, "cidrs"));
  const addresses = csvValues(value(formData, "addresses"));

  if (cidrs.length === 0 && addresses.length === 0) {
    return { status: "error", message: "At least one CIDR or address is required." };
  }

  if (!(await hasLiveTenant())) {
    return {
      status: "success",
      message: `Demo discovery queued for ${[...cidrs, ...addresses].join(", ")}.`
    };
  }

  try {
    const job = await apiPostJson<Job>("/api/v1/jobs/discovery", {
      cidrs,
      addresses,
      schemes: ["https", "http"],
      ports: csvNumbers(value(formData, "ports"), [443, 80]),
      concurrency: numericValue(formData, "concurrency", 128),
      timeout_seconds: Number.parseFloat(value(formData, "timeout_seconds")) || 3,
      allow_insecure_tls: formData.get("allow_insecure_tls") === "on",
      assign_group_ids: csvValues(value(formData, "assign_group_id"))
    });
    revalidatePath("/");
    return { status: "success", message: `Discovery job queued: ${job?.id ?? "created"}.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function createCredentialCandidate(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const name = value(formData, "name");
  const username = value(formData, "username");
  const password = value(formData, "password");
  const groupId = value(formData, "group_id");
  const endpointId = value(formData, "endpoint_id");

  if (!name || !username || !password) {
    return { status: "error", message: "Name, username, and password are required." };
  }

  if (!(await hasLiveTenant())) {
    return { status: "success", message: `Demo credential staged: ${name}.` };
  }

  try {
    await apiPostJson("/api/v1/credentials", {
      name,
      username,
      password,
      group_id: groupId || null,
      endpoint_id: endpointId || null,
      priority: numericValue(formData, "priority", 100)
    });
    revalidatePath("/");
    return { status: "success", message: `Credential saved: ${name}.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function createTrustBundleAction(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const name = value(formData, "name");
  const groupId = value(formData, "group_id");
  const pemBundle = value(formData, "pem_bundle");
  const allowInsecure = formData.get("allow_insecure") === "on";

  if (!name) {
    return { status: "error", message: "Trust setting name is required." };
  }
  if (!pemBundle && !allowInsecure) {
    return { status: "error", message: "Paste a CA certificate bundle or allow self-signed BMC certificates." };
  }

  if (!(await hasLiveTenant())) {
    return { status: "success", message: `Demo trust setting staged: ${name}.` };
  }

  try {
    await apiPostJson("/api/v1/trust-bundles", {
      name,
      group_id: groupId || null,
      pem_bundle: pemBundle,
      allow_insecure: allowInsecure
    });
    revalidatePath("/");
    return { status: "success", message: `Trust setting saved: ${name}.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function seedResetFixture(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  if (process.env.TEST_FIXTURES_ENABLED !== "true") {
    return { status: "error", message: "Test fixtures are disabled for this deployment." };
  }

  const endpointId = value(formData, "endpoint_id");
  if (!endpointId) {
    return { status: "error", message: "Choose an endpoint to seed." };
  }
  if (!(await hasLiveTenant())) {
    return { status: "success", message: "Demo fixture seeded." };
  }
  try {
    await apiPostJson(`/api/v1/endpoints/${endpointId}/test-fixtures/reset-capability`, {});
    revalidatePath("/");
    return { status: "success", message: "Reset preview fixture seeded for endpoint." };
  } catch (error) {
    return errorState(error);
  }
}

export async function createAgentPlanAction(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const prompt = value(formData, "prompt");
  if (!prompt) {
    return { status: "error", message: "Prompt is required." };
  }
  if (!(await hasLiveTenant())) {
    return { status: "success", message: "Demo agent plan drafted." };
  }
  try {
    const response = await apiPostJson<{ tool_calls?: unknown[] }>("/api/v1/agent/plan", {
      message: prompt
    });
    revalidatePath("/");
    return {
      status: "success",
      message: `Agent plan ready with ${response?.tool_calls?.length ?? 0} tool call${
        response?.tool_calls?.length === 1 ? "" : "s"
      }.`
    };
  } catch (error) {
    return errorState(error);
  }
}

export async function createDashboardDraftAction(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const request = value(formData, "request");
  if (!request) {
    return { status: "error", message: "Dashboard request is required." };
  }
  if (!(await hasLiveTenant())) {
    return { status: "success", message: "Demo dashboard draft created." };
  }
  const session = await getControllerSession();
  try {
    const response = await apiPostJson<{ id?: string }>("/api/v1/dashboards/drafts", {
      user_request: request,
      owner: session?.userId ?? "operator",
      visibility: "private"
    });
    revalidatePath("/");
    return { status: "success", message: `Dashboard draft created: ${response?.id ?? "ready"}.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function createFirmwarePlanAction(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const selectedEndpointIds = formValues(formData, "target_device_ids");
  const manualEndpointIds = uuidValues(value(formData, "manual_target_device_ids"));
  const endpointIds = Array.from(new Set([...selectedEndpointIds, ...manualEndpointIds]));
  const componentClass = value(formData, "component_class");
  const targetVersion = value(formData, "target_version");
  const artifactName = value(formData, "artifact_name");
  const artifactVersion = value(formData, "artifact_version");
  const artifactUri = value(formData, "artifact_uri");
  const applyTime = value(formData, "apply_time");
  const maintenanceWindowId = value(formData, "maintenance_window_id");

  if (endpointIds.length === 0) {
    return { status: "error", message: "Select at least one endpoint for the firmware plan." };
  }
  if (!componentClass || !targetVersion || !artifactName || !artifactUri || !applyTime) {
    return { status: "error", message: "Component, target version, artifact name, artifact URI, and apply time are required." };
  }
  if (value(formData, "manual_target_device_ids") && manualEndpointIds.length === 0) {
    return { status: "error", message: "Manual endpoint IDs must be UUIDs separated by commas." };
  }
  if (applyTime === "maintenance_window" && !maintenanceWindowId) {
    return { status: "error", message: "Maintenance window is required for maintenance-window plans." };
  }
  if (!(await hasLiveTenant())) {
    return { status: "success", message: `Demo firmware plan drafted for ${endpointIds.length} endpoint(s).` };
  }

  try {
    const artifact = await apiPostJson<{ id?: string }>("/api/v1/firmware/artifacts", {
      name: artifactName,
      version: artifactVersion || targetVersion,
      source_type: "external_url",
      source_uri: artifactUri,
      compatibility: { component_class: componentClass }
    });
    if (!artifact?.id) {
      return { status: "error", message: "Firmware artifact was not created." };
    }
    const response = await apiPostJson<{ id?: string; status?: string }>("/api/v1/firmware/plans", {
      target_device_ids: endpointIds,
      component_class: componentClass,
      target_version: targetVersion,
      firmware_image_id: artifact.id,
      apply_time: applyTime,
      maintenance_window_id: maintenanceWindowId || null
    });
    revalidatePath("/");
    return {
      status: "success",
      message: `Firmware plan ${response?.id ?? "created"} is ${response?.status ?? "queued for review"}.`
    };
  } catch (error) {
    return errorState(error);
  }
}

export async function previewEndpointCsvAction(
  previousState: CsvImportActionState,
  formData: FormData
): Promise<CsvImportActionState> {
  const file = csvUpload(formData);

  if (!file) {
    return { status: "error", message: "Choose a CSV file to preview." };
  }

  if (!(await hasLiveTenant())) {
    return {
      status: "success",
      message: `Demo CSV preview ready: ${file.name}.`,
      preview: {
        filename: file.name,
        rows_seen: 3,
        columns: ["hostname", "address", "group_ids", "labels", "port", "verify_tls"],
        required_columns_present: true,
        created: 2,
        updated: 1,
        skipped: 0,
        errors: [],
        preview_token: "demo-preview-token",
        expires_at: new Date(Date.now() + 15 * 60 * 1000).toISOString()
      }
    };
  }

  try {
    const preview = await apiPostForm<CsvImportPreview>("/api/v1/imports/endpoints/csv/preview", formWithFile(file));
    if (!preview) {
      return { status: "error", message: "CSV preview did not return a result.", preview: previousState.preview };
    }
    const errorSummary = preview.errors.length > 0 ? ` ${preview.errors.length} row issue${preview.errors.length === 1 ? "" : "s"} found.` : "";
    const missingRequired = preview.required_columns_present ? "" : " Missing required columns: hostname, address.";
    return {
      status: preview.preview_token ? "success" : "error",
      message: `${preview.filename}: ${preview.created} create, ${preview.updated} update, ${preview.skipped} skipped.${missingRequired}${errorSummary}`,
      preview
    };
  } catch (error) {
    return { ...errorState(error), preview: previousState.preview };
  }
}

export async function importEndpointCsv(
  previousState: CsvImportActionState,
  formData: FormData
): Promise<CsvImportActionState> {
  const file = csvUpload(formData);
  const previewToken = previousState.preview?.preview_token;

  if (!file) {
    return { status: "error", message: "Choose a CSV file before importing.", preview: previousState.preview };
  }
  if (!previewToken) {
    return { status: "error", message: "Preview the CSV successfully before importing.", preview: previousState.preview };
  }

  if (!(await hasLiveTenant())) {
    return {
      status: "success",
      message: `Demo CSV import accepted after preview: ${file.name}.`,
      preview: previousState.preview
    };
  }

  try {
    const upload = formWithFile(file);
    upload.set("preview_token", previewToken);
    const result = await apiPostForm<CsvImportResult>("/api/v1/imports/endpoints/csv", upload);
    revalidatePath("/");
    const errors = result?.errors ?? [];
    return {
      status: errors.length > 0 ? "error" : "success",
      message: `${result?.filename ?? file.name}: ${result?.created ?? 0} created, ${
        result?.updated ?? 0
      } updated, ${result?.skipped ?? 0} skipped.`,
      preview: previousState.preview
    };
  } catch (error) {
    return { ...errorState(error), preview: previousState.preview };
  }
}

export async function reviewEndpointCsvAction(
  previousState: CsvImportActionState,
  formData: FormData
): Promise<CsvImportActionState> {
  return value(formData, "csv_intent") === "import"
    ? importEndpointCsv(previousState, formData)
    : previewEndpointCsvAction(previousState, formData);
}

export async function previewRedfishOperationAction(
  _previousState: OperationActionState,
  formData: FormData
): Promise<OperationActionState> {
  const selectedEndpointIds = formValues(formData, "endpoint_ids");
  const manualEndpointIds = uuidValues(value(formData, "manual_endpoint_ids"));
  const endpointIds = Array.from(new Set([...selectedEndpointIds, ...manualEndpointIds]));
  const operation = redfishOperationValue(value(formData, "operation"));

  if (!operation) {
    return { status: "error", message: "Choose a supported Redfish operation." };
  }
  if (value(formData, "manual_endpoint_ids") && manualEndpointIds.length === 0) {
    return { status: "error", message: "Manual endpoint IDs must be UUIDs separated by commas." };
  }

  const parameters = operationParameters(formData, operation);
  const parameterJson = JSON.stringify(parameters);

  if (endpointIds.length === 0) {
    return { status: "error", message: "Select at least one endpoint before previewing." };
  }

  if (!(await hasLiveTenant())) {
    return {
      status: "success",
      message: `Demo preview ready for ${endpointIds.length} endpoint${endpointIds.length === 1 ? "" : "s"}.`,
      parameterJson,
      preview: {
        operation,
        endpoint_ids: endpointIds,
        advisory_only: true,
        execution_enabled: false,
        confirmation_token: "demo-token-hidden",
        expires_at: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
        required_permissions: ["redfish:write", `redfish:operation:${operation}`],
        required_capabilities: requiredCapabilities(operation),
        policy: {
          requires_preview: true,
          requires_confirmation: true,
          mode: "advisory",
          capability_check: {
            allowed: true,
            required_capabilities: requiredCapabilities(operation),
            blocked: {}
          }
        }
      }
    };
  }

  try {
    const preview = await previewRedfishOperation({
      operation,
      endpoint_ids: endpointIds,
      parameters
    });
    return {
      status: "success",
      message: preview?.advisory_only
        ? "Preview complete. This operation will be recorded as advisory only."
        : "Preview complete. Confirmation is ready for submit.",
      parameterJson,
      preview: preview ?? undefined
    };
  } catch (error) {
    return errorState(error);
  }
}

export async function submitRedfishOperationAction(
  previousState: OperationActionState,
  formData: FormData
): Promise<OperationActionState> {
  const endpointIds = formValues(formData, "endpoint_ids");
  const operation = redfishOperationValue(value(formData, "operation"));
  const confirmationToken = value(formData, "confirmation_token");
  const parameterJson = value(formData, "parameters_json") || previousState.parameterJson || "{}";
  const advisoryOnly = value(formData, "advisory_only") === "true";

  if (!operation) {
    return { status: "error", message: "Choose a supported Redfish operation.", preview: previousState.preview };
  }

  const parameters = parseParameterJson(parameterJson);

  if (!confirmationToken || endpointIds.length === 0) {
    return { status: "error", message: "Preview the operation before submitting.", preview: previousState.preview };
  }

  if (!(await hasLiveTenant())) {
    return {
      status: "success",
      message: `Demo operation submitted in advisory mode for ${endpointIds.length} endpoint${
        endpointIds.length === 1 ? "" : "s"
      }.`,
      parameterJson
    };
  }

  try {
    const job = await submitRedfishOperation({
      operation,
      endpoint_ids: endpointIds,
      parameters,
      confirmation_token: confirmationToken
    });
    revalidatePath("/");
    return {
      status: "success",
      message: advisoryOnly
        ? `Advisory record created: ${job?.id ?? "created"}. No Redfish write dispatched.`
        : `Operation job queued: ${job?.id ?? "created"}.`,
      parameterJson
    };
  } catch (error) {
    return { ...errorState(error), preview: previousState.preview, parameterJson };
  }
}

function requiredCapabilities(operation: RedfishOperationName): string[] {
  if (operation === "virtual_media_attach" || operation === "virtual_media_detach") {
    return ["managers"];
  }
  return ["systems"];
}

function parseParameterJson(raw: string): Record<string, unknown> {
  try {
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? (parsed as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}
