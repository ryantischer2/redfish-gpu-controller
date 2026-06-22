import asyncio
import uuid

import pytest

from app.agent.tool_schemas import CreateFirmwareUpdatePlanRequest
from app.services.firmware_planner import create_firmware_plan


class FakeFirmwarePlannerSession:
    async def scalars(self, statement):
        del statement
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
