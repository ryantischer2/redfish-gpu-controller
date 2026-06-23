import uuid

from fastapi import HTTPException
from sqlalchemy import exists, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Endpoint, EndpointGroupMembership


def apply_endpoint_group_scope(
    statement,
    *,
    tenant_id: uuid.UUID,
    endpoint_id_column,
    endpoint_group_ids: frozenset[uuid.UUID] | None,
    include_unassigned: bool = False,
):
    if endpoint_group_ids is None:
        return statement
    if not endpoint_group_ids:
        scoped_clause = false()
    else:
        scoped_clause = exists(
            select(EndpointGroupMembership.endpoint_id).where(
                EndpointGroupMembership.tenant_id == tenant_id,
                EndpointGroupMembership.endpoint_id == endpoint_id_column,
                EndpointGroupMembership.group_id.in_(endpoint_group_ids),
            )
        )
    if include_unassigned:
        scoped_clause = or_(endpoint_id_column.is_(None), scoped_clause)
    return statement.where(scoped_clause)


async def visible_endpoint_ids(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint_ids: list[uuid.UUID],
    endpoint_group_ids: frozenset[uuid.UUID] | None,
) -> set[uuid.UUID]:
    statement = select(Endpoint.id).where(Endpoint.tenant_id == tenant_id, Endpoint.id.in_(endpoint_ids))
    statement = apply_endpoint_group_scope(
        statement,
        tenant_id=tenant_id,
        endpoint_id_column=Endpoint.id,
        endpoint_group_ids=endpoint_group_ids,
    )
    result = await session.scalars(statement)
    return set(result)


async def require_visible_endpoint_ids(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    endpoint_ids: list[uuid.UUID],
    endpoint_group_ids: frozenset[uuid.UUID] | None,
    detail: str,
) -> None:
    if set(await visible_endpoint_ids(
        session,
        tenant_id=tenant_id,
        endpoint_ids=endpoint_ids,
        endpoint_group_ids=endpoint_group_ids,
    )) != set(endpoint_ids):
        raise HTTPException(status_code=404, detail=detail)
