"use server";

import { revalidatePath } from "next/cache";
import { apiPostForm, apiPostJson, hasLiveTenant, type Job } from "@/lib/api";

export type WorkflowActionState = {
  status: "idle" | "success" | "error";
  message: string;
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

function errorState(error: unknown): WorkflowActionState {
  return {
    status: "error",
    message: error instanceof Error ? error.message : "Request failed"
  };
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

  if (!hasLiveTenant) {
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

export async function queueSubnetDiscovery(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const cidrs = csvValues(value(formData, "cidrs"));

  if (cidrs.length === 0) {
    return { status: "error", message: "At least one CIDR is required." };
  }

  if (!hasLiveTenant) {
    return { status: "success", message: `Demo discovery queued for ${cidrs.join(", ")}.` };
  }

  try {
    const job = await apiPostJson<Job>("/api/v1/jobs/discovery", {
      cidrs,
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

  if (!name || !username || !password) {
    return { status: "error", message: "Name, username, and password are required." };
  }

  if (!hasLiveTenant) {
    return { status: "success", message: `Demo credential staged: ${name}.` };
  }

  try {
    await apiPostJson("/api/v1/credentials", {
      name,
      username,
      password,
      group_id: groupId || null,
      priority: numericValue(formData, "priority", 100)
    });
    revalidatePath("/");
    return { status: "success", message: `Credential saved: ${name}.` };
  } catch (error) {
    return errorState(error);
  }
}

export async function importEndpointCsv(
  _previousState: WorkflowActionState,
  formData: FormData
): Promise<WorkflowActionState> {
  const file = formData.get("file");

  if (!(file instanceof File) || file.size === 0) {
    return { status: "error", message: "Choose a CSV file to preview." };
  }

  if (!hasLiveTenant) {
    return { status: "success", message: `Demo CSV preview ready: ${file.name}.` };
  }

  try {
    const upload = new FormData();
    upload.set("file", file);
    const result = await apiPostForm<CsvImportResult>("/api/v1/imports/endpoints/csv", upload);
    revalidatePath("/");
    return {
      status: result && result.errors.length > 0 ? "error" : "success",
      message: `${result?.filename ?? file.name}: ${result?.created ?? 0} created, ${
        result?.updated ?? 0
      } updated, ${result?.skipped ?? 0} skipped.`
    };
  } catch (error) {
    return errorState(error);
  }
}
