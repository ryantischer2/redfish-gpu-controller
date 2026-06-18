import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ResourceNode
from app.services.redfish_operations import resource_schema_names_for_operation


async def resource_payloads_for_operation(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    operation: str,
) -> dict[str, dict]:
    schema_names = resource_schema_names_for_operation(operation)
    rows = await session.scalars(
        select(ResourceNode).where(
            ResourceNode.tenant_id == tenant_id,
            ResourceNode.endpoint_id == endpoint_id,
            ResourceNode.schema_name.in_(schema_names),
        )
    )
    return {node.uri: node.raw_json for node in rows}
