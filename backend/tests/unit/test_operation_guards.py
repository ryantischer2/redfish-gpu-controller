import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.api.deps import AuthContext, session_dep
from app.api.routes.jobs import (
    _jobs_visible_to_context,
    _operation_endpoint_query,
    _require_groups_in_scope,
    router as jobs_router,
)
from app.core.config import get_settings
from app.main import create_app
from app.models import Job
from app.models.domain import JobStatus
from app.schemas.jobs import MAX_OPERATION_ENDPOINTS, JobRead, OperationJobCreate
from app.services.operation_parameters import (
    execution_operation_parameters,
    persisted_operation_parameters,
    public_job_parameters,
)
from app.workers.tasks import _validate_executable_operation_job


class EmptyConfirmationSession:
    async def scalar(self, statement):
        del statement
        return None


class VisibleEndpointSession:
    def __init__(self, endpoint_ids: set[uuid.UUID]) -> None:
        self.endpoint_ids = endpoint_ids

    async def scalars(self, _statement):
        return list(self.endpoint_ids)


def test_operation_job_create_caps_endpoint_count() -> None:
    with pytest.raises(ValidationError):
        OperationJobCreate(
            operation="reset",
            endpoint_ids=[uuid.uuid4() for _ in range(MAX_OPERATION_ENDPOINTS + 1)],
        )


def test_app_rejects_live_redfish_writes_with_dev_header_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDFISH_OPERATION_EXECUTION_ENABLED", "true")
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="DEV_HEADER_AUTH_ENABLED=false"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_worker_requires_consumed_confirmation_record() -> None:
    operation = "reset"
    job = Job(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        created_by_user_id=uuid.uuid4(),
        job_type=f"redfish.operation.{operation}",
        status=JobStatus.running,
        parameters={},
    )

    with pytest.raises(RuntimeError, match="consumed confirmation"):
        asyncio.run(
            _validate_executable_operation_job(
                EmptyConfirmationSession(),
                job,
                operation,
                {
                    "endpoint_ids": [str(uuid.uuid4())],
                    "mode": "execution-enabled",
                    "policy": {"execution_enabled": True, "advisory_only": False},
                    "confirmation": {"token_fingerprint": "a" * 64},
                },
            )
        )


def test_worker_rejects_persisted_operation_job_over_endpoint_cap() -> None:
    operation = "reset"
    job = Job(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        created_by_user_id=uuid.uuid4(),
        job_type=f"redfish.operation.{operation}",
        status=JobStatus.running,
        parameters={},
    )

    with pytest.raises(RuntimeError, match="limit"):
        asyncio.run(
            _validate_executable_operation_job(
                EmptyConfirmationSession(),
                job,
                operation,
                {
                    "endpoint_ids": [str(uuid.uuid4()) for _ in range(MAX_OPERATION_ENDPOINTS + 1)],
                    "mode": "execution-enabled",
                    "policy": {"execution_enabled": True, "advisory_only": False},
                    "confirmation": {"token_fingerprint": "a" * 64},
                },
            )
        )


def test_operation_endpoint_query_applies_group_scope() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    payload = OperationJobCreate(operation="reset", endpoint_ids=[uuid.uuid4()])
    auth_context = AuthContext(
        tenant_id=tenant_id,
        actor_user_id=uuid.uuid4(),
        permissions=frozenset({"redfish:write", "redfish:operation:reset"}),
        endpoint_group_ids=frozenset({group_id}),
    )

    statement = _operation_endpoint_query(tenant_id, payload, auth_context)
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "EXISTS" in rendered
    assert "endpoint_group_memberships" in rendered
    assert str(group_id) in rendered


