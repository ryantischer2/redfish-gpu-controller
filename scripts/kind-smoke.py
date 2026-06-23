#!/usr/bin/env python3
"""Run an end-to-end smoke test against a local Kind Redfish Controller."""

from __future__ import annotations

import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


API_BASE = os.environ.get("REDFISH_API_BASE", "http://127.0.0.1:8001").rstrip("/")
PLATFORM_TOKEN = os.environ.get("REDFISH_PLATFORM_ADMIN_TOKEN", "local-kind-platform-admin-token")
EVENT_INGEST_SECRET = os.environ.get("REDFISH_EVENT_INGEST_SECRET", "local-kind-event-ingest-secret")
TENANT_SLUG = os.environ.get("REDFISH_SMOKE_TENANT", "smoke")
TENANT_NAME = os.environ.get("REDFISH_SMOKE_TENANT_NAME", "Smoke Test Tenant")
ADMIN_EMAIL = os.environ.get("REDFISH_SMOKE_EMAIL", "smoke-operator@example.com")
ADMIN_PASSWORD = os.environ.get("REDFISH_SMOKE_PASSWORD", f"smoke-{secrets.token_urlsafe(18)}")
RELEASE_NAME = os.environ.get("RELEASE_NAME", "redfish")
CHART_NAME = os.environ.get("CHART_NAME", "redfish-controller")
FULLNAME = os.environ.get("REDFISH_HELM_FULLNAME", f"{RELEASE_NAME}-{CHART_NAME}")
ENDPOINT_CREDENTIAL_PASSWORD = os.environ.get(
    "REDFISH_SMOKE_ENDPOINT_PASSWORD",
    f"endpoint-{secrets.token_urlsafe(18)}",
)
RUN_ID = os.environ.get("REDFISH_SMOKE_RUN_ID", str(int(time.time())))
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
SIMULATOR_ADDRESS = os.environ.get("REDFISH_SIMULATOR_ADDRESS", f"{FULLNAME}-simulator")
SIMULATOR_HOSTNAME = os.environ.get("REDFISH_SIMULATOR_HOSTNAME", "sim-dgx-h100-01")
SIMULATOR_PORT = int(os.environ.get("REDFISH_SIMULATOR_PORT", "8080"))
ENDPOINT_CREDENTIAL_PRIORITY = int(
    os.environ.get(
        "REDFISH_SMOKE_ENDPOINT_CREDENTIAL_PRIORITY",
        str(-(int(RUN_ID) if RUN_ID.isdigit() else secrets.randbelow(1_000_000_000))),
    )
)
VALID_TEST_CA_PEM = """-----BEGIN CERTIFICATE-----
MIIDFTCCAf2gAwIBAgIUJB5MWojP5yIsBHvsusFTes4WfzwwDQYJKoZIhvcNAQEL
BQAwGjEYMBYGA1UEAwwPcmVkZmlzaC10ZXN0LWNhMB4XDTI2MDYyMzE1MzgyOFoX
DTI2MDcyMzE1MzgyOFowGjEYMBYGA1UEAwwPcmVkZmlzaC10ZXN0LWNhMIIBIjAN
BgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAqw5R/c8jBxq+kqvz8JFbkcAm+Ibo
SnCZpZuBkX8aKXjKuKLXk+WH+bbAfYTclizz/H5irlZzzrmR1gEoc5hT8Mxv/bJ5
gOqXkbzOrj+snVvQ63AzXJVnaFeTBZnpzaiMv0qvdOgVc5UerX6kL/a0tF4hi4Gm
TosVXNU3Cw3ie5Jli81jndd69apkp8Uz/W/BlExH7vDjkaMRhh1tgthQh8iuBXyS
2kksUXzyW0SsUdZa0nJS36WhXluGVhbtTTMzwjDZdpS87Dn5iK8ld1RwOie17j0d
ahaexjEOyWfvlxaOZjrYfv2vc2/PhUSvjk1/3xnL+AEyfEIRXup1ypXlvwIDAQAB
o1MwUTAdBgNVHQ4EFgQUnOzmfpEFC2IYngtOb++DTLvdDwIwHwYDVR0jBBgwFoAU
nOzmfpEFC2IYngtOb++DTLvdDwIwDwYDVR0TAQH/BAUwAwEB/zANBgkqhkiG9w0B
AQsFAAOCAQEAiADFDItvdD12nxITgWi43pdt1hkA1s68qJ2DzbIgI5Vd9Ug1h7nD
XaPqSF3j66N+1zs0uMDe1DTY932BKcior6ubE9k0/2tgOtxLKNsVvkLGKk7OGwqe
p0l19t6sg1dFT4aZOdyLy5+9A2Kh5kkeXlzxovTwEM7Vrt0LFRugsLWKFpM87OIY
BO+B49Gf6DiAjVHBOdkejMRpyDQ8B98A6UyM/3Ala+Yj/npzeRF2G/Q2GOD8YWXU
vooIEjrxGNgL9HhZ4D/HXZxa6CheFJn4Bp2OR4oRPFDOlrCeYxDV1gsgF1bxloTy
fBFcTH7vnSDn2gXoyPl8DufgllMvnNUf+Q==
-----END CERTIFICATE-----"""


