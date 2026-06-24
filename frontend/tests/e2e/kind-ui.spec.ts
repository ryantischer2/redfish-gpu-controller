import { expect, request, test, type APIRequestContext, type Page } from "@playwright/test";

const apiBaseURL = process.env.E2E_API_BASE_URL ?? "http://127.0.0.1:8001";
const platformToken = process.env.E2E_PLATFORM_TOKEN ?? "local-kind-platform-admin-token";
const runId = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
const tenantSlug = `e2e-${runId}`;
const adminEmail = `e2e-admin-${runId}@example.com`;
const viewerEmail = `e2e-viewer-${runId}@example.com`;
const adminPassword = `local-e2e-admin-${runId}`;
const viewerPassword = `local-e2e-viewer-${runId}`;
const endpointHost = `e2e-bmc-${runId}`;

type Endpoint = {
  id: string;
  hostname: string;
};

type LoginResponse = {
  access_token: string;
};

type Tenant = {
  id: string;
  slug: string;
};

type Membership = {
  user_id: string;
  email: string;
};

async function expectApiReady(api: APIRequestContext) {
  const response = await api.get("/readyz");
  expect(response.ok(), `API readiness at ${apiBaseURL}/readyz`).toBeTruthy();
  expect(await response.json()).toEqual({ status: "ready" });
}

async function apiLogin(api: APIRequestContext, email: string, password: string): Promise<string> {
  const response = await api.post("/api/v1/auth/login", {
    data: { email, password, tenant_slug: tenantSlug }
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return ((await response.json()) as LoginResponse).access_token;
}

async function tenantBySlug(api: APIRequestContext): Promise<Tenant> {
  const response = await api.get("/api/v1/tenants", {
    headers: { "X-Platform-Admin-Token": platformToken }
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  const tenants = (await response.json()) as Tenant[];
  const tenant = tenants.find((item) => item.slug === tenantSlug);
  expect(tenant, `tenant ${tenantSlug} should exist`).toBeTruthy();
  return tenant as Tenant;
}

async function createViewer(api: APIRequestContext, tenantId: string) {
  const membershipResponse = await api.post(`/api/v1/tenants/${tenantId}/memberships`, {
    headers: { "X-Platform-Admin-Token": platformToken },
    data: {
      email: viewerEmail,
      display_name: "E2E Viewer",
      roles: ["viewer"],
      permissions: [],
      is_active: true
    }
  });
  expect(membershipResponse.ok(), await membershipResponse.text()).toBeTruthy();
  const membership = (await membershipResponse.json()) as Membership;

  const passwordResponse = await api.post(`/api/v1/users/${membership.user_id}/password`, {
    headers: { "X-Platform-Admin-Token": platformToken },
    data: { password: viewerPassword }
  });
  expect(passwordResponse.ok(), await passwordResponse.text()).toBeTruthy();
}

async function endpointByHostname(api: APIRequestContext, bearerToken: string): Promise<Endpoint> {
  const response = await api.get("/api/v1/endpoints?page_size=1000", {
    headers: { Authorization: `Bearer ${bearerToken}` }
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  const body = await response.json();
  const endpoints = Array.isArray(body) ? body : (body.items as Endpoint[]);
  const endpoint = endpoints.find((item) => item.hostname === endpointHost);
  expect(endpoint, `endpoint ${endpointHost} should exist`).toBeTruthy();
  return endpoint as Endpoint;
}

async function bootstrapTenantFromUi(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Endpoint Operations" })).toBeVisible();

  await page.locator("#setup-platform-token").fill(platformToken);
  await page.locator("#setup-tenant-name").fill(`E2E Tenant ${runId}`);
  await page.locator("#setup-tenant-slug").fill(tenantSlug);
  await page.locator("#setup-display-name").fill("E2E Admin");
  await page.locator("#setup-email").fill(adminEmail);
  await page.locator("#setup-password").fill(adminPassword);
  await page.getByRole("button", { name: "Setup & sign in" }).click();

  await expect(page.locator(".auth-box")).toContainText("Live tenant");
  await expect(page.locator(".auth-box")).toContainText("tenant_admin");
}

async function createEndpointFromUi(page: Page) {
  await page.locator("#hostname").fill(endpointHost);
  await page.locator("#address").fill("10.20.30.40");
  await page.locator("#port").fill("443");
  await page.getByRole("button", { name: "Add Endpoint" }).click();
  await expect(page.locator("#manual-endpoint")).toContainText(`Endpoint created: ${endpointHost}.`);
  await expect(page.locator("#endpoints")).toContainText(endpointHost);
  await expect(page.locator("#endpoints .panel-header")).toContainText("loaded");
}

test.describe("Kind UI workflow", () => {
  test("covers local setup, advisory Redfish safety, detail pages, and viewer gating", async ({ page }) => {
    const api = await request.newContext({ baseURL: apiBaseURL });
    await expectApiReady(api);

    await bootstrapTenantFromUi(page);
    await createEndpointFromUi(page);

    const adminToken = await apiLogin(api, adminEmail, adminPassword);
    const endpoint = await endpointByHostname(api, adminToken);

    await page.locator("#fixture-endpoint").selectOption(endpoint.id);
    await page.getByRole("button", { name: "Seed Reset Fixture" }).click();
    await expect(page.locator("#test-fixture")).toContainText("Reset preview fixture seeded for endpoint.");

    await page.locator("#manual-operation-endpoint-ids").fill("not-a-uuid");
    await page.getByRole("button", { name: "Preview Operation" }).click();
    await expect(page.locator("#redfish-operation")).toContainText("Manual endpoint IDs must be UUIDs separated by commas.");

    await page.locator("#manual-operation-endpoint-ids").fill(endpoint.id);
    await page.getByRole("button", { name: "Preview Operation" }).click();
    await expect(page.locator("#redfish-operation")).toContainText(
      "Preview complete. This operation will be recorded as advisory only."
    );
    await expect(page.locator("#redfish-operation")).toContainText("No capability blockers returned by preview.");

    await page.getByRole("button", { name: "Submit Preview" }).click();
    await expect(page.locator(".operation-submit-block")).toContainText("No Redfish write dispatched.");

    await page.goto(`/endpoints/${endpoint.id}`);
    await expect(page.getByRole("heading", { name: endpointHost })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Resource Graph" })).toBeVisible();

    await page.goto("/endpoints/00000000-0000-4000-8000-000000000000");
    await expect(page.getByRole("heading", { name: "Endpoint Not Found" })).toBeVisible();
    await expect(page.locator("body")).not.toContainText("Application error");

    const tenant = await tenantBySlug(api);
    await createViewer(api, tenant.id);

    await page.goto("/");
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeVisible();

    await page.locator("#login-email").fill(viewerEmail);
    await page.locator("#login-tenant").fill(tenantSlug);
    await page.locator("#login-password").fill(viewerPassword);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();

    await expect(page.locator(".auth-box")).toContainText("viewer");
    await expect(page.locator("#redfish-operation")).toHaveCount(0);
    await expect(page.locator("#manual-endpoint")).toHaveCount(0);
    await expect(page.locator("#credential-candidate")).toHaveCount(0);
    await expect(page.locator("#endpoints")).toContainText(endpointHost);

    await api.dispose();
  });
});
