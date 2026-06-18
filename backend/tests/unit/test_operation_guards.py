import asyncio
import uuid

import pytest
from pydantic import ValidationError

from app.core.config import get_settings
from app.main import create_app
from app.models import Job
from app.models.domain import JobStatus
from app.schemas.jobs import MAX_OPERATION_ENDPOINTS, OperationJobCreate
from app.workers.tasks import _validate_executable_operation_job


class EmptyConfirmationSession:
    async def scalar(self, statement):
        del statement
        return None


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