class SmokeError(RuntimeError):
    pass


class HttpSmokeError(SmokeError):
    def __init__(self, method: str, path: str, status_code: int, detail: str) -> None:
        super().__init__(f"{method} {path} failed with HTTP {status_code}: {detail}")
        self.method = method
        self.path = path
        self.status_code = status_code
        self.detail = detail


@dataclass
class ApiClient:
    base_url: str
    bearer_token: str | None = None
    platform_token: str | None = None

    def get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        return self._request("POST", path, payload=payload, extra_headers=extra_headers)

    def post_multipart(
        self,
        path: str,
        *,
        fields: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes, str]],
    ) -> Any:
        boundary = f"----redfish-smoke-{secrets.token_hex(12)}"
        body_parts: list[bytes] = []
        for name, value in (fields or {}).items():
            body_parts.extend(
                [
                    f"--{boundary}\r\n".encode("ascii"),
                    f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("ascii"),
                    value.encode("utf-8"),
                    b"\r\n",
                ]
            )
        for name, (filename, content, content_type) in files.items():
            body_parts.extend(
                [
                    f"--{boundary}\r\n".encode("ascii"),
                    (
                        f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                        f"Content-Type: {content_type}\r\n\r\n"
                    ).encode("ascii"),
                    content,
                    b"\r\n",
                ]
            )
        body_parts.append(f"--{boundary}--\r\n".encode("ascii"))
        headers = {
            "Accept": "application/json",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }
        if self.bearer_token:
            headers["Authorization"] = f"Bearer {self.bearer_token}"
        if self.platform_token:
            headers["X-Platform-Admin-Token"] = self.platform_token

        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=b"".join(body_parts),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise HttpSmokeError("POST", path, exc.code, detail) from exc
        except urllib.error.URLError as exc:
            raise SmokeError(f"POST {path} failed: {exc.reason}") from exc

        if not data:
            return {}
        return json.loads(data.decode("utf-8"))

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        body = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.bearer_token:
            headers["Authorization"] = f"Bearer {self.bearer_token}"
        if self.platform_token:
            headers["X-Platform-Admin-Token"] = self.platform_token
        if extra_headers:
            headers.update(extra_headers)

        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise HttpSmokeError(method, path, exc.code, detail) from exc
        except urllib.error.URLError as exc:
            raise SmokeError(f"{method} {path} failed: {exc.reason}") from exc

        if not data:
            return {}
        return json.loads(data.decode("utf-8"))


def step(message: str) -> None:
    print(f"==> {message}", flush=True)


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeError(message)


def platform_client() -> ApiClient:
    return ApiClient(API_BASE, platform_token=PLATFORM_TOKEN)


def require_local_api_base() -> None:
    if os.environ.get("REDFISH_ALLOW_NON_LOCAL_SMOKE") == "true":
        return
    parsed = urllib.parse.urlparse(API_BASE)
    if parsed.hostname not in LOCAL_HOSTS:
        raise SmokeError(
            "kind-smoke.py performs privileged test mutations and only runs against local loopback "
            "targets by default. Set REDFISH_ALLOW_NON_LOCAL_SMOKE=true only for disposable non-production systems."
        )


