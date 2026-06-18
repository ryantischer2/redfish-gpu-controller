import csv
import io
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import actor_user_id_dep, session_dep, tenant_id_dep
from app.core.crypto import encrypt_secret
from app.models import Credential, Endpoint, EndpointGroup, EndpointGroupMembership
from app.schemas.endpoints import (
    CredentialCreate,
    CredentialRead,
    EndpointCreate,
    EndpointRead,
    EndpointUpdate,
    GroupCreate,
    GroupRead,
)
from app.schemas.jobs import CsvImportPreview
from app.services.audit import record_audit

router = APIRouter()


@router.get("/groups", response_model=list[GroupRead])
async def list_groups(
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> list[EndpointGroup]:
    result = await session.scalars(
        select(EndpointGroup).where(EndpointGroup.tenant_id == tenant_id).order_by(EndpointGroup.name)
    )
    return list(result)


@router.post("/groups", response_model=GroupRead)
async def create_group(
    payload: GroupCreate,
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> EndpointGroup:
    group = EndpointGroup(tenant_id=tenant_id, **payload.model_dump())
    session.add(group)
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="group.create",
        resource_type="endpoint_group",
        resource_id=str(group.id),
        after=payload.model_dump(),
    )
    await session.commit()
    await session.refresh(group)
    return group


@router.get("/endpoints", response_model=list[EndpointRead])
async def list_endpoints(
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = 200,
) -> list[Endpoint]:
    result = await session.scalars(
        select(Endpoint)
        .where(Endpoint.tenant_id == tenant_id)
        .order_by(Endpoint.hostname)
        .limit(min(limit, 1000))
    )
    return list(result)


@router.post("/endpoints", response_model=EndpointRead)
async def create_endpoint(
    payload: EndpointCreate,
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Endpoint:
    data = payload.model_dump(exclude={"group_ids"})
    endpoint = Endpoint(tenant_id=tenant_id, **data)
    session.add(endpoint)
    await session.flush()
    await _replace_group_memberships(session, tenant_id, endpoint.id, payload.group_ids)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="endpoint.create",
        resource_type="endpoint",
        resource_id=str(endpoint.id),
        after=payload.model_dump(exclude={"group_ids"}),
    )
    await session.commit()
    await session.refresh(endpoint)
    return endpoint


@router.patch("/endpoints/{endpoint_id}", response_model=EndpointRead)
async def update_endpoint(
    endpoint_id: uuid.UUID,
    payload: EndpointUpdate,
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Endpoint:
    endpoint = await _get_endpoint(session, tenant_id, endpoint_id)
    before = _endpoint_snapshot(endpoint)
    data = payload.model_dump(exclude_unset=True, exclude={"group_ids"})
    for key, value in data.items():
        setattr(endpoint, key, value)
    if payload.group_ids is not None:
        await _replace_group_memberships(session, tenant_id, endpoint.id, payload.group_ids)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="endpoint.update",
        resource_type="endpoint",
        resource_id=str(endpoint.id),
        before=before,
        after={**before, **data},
    )
    await session.commit()
    await session.refresh(endpoint)
    return endpoint


@router.post("/credentials", response_model=CredentialRead)
async def create_credential(
    payload: CredentialCreate,
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Credential:
    if payload.group_id:
        await _get_group(session, tenant_id, payload.group_id)
    if payload.endpoint_id:
        await _get_endpoint(session, tenant_id, payload.endpoint_id)

    credential = Credential(
        tenant_id=tenant_id,
        name=payload.name,
        group_id=payload.group_id,
        endpoint_id=payload.endpoint_id,
        priority=payload.priority,
        encrypted_username=encrypt_secret(payload.username),
        encrypted_password=encrypt_secret(payload.password),
    )
    session.add(credential)
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="credential.create",
        resource_type="credential",
        resource_id=str(credential.id),
        sensitivity="secret",
        after={
            "name": credential.name,
            "group_id": str(credential.group_id) if credential.group_id else None,
            "endpoint_id": str(credential.endpoint_id) if credential.endpoint_id else None,
            "priority": credential.priority,
        },
    )
    await session.commit()
    await session.refresh(credential)
    return credential


@router.get("/credentials", response_model=list[CredentialRead])
async def list_credentials(
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> list[Credential]:
    result = await session.scalars(
        select(Credential)
        .where(Credential.tenant_id == tenant_id)
        .order_by(Credential.priority, Credential.name)
    )
    return list(result)


@router.post("/imports/endpoints/csv/preview", response_model=CsvImportPreview)
async def preview_endpoint_csv(file: UploadFile = File(...)) -> CsvImportPreview:
    content = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    rows = list(reader)
    columns = list(reader.fieldnames or [])
    required = {"hostname", "address"}
    return CsvImportPreview(
        filename=file.filename or "upload.csv",
        rows_seen=len(rows),
        columns=columns,
        required_columns_present=required.issubset(set(columns)),
    )


async def _get_endpoint(session: AsyncSession, tenant_id: uuid.UUID, endpoint_id: uuid.UUID) -> Endpoint:
    endpoint = await session.get(Endpoint, endpoint_id)
    if not endpoint or endpoint.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="endpoint not found")
    return endpoint


async def _get_group(session: AsyncSession, tenant_id: uuid.UUID, group_id: uuid.UUID) -> EndpointGroup:
    group = await session.get(EndpointGroup, group_id)
    if not group or group.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="group not found")
    return group


async def _replace_group_memberships(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    group_ids: list[uuid.UUID],
) -> None:
    for group_id in group_ids:
        await _get_group(session, tenant_id, group_id)

    await session.execute(
        delete(EndpointGroupMembership).where(
            EndpointGroupMembership.tenant_id == tenant_id,
            EndpointGroupMembership.endpoint_id == endpoint_id,
        )
    )
    for group_id in group_ids:
        session.add(
            EndpointGroupMembership(
                tenant_id=tenant_id,
                endpoint_id=endpoint_id,
                group_id=group_id,
            )
        )


def _endpoint_snapshot(endpoint: Endpoint) -> dict:
    return {
        "hostname": endpoint.hostname,
        "address": endpoint.address,
        "scheme": endpoint.scheme,
        "port": endpoint.port,
        "verify_tls": endpoint.verify_tls,
        "labels": endpoint.labels,
    }
