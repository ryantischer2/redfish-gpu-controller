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
TENANT_SLUG = os.environ.get("REDFISH_SMOKE_TENANT", "smoke")
TENANT_NAME = os.environ.get("REDFISH_SMOKE_TENANT_NAME", "Smoke Test Tenant")
ADMIN_EMAIL = os.environ.get("REDFISH_SMOKE_EMAIL", "smoke-operator@example.com")
ADMIN_PASSWORD = os.environ.get("REDFISH_SMOKE_PASSWORD", f"smoke-{secrets.token_urlsafe(18)}")
ENDPOINT_CREDENTIAL_PASSWORD = os.environ.get(
    "REDFISH_SMOKE_ENDPOINT_PASSWORD",
    f"endpoint-{secrets.token_urlsafe(18)}",
)
RUN_ID = os.environ.get("REDFISH_SMOKE_RUN_ID", str(int(time.time())))
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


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

    def post(self, path: str, payload: dict[str, Any]) -> Any:
        return self._request("POST", path, payload=payload)

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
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
        endpoint_hostname = f"smoke-bmc-{RUN_ID}"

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

        step("Creating manual endpoint")
        endpoint = app.post(
            "/api/v1/endpoints",
            {
                "hostname": endpoint_hostname,
                "address": "10.254.0.25",
                "scheme": "https",
                "port": 443,
                "verify_tls": False,
                "group_ids": [group["id"]],
                "labels": {"smoke_run": RUN_ID},
            },
        )

        step("Seeding local reset-capability fixture")
        fixture = app.post(f"/api/v1/endpoints/{endpoint['id']}/test-fixtures/reset-capability", {})
        assert_true(fixture.get("status") == "seeded", f"fixture not seeded: {fixture}")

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
                "priority": 10,
            },
        )
        credential_preview = app.post(f"/api/v1/endpoints/{endpoint['id']}/credentials/preview", {})
        assert_true(credential_preview.get("credential_id") == credential["id"], "endpoint credential did not resolve")

        step("Queueing discovery job with self-signed TLS trust")
        discovery_job = app.post(
            "/api/v1/jobs/discovery",
            {
                "cidrs": ["127.0.0.1/32"],
                "schemes": ["https"],
                "ports": [443],
                "concurrency": 1,
                "timeout_seconds": 1,
                "allow_insecure_tls": True,
                "assign_group_ids": [group["id"]],
            },
        )
        assert_true(discovery_job.get("job_type") == "discovery.subnet_scan", f"unexpected job: {discovery_job}")
        assert_true(not discovery_job.get("error"), f"discovery dispatch failed: {discovery_job.get('error')}")

        step("Creating protected agent plan and dashboard draft")
        agent_plan = app.post("/api/v1/agent/plan", {"message": "Find smoke test NVIDIA GPU systems"})
        assert_true(agent_plan.get("tool_calls"), f"agent plan missing tool calls: {agent_plan}")
        dashboard = app.post(
            "/api/v1/dashboards/drafts",
            {
                "user_request": "Smoke test endpoint readiness by group",
                "owner": membership["user_id"],
                "visibility": "private",
            },
        )
        assert_true(dashboard.get("id"), f"dashboard draft missing id: {dashboard}")

        step("Verifying audit trail")
        audit_logs = app.get("/api/v1/audit-logs", params={"limit": 50})
        required_audit = [
            ("agent.plan.create", "inventory_search"),
            ("credential.create", credential["id"]),
            ("endpoint.create", endpoint["id"]),
            ("endpoint.test_fixture.seed", endpoint["id"]),
            ("group.create", group["id"]),
            ("job.discovery.create", discovery_job["id"]),
            ("job.operation.create", operation_job["id"]),
            ("job.operation.preview", "reset"),
            ("dashboard.draft.create", dashboard["id"]),
        ]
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

        print(
            json.dumps(
                {
                    "status": "passed",
                    "api_base": API_BASE,
                    "tenant_id": tenant["id"],
                    "tenant_slug": TENANT_SLUG,
                    "endpoint_id": endpoint["id"],
                    "group_id": group["id"],
                    "operation_job_id": operation_job["id"],
                    "discovery_job_id": discovery_job["id"],
                    "dashboard_id": dashboard["id"],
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