def test_job_list_scope_hides_cross_group_jobs() -> None:
    tenant_id = uuid.uuid4()
    allowed_group_id = uuid.uuid4()
    blocked_group_id = uuid.uuid4()
    visible_endpoint_id = uuid.uuid4()
    blocked_endpoint_id = uuid.uuid4()
    jobs = [
        Job(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            job_type="discovery.subnet_scan",
            parameters={"assign_group_ids": [str(allowed_group_id)]},
        ),
        Job(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            job_type="discovery.subnet_scan",
            parameters={"assign_group_ids": [str(blocked_group_id)]},
        ),
        Job(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            job_type="redfish.operation.advisory",
            parameters={"endpoint_ids": [str(visible_endpoint_id)]},
        ),
        Job(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            job_type="redfish.operation.advisory",
            parameters={"endpoint_ids": [str(blocked_endpoint_id)]},
        ),
    ]
    auth_context = AuthContext(
        tenant_id=tenant_id,
        actor_user_id=uuid.uuid4(),
        permissions=frozenset({"job:read"}),
        endpoint_group_ids=frozenset({allowed_group_id}),
    )

    visible_jobs = asyncio.run(
        _jobs_visible_to_context(
            VisibleEndpointSession({visible_endpoint_id}),
            tenant_id=tenant_id,
            jobs=jobs,
            auth_context=auth_context,
        )
    )

    assert [job.id for job in visible_jobs] == [jobs[0].id, jobs[2].id]


def test_virtual_media_attach_parameters_are_redacted_for_job_and_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CREDENTIAL_MASTER_KEY", "unit-test-operation-parameter-key")
    get_settings.cache_clear()
    try:
        raw_parameters = {
            "image": "https://user:pass@images.example.test/boot.iso?token=secret",
            "inserted": True,
            "write_protected": True,
        }

        persisted = persisted_operation_parameters(
            operation="virtual_media_attach",
            parameters=raw_parameters,
            execution_enabled=True,
        )
        public = public_job_parameters({"operation": "virtual_media_attach", "parameters": persisted})

        assert "execution_parameters_encrypted" in persisted
        assert raw_parameters["image"] not in str(persisted)
        assert raw_parameters["image"] not in str(public)
        assert "execution_parameters_encrypted" not in str(public)
        assert public["parameters"]["image"]["redacted"] is True
        assert public["parameters"]["image"]["hostname"] == "images.example.test"
        assert "token" not in str(public)
        assert execution_operation_parameters({"parameters": persisted}) == raw_parameters
    finally:
        get_settings.cache_clear()


def test_advisory_virtual_media_attach_does_not_store_execution_parameters() -> None:
    raw_parameters = {"image": "https://images.example.test/boot.iso?token=secret"}

    persisted = persisted_operation_parameters(
        operation="virtual_media_attach",
        parameters=raw_parameters,
        execution_enabled=False,
    )

    assert "execution_parameters_encrypted" not in persisted
    assert raw_parameters["image"] not in str(persisted)
    assert persisted["image"]["redacted"] is True


def test_job_read_redacts_private_operation_parameters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CREDENTIAL_MASTER_KEY", "unit-test-operation-parameter-key")
    get_settings.cache_clear()
    try:
        raw_parameters = {"image": "https://images.example.test/boot.iso?token=secret"}
        persisted = persisted_operation_parameters(
            operation="virtual_media_attach",
            parameters=raw_parameters,
            execution_enabled=True,
        )
        job = Job(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            created_by_user_id=uuid.uuid4(),
            job_type="redfish.operation.virtual_media_attach",
            status=JobStatus.queued,
            progress=0,
            parameters={"operation": "virtual_media_attach", "parameters": persisted},
            result={},
            error=None,
        )
        job.created_at = job.updated_at = datetime.now(UTC)

        response = JobRead.model_validate(job).model_dump(mode="json")

        assert raw_parameters["image"] not in str(response)
        assert "execution_parameters_encrypted" not in str(response)
        assert response["parameters"]["parameters"]["image"]["redacted"] is True
    finally:
        get_settings.cache_clear()


def test_discovery_group_assignment_rejects_groups_outside_scope() -> None:
    with pytest.raises(HTTPException) as exc:
        _require_groups_in_scope(
            AuthContext(
                tenant_id=uuid.uuid4(),
                actor_user_id=uuid.uuid4(),
                permissions=frozenset({"discovery:write"}),
                endpoint_group_ids=frozenset({uuid.uuid4()}),
            ),
            [uuid.uuid4()],
        )

    assert exc.value.status_code == 403


def test_discovery_insecure_tls_requires_trust_insecure_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    app = FastAPI()
    app.include_router(jobs_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return []

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)

    response = client.post(
        "/api/v1/jobs/discovery",
        json={
            "addresses": ["bmc-1.example.com"],
            "schemes": ["https"],
            "ports": [443],
            "allow_insecure_tls": True,
        },
        headers={"X-Tenant-ID": str(tenant_id), "X-Permissions": "discovery:write"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "missing permission: trust:insecure"
    get_settings.cache_clear()