def ensure_tenant(admin: ApiClient) -> dict[str, Any]:
    tenants = admin.get("/api/v1/tenants")
    tenant = next((item for item in tenants if item["slug"] == TENANT_SLUG), None)
    if tenant:
        return tenant
    return admin.post("/api/v1/tenants", {"name": TENANT_NAME, "slug": TENANT_SLUG})


def ensure_admin_membership(admin: ApiClient, tenant_id: str) -> dict[str, Any]:
    membership = admin.post(
        f"/api/v1/tenants/{tenant_id}/memberships",
        {
            "email": ADMIN_EMAIL,
            "display_name": "Smoke Operator",
            "roles": ["tenant_admin"],
            "permissions": [],
            "is_active": True,
        },
    )
    admin.post(f"/api/v1/users/{membership['user_id']}/password", {"password": ADMIN_PASSWORD})
    return membership


def ensure_viewer_membership(admin: ApiClient, tenant_id: str, password: str) -> dict[str, Any]:
    membership = admin.post(
        f"/api/v1/tenants/{tenant_id}/memberships",
        {
            "email": f"smoke-viewer-{RUN_ID}@example.com",
            "display_name": "Smoke Viewer",
            "roles": ["viewer"],
            "permissions": [],
            "is_active": True,
        },
    )
    admin.post(f"/api/v1/users/{membership['user_id']}/password", {"password": password})
    return membership


def ensure_scoped_operator_membership(
    admin: ApiClient,
    tenant_id: str,
    password: str,
    *,
    endpoint_group_ids: list[str],
) -> dict[str, Any]:
    membership = admin.post(
        f"/api/v1/tenants/{tenant_id}/memberships",
        {
            "email": f"smoke-scoped-operator-{RUN_ID}@example.com",
            "display_name": "Smoke Scoped Operator",
            "roles": ["operator"],
            "permissions": [],
            "endpoint_group_ids": endpoint_group_ids,
            "is_active": True,
        },
    )
    admin.post(f"/api/v1/users/{membership['user_id']}/password", {"password": password})
    return membership


