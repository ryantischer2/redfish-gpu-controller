import asyncio
import uuid

import pytest

from app.agent.tool_schemas import CreateFirmwareUpdatePlanRequest
from app.services.firmware_planner import create_firmware_plan


class FakeFirmwarePlannerSession:
    def __init__(self, visible_endpoint_ids: list[uuid.UUID] | None = None) -> None:
        self.visible_endpoint_ids = visible_endpoint_ids

    async def scalars(self, statement):
        del statement
        if self.visible_endpoint_ids is not None:
            return self.visible_endpoint_ids
        return [self.endpoint_id]

    async def get(self, model, key):
        del model, key
        return None


def test_firmware_planner_rejects_non_uuid_artifact_reference() -> None:
    session = FakeFirmwarePlannerSession()
    session.endpoint_id = uuid.uuid4()

    with pytest.raises(ValueError, match="artifact UUID"):
        asyncio.run(
            create_firmware_plan(
                session,
                tenant_id=uuid.uuid4(),
                requested_by_user_id=uuid.uuid4(),
                request=CreateFirmwareUpdatePlanRequest(
                    target_device_ids=[str(session.endpoint_id)],
                    component_class="gpu_tray",
                    target_version="24.09.1",
                    firmware_image_id="external-string",
                    apply_time="maintenance_window",
                    maintenance_window_id="mw-1",
                ),
            )
        )


def test_firmware_planner_rejects_targets_outside_endpoint_group_scope() -> None:
    target_id = uuid.uuid4()
    session = FakeFirmwarePlannerSession(visible_endpoint_ids=[])

    with pytest.raises(ValueError, match="not visible in this tenant scope"):
        asyncio.run(
            create_firmware_plan(
                session,
                tenant_id=uuid.uuid4(),
                requested_by_user_id=uuid.uuid4(),
                endpoint_group_ids=frozenset({uuid.uuid4()}),
                request=CreateFirmwareUpdatePlanRequest(
                    target_device_ids=[str(target_id)],
                    component_class="gpu_tray",
                    target_version="24.09.1",
                    firmware_image_id=str(uuid.uuid4()),
                    apply_time="maintenance_window",
                    maintenance_window_id="mw-1",
                ),
            )
        )