def login() -> dict[str, Any]:
    return ApiClient(API_BASE).post(
        "/api/v1/auth/login",
        {"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "tenant_slug": TENANT_SLUG},
    )


def login_user(email: str, password: str) -> dict[str, Any]:
    return ApiClient(API_BASE).post(
        "/api/v1/auth/login",
        {"email": email, "password": password, "tenant_slug": TENANT_SLUG},
    )


def wait_for_job(app: ApiClient, job_id: str, *, timeout_seconds: int = 90) -> dict[str, Any]:
    deadline = time.time() + timeout_seconds
    last_job: dict[str, Any] | None = None
    while time.time() < deadline:
        jobs = app.get("/api/v1/jobs", params={"limit": 100})
        last_job = next((job for job in jobs if job["id"] == job_id), None)
        if last_job and last_job["status"] in {"succeeded", "failed"}:
            return last_job
        time.sleep(2)
    raise SmokeError(f"job {job_id} did not finish; last status: {last_job}")


def endpoint_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        return payload["items"]
    if isinstance(payload, list):
        return payload
    raise SmokeError(f"unexpected endpoint response shape: {payload}")


def wait_for_discovered_endpoint(
    app: ApiClient,
    *,
    hostname: str,
    address: str,
    timeout_seconds: int = 30,
) -> dict[str, Any]:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        payload = app.get("/api/v1/endpoints", params={"q": hostname, "limit": 20})
        for endpoint in endpoint_items(payload):
            if endpoint["hostname"] == hostname and endpoint["address"] == address:
                return endpoint
        time.sleep(2)
    raise SmokeError(f"discovered endpoint {hostname!r} at {address!r} was not visible")


def main() -> int:
    try:
        require_local_api_base()

        step(f"Checking API readiness at {API_BASE}")
        ready = ApiClient(API_BASE).get("/readyz")
        assert_true(ready.get("status") == "ready", f"API is not ready: {ready}")

        step(f"Ensuring tenant {TENANT_SLUG!r} and tenant admin")
        admin = platform_client()
        tenant = ensure_tenant(admin)
        membership = ensure_admin_membership(admin, tenant["id"])

        step("Signing in with bearer auth")
        token_response = login()
        app = ApiClient(API_BASE, bearer_token=token_response["access_token"])

        group_name = f"Smoke Group {RUN_ID}"
        step("Creating endpoint group")
        group = app.post(
            "/api/v1/groups",
            {
                "name": group_name,
                "description": "Automated Kind smoke test group",
                "source": "manual",
                "labels": {"smoke_run": RUN_ID},
            },
        )

        step(f"Discovering simulator endpoint at {SIMULATOR_ADDRESS}:{SIMULATOR_PORT}")
        discovery_job = app.post(
            "/api/v1/jobs/discovery",
            {
                "addresses": [SIMULATOR_ADDRESS],
                "schemes": ["http"],
                "ports": [SIMULATOR_PORT],
                "concurrency": 2,
                "timeout_seconds": 3,
                "allow_insecure_tls": False,
                "assign_group_ids": [group["id"]],
            },
        )
        assert_true(discovery_job.get("job_type") == "discovery.subnet_scan", f"unexpected job: {discovery_job}")
        assert_true(not discovery_job.get("error"), f"discovery dispatch failed: {discovery_job.get('error')}")

        discovery_job = wait_for_job(app, discovery_job["id"])
        assert_true(discovery_job["status"] == "succeeded", f"discovery failed: {discovery_job}")
        assert_true(discovery_job["result"].get("findings", 0) >= 1, f"no simulator findings: {discovery_job}")
        assert_true(discovery_job["result"].get("graph_errors", 0) == 0, f"graph errors: {discovery_job}")
        endpoint = wait_for_discovered_endpoint(
            app,
            hostname=SIMULATOR_HOSTNAME,
            address=SIMULATOR_ADDRESS,
        )
        assert_true(endpoint["capabilities"].get("systems") is True, f"systems not detected: {endpoint}")
        assert_true(endpoint["capabilities"].get("telemetry_service") is True, f"telemetry missing: {endpoint}")
        assert_true(endpoint["labels"].get("platform") == "nvidia", f"NVIDIA label missing: {endpoint}")

        step("Previewing advisory reset operation")
        preview = app.post(
            "/api/v1/jobs/operations/preview",
            {"operation": "reset", "endpoint_ids": [endpoint["id"]], "parameters": {}},
        )
        assert_true(preview.get("advisory_only") is True, f"preview was not advisory: {preview}")
        assert_true(preview.get("confirmation_token"), "preview did not return a confirmation token")

        step("Submitting advisory reset operation")
        operation_job = app.post(
            "/api/v1/jobs/operations",
            {
                "operation": "reset",
                "endpoint_ids": [endpoint["id"]],
                "parameters": {},
                "confirmation_token": preview["confirmation_token"],
            },
        )
        assert_true(operation_job.get("job_type") == "redfish.operation.advisory", f"unexpected job: {operation_job}")

        step("Verifying viewer RBAC denies Redfish operation preview")
        viewer_password = f"viewer-{secrets.token_urlsafe(18)}"
        viewer_membership = ensure_viewer_membership(admin, tenant["id"], viewer_password)
        viewer_token = login_user(viewer_membership["email"], viewer_password)
        viewer = ApiClient(API_BASE, bearer_token=viewer_token["access_token"])
        try:
            viewer.post(
                "/api/v1/jobs/operations/preview",
                {"operation": "reset", "endpoint_ids": [endpoint["id"]], "parameters": {}},
            )
        except HttpSmokeError as exc:
            assert_true(exc.status_code == 403, f"viewer operation preview returned HTTP {exc.status_code}")
            assert_true("redfish:write" in exc.detail, f"viewer denial did not identify missing permission: {exc.detail}")
        else:
            raise SmokeError("viewer unexpectedly previewed a Redfish operation")

        step("Saving endpoint-scoped credential and previewing resolution")
        credential = app.post(
            "/api/v1/credentials",
            {
                "name": f"Smoke Credential {RUN_ID}",
                "username": "smoke-user",
                "password": ENDPOINT_CREDENTIAL_PASSWORD,
                "endpoint_id": endpoint["id"],
                "priority": ENDPOINT_CREDENTIAL_PRIORITY,
            },
        )
        credential_preview = app.post(f"/api/v1/endpoints/{endpoint['id']}/credentials/preview", {})
        assert_true(credential_preview.get("credential_id") == credential["id"], "endpoint credential did not resolve")
        credentials = app.get("/api/v1/credentials", params={"limit": 25})
        matching_credential = next((item for item in credentials if item.get("id") == credential["id"]), None)
        assert_true(matching_credential is not None, f"credential missing from redacted list: {credentials}")
        credential_list_text = json.dumps(matching_credential).lower()
        assert_true(
            "username" not in credential_list_text
            and "password" not in credential_list_text
            and "encrypted" not in credential_list_text,
            f"credential list leaked secret metadata: {matching_credential}",
        )

        step("Saving group trust settings and verifying redaction")
        trust_bundle = app.post(
            "/api/v1/trust-bundles",
            {
                "name": f"Smoke Trust {RUN_ID}",
                "group_id": group["id"],
                "pem_bundle": VALID_TEST_CA_PEM,
                "allow_insecure": True,
            },
        )
        assert_true(trust_bundle.get("pem_configured") is True, f"trust bundle did not mark PEM configured: {trust_bundle}")
        trust_bundles = app.get("/api/v1/trust-bundles", params={"limit": 25})
        matching_trust_bundle = next((item for item in trust_bundles if item.get("id") == trust_bundle["id"]), None)
        assert_true(matching_trust_bundle is not None, f"trust bundle missing from redacted list: {trust_bundles}")
        trust_bundle_text = json.dumps(matching_trust_bundle)
        assert_true(
            "pem_bundle" not in trust_bundle_text and "redfish-test-ca" not in trust_bundle_text,
            f"trust bundle list leaked certificate material: {matching_trust_bundle}",
        )

        step("Previewing and importing endpoint CSV")
        csv_hostname = f"csv-bmc-{RUN_ID}"
        csv_content = (
            "hostname,address,scheme,port,verify_tls\n"
            f"{csv_hostname},10.255.0.50,https,443,true\n"
        ).encode("utf-8")
        csv_preview = app.post_multipart(
            "/api/v1/imports/endpoints/csv/preview",
            files={"file": ("endpoints.csv", csv_content, "text/csv")},
        )
        assert_true(csv_preview.get("rows_seen") == 1, f"CSV preview row count mismatch: {csv_preview}")
        assert_true(csv_preview.get("preview_token"), f"CSV preview missing token: {csv_preview}")
        assert_true(not csv_preview.get("errors"), f"CSV preview returned errors: {csv_preview}")
        csv_import = app.post_multipart(
            "/api/v1/imports/endpoints/csv",
            fields={"preview_token": csv_preview["preview_token"]},
            files={"file": ("endpoints.csv", csv_content, "text/csv")},
        )
        assert_true(
            csv_import.get("created", 0) + csv_import.get("updated", 0) == 1,
            f"CSV import did not touch one endpoint: {csv_import}",
        )
        assert_true(not csv_import.get("errors"), f"CSV import returned errors: {csv_import}")
        csv_endpoint = wait_for_discovered_endpoint(app, hostname=csv_hostname, address="10.255.0.50")

        step("Creating protected agent plan and dashboard draft")
        agent_plan = app.post("/api/v1/agent/plan", {"message": "Find smoke test NVIDIA GPU systems"})
        assert_true(agent_plan.get("tool_calls"), f"agent plan missing tool calls: {agent_plan}")
        agent_plans = app.get("/api/v1/agent/plans", params={"limit": 5})
        assert_true(
            any(plan.get("intent") == agent_plan.get("intent") for plan in agent_plans),
            f"agent plan was not visible in live plan list: {agent_plans}",
        )
        dashboard = app.post(
            "/api/v1/dashboards/drafts",
            {
                "user_request": "Smoke test endpoint readiness by group",
                "owner": membership["user_id"],
                "visibility": "private",
            },
        )
        assert_true(dashboard.get("id"), f"dashboard draft missing id: {dashboard}")

        step("Creating firmware plan and verifying live plan list")
        firmware_artifact = app.post(
            "/api/v1/firmware/artifacts",
            {
                "name": f"Smoke Firmware Artifact {RUN_ID}",
                "version": f"smoke-baseline-{RUN_ID}",
                "source_type": "external_url",
                "source_uri": f"https://firmware.example.invalid/smoke-{RUN_ID}.bin",
                "compatibility": {"component_class": "gpu_tray"},
            },
        )
        assert_true(firmware_artifact.get("id"), f"firmware artifact missing id: {firmware_artifact}")
        artifacts = app.get("/api/v1/firmware/artifacts", params={"limit": 10})
        matching_artifact = next(
            (artifact for artifact in artifacts if artifact.get("id") == firmware_artifact["id"]),
            None,
        )
        assert_true(
            matching_artifact is not None,
            f"firmware artifact was not visible in live artifact list: {artifacts}",
        )
        assert_true(
            "source_uri" not in matching_artifact and matching_artifact.get("source_summary"),
            f"firmware artifact list leaked raw source metadata: {matching_artifact}",
        )
        firmware_plan = app.post(
            "/api/v1/firmware/plans",
            {
                "target_device_ids": [endpoint["id"]],
                "component_class": "gpu_tray",
                "target_version": f"smoke-baseline-{RUN_ID}",
                "firmware_image_id": firmware_artifact["id"],
                "apply_time": "maintenance_window",
                "maintenance_window_id": f"smoke-window-{RUN_ID}",
            },
        )
        assert_true(
            firmware_plan.get("status") == "awaiting_approval",
            f"firmware plan not awaiting approval: {firmware_plan}",
        )
        firmware_plans = app.get("/api/v1/firmware/plans", params={"limit": 25})
        assert_true(
            any(plan["id"] == firmware_plan["id"] for plan in firmware_plans),
            f"firmware plan missing from list: {firmware_plans}",
        )

        step("Ingesting Redfish event and verifying event list")
        redfish_event = app.post(
            f"/api/v1/events/redfish/{tenant['id']}",
            {
                "Events": [
                    {
                        "EventType": "StatusChange",
                        "Severity": "OK",
                        "Message": f"Smoke Redfish event {RUN_ID}",
                        "OriginOfCondition": "/redfish/v1/Systems/system",
                        "EndpointId": endpoint["id"],
                    }
                ],
            },
            extra_headers={"X-Redfish-Event-Secret": EVENT_INGEST_SECRET},
        )
        assert_true(redfish_event.get("accepted") is True, f"Redfish event was not accepted: {redfish_event}")
        redfish_events = app.get("/api/v1/events", params={"limit": 25})
        assert_true(
            any(event.get("message") == f"Smoke Redfish event {RUN_ID}" for event in redfish_events),
            f"Redfish event missing from list: {redfish_events}",
        )

        step("Verifying endpoint group-scoped operator isolation")
        scoped_password = f"scoped-{secrets.token_urlsafe(18)}"
        scoped_membership = ensure_scoped_operator_membership(
            admin,
            tenant["id"],
            scoped_password,
            endpoint_group_ids=[group["id"]],
        )
        scoped_token = login_user(scoped_membership["email"], scoped_password)
        scoped = ApiClient(API_BASE, bearer_token=scoped_token["access_token"])
        scoped_endpoint_payload = scoped.get("/api/v1/endpoints", params={"q": SIMULATOR_HOSTNAME, "limit": 20})
        scoped_endpoints = endpoint_items(scoped_endpoint_payload)
        assert_true(
            any(item["id"] == endpoint["id"] for item in scoped_endpoints),
            f"scoped operator could not see in-scope endpoint: {scoped_endpoints}",
        )
        scoped_csv_payload = scoped.get("/api/v1/endpoints", params={"q": csv_hostname, "limit": 20})
        assert_true(
            not any(item["id"] == csv_endpoint["id"] for item in endpoint_items(scoped_csv_payload)),
            f"scoped operator saw out-of-scope CSV endpoint: {scoped_csv_payload}",
        )
        scoped_reset_preview = scoped.post(
            "/api/v1/jobs/operations/preview",
            {"operation": "reset", "endpoint_ids": [endpoint["id"]], "parameters": {}},
        )
        assert_true(
            scoped_reset_preview.get("confirmation_token"),
            f"scoped operator could not preview in-scope operation: {scoped_reset_preview}",
        )
        try:
            scoped.post(
                "/api/v1/jobs/operations/preview",
                {"operation": "reset", "endpoint_ids": [csv_endpoint["id"]], "parameters": {}},
            )
        except HttpSmokeError as exc:
            assert_true(exc.status_code == 404, f"out-of-scope operation preview returned HTTP {exc.status_code}")
        else:
            raise SmokeError("scoped operator unexpectedly previewed an out-of-scope operation")
        scoped_events = scoped.get("/api/v1/events", params={"limit": 25})
        assert_true(
            any(event.get("message") == f"Smoke Redfish event {RUN_ID}" for event in scoped_events),
            f"scoped operator could not see in-scope event: {scoped_events}",
        )
        scoped_firmware_plans = scoped.get("/api/v1/firmware/plans", params={"limit": 25})
        assert_true(
            any(plan["id"] == firmware_plan["id"] for plan in scoped_firmware_plans),
            f"scoped operator could not see in-scope firmware plan: {scoped_firmware_plans}",
        )
        try:
            scoped.get("/api/v1/firmware/artifacts", params={"limit": 10})
        except HttpSmokeError as exc:
            assert_true(exc.status_code == 403, f"scoped firmware artifact list returned HTTP {exc.status_code}")
        else:
            raise SmokeError("scoped operator unexpectedly listed tenant-level firmware artifacts")

        step("Verifying audit trail")
        audit_logs = app.get("/api/v1/audit-logs", params={"limit": 200})
        required_audit = [
            ("credential.create", credential["id"]),
            ("group.create", group["id"]),
            ("job.discovery.create", discovery_job["id"]),
            ("job.operation.create", operation_job["id"]),
            ("job.operation.preview", "reset"),
            ("dashboard.draft.create", dashboard["id"]),
            ("firmware.artifact.create", firmware_artifact["id"]),
            ("firmware.plan.create", firmware_plan["id"]),
            ("trust_bundle.create", trust_bundle["id"]),
            ("event.redfish.receive", redfish_event["event_id"]),
        ]
        agent_plan_audit = any(
            entry["action"] == "agent.plan.create"
            and entry.get("result") == "succeeded"
            and (entry.get("after") or {}).get("intent") == agent_plan.get("intent")
            and (entry.get("after") or {}).get("message_length") == len("Find smoke test NVIDIA GPU systems")
            for entry in audit_logs
        )
        missing_audit = [
            f"{action}:{resource_id}"
            for action, resource_id in required_audit
            if not any(
                entry["action"] == action
                and entry.get("resource_id") == resource_id
                and entry.get("result") == "succeeded"
                for entry in audit_logs
            )
        ]
        if not agent_plan_audit:
            missing_audit.append(f"agent.plan.create:{agent_plan.get('intent')}")
        assert_true(not missing_audit, f"audit trail missing entries: {', '.join(missing_audit)}")
        credential_audit = next(
            entry
            for entry in audit_logs
            if entry["action"] == "credential.create" and entry.get("resource_id") == credential["id"]
        )
        assert_true(credential_audit.get("sensitivity") == "secret", "credential audit was not marked secret")
        assert_true(
            "password" not in json.dumps(credential_audit.get("after", {})).lower(),
            "credential audit leaked password material",
        )
        trust_audit = next(
            entry
            for entry in audit_logs
            if entry["action"] == "trust_bundle.create" and entry.get("resource_id") == trust_bundle["id"]
        )
        assert_true(trust_audit.get("sensitivity") == "high_risk", "insecure trust audit was not marked high risk")
        assert_true(
            trust_audit.get("after") == {"redacted": True}
            and "redfish-test-ca" not in json.dumps(trust_audit.get("after", {})),
            "trust audit leaked trust metadata or certificate material",
        )

        print(
            json.dumps(
                {
                    "status": "passed",
                    "api_base": API_BASE,
                    "tenant_id": tenant["id"],
                    "tenant_slug": TENANT_SLUG,
                    "endpoint_id": endpoint["id"],
                    "endpoint_hostname": endpoint["hostname"],
                    "group_id": group["id"],
                    "operation_job_id": operation_job["id"],
                    "discovery_job_id": discovery_job["id"],
                    "dashboard_id": dashboard["id"],
                    "firmware_artifact_id": firmware_artifact["id"],
                    "firmware_plan_id": firmware_plan["id"],
                },
                indent=2,
            )
        )
        return 0
    except SmokeError as exc:
        print(f"SMOKE FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
