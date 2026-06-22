import base64
import binascii
import csv
import io
import json
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import actor_user_id_dep, require_permission, session_dep, tenant_id_dep
from app.core.config import get_settings
from app.core.crypto import encrypt_secret
from app.models import Credential, Endpoint, EndpointGroup, EndpointGroupMembership
from app.models.domain import EndpointStatus
from app.redfish.explorer import ExploredResource, ExplorationResult
from app.redfish.graph import Link, stable_hash
from app.schemas.endpoints import (
    CredentialCreate,
    CredentialPreviewRead,
    CredentialRead,
    EndpointCreate,
    EndpointPage,
    EndpointRead,
    EndpointUpdate,
    GroupCreate,
    GroupRead,
)
from app.schemas.jobs import CsvImportPreview, CsvImportResult
from app.services.audit import record_audit
from app.services.credentials import preview_credential_for_endpoint
from app.services.inventory_persistence import persist_exploration_result

router = APIRouter()


@router.get("/groups", response_model=list[GroupRead])
async def list_groups(
    _permission: None = Depends(require_permission("endpoint:read")),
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
    _permission: None = Depends(require_permission("endpoint:write")),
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


@router.get("/endpoints", response_model=EndpointPage | list[EndpointRead])
async def list_endpoints(
    _permission: None = Depends(require_permission("endpoint:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=200, ge=1, le=1000),
    q: str | None = Query(default=None, min_length=1),
    status: EndpointStatus | None = None,
    group_id: uuid.UUID | None = None,
    page_size: int | None = Query(default=None, ge=1, le=1000),
    cursor: str | None = None,
) -> EndpointPage | list[Endpoint]:
    if page_size is None and q is None and status is None and group_id is None and cursor is None:
        result = await session.scalars(
            select(Endpoint)
            .where(Endpoint.tenant_id == tenant_id)
            .order_by(Endpoint.hostname)
            .limit(limit)
        )
        return list(result)

    resolved_page_size = page_size or limit
    result = await session.scalars(
        _endpoint_list_query(
            tenant_id=tenant_id,
            q=q,
            status=status,
            group_id=group_id,
            cursor=cursor,
        ).limit(resolved_page_size + 1)
    )
    endpoints = list(result)
    next_cursor = None
    if len(endpoints) > resolved_page_size:
        endpoints = endpoints[:resolved_page_size]
        next_cursor = _encode_endpoint_cursor(endpoints[-1])
    return EndpointPage(items=endpoints, next_cursor=next_cursor, page_size=resolved_page_size)


@router.get("/endpoints/{endpoint_id}", response_model=EndpointRead)
async def get_endpoint(
    endpoint_id: uuid.UUID,
    _permission: None = Depends(require_permission("endpoint:read")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Endpoint:
    return await _get_endpoint(session, tenant_id, endpoint_id)


@router.post("/endpoints", response_model=EndpointRead)
async def create_endpoint(
    payload: EndpointCreate,
    _permission: None = Depends(require_permission("endpoint:write")),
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
    _permission: None = Depends(require_permission("endpoint:write")),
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


@router.post("/endpoints/{endpoint_id}/credentials/preview", response_model=CredentialPreviewRead)
async def preview_endpoint_credential(
    endpoint_id: uuid.UUID,
    _permission: None = Depends(require_permission("credential:preview")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> CredentialPreviewRead:
    await _get_endpoint(session, tenant_id, endpoint_id)
    preview = await preview_credential_for_endpoint(session, tenant_id, endpoint_id)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="credential.preview",
        resource_type="endpoint",
        resource_id=str(endpoint_id),
        sensitivity="secret",
        after={
            "resolved": preview.resolved,
            "credential_id": str(preview.credential_id) if preview.credential_id else None,
            "scope": preview.scope,
            "group_id": str(preview.group_id) if preview.group_id else None,
            "can_decrypt": preview.can_decrypt,
        },
    )
    await session.commit()
    return CredentialPreviewRead(**preview.__dict__)


@router.post("/credentials", response_model=CredentialRead)
async def create_credential(
    payload: CredentialCreate,
    _permission: None = Depends(require_permission("credential:write")),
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


@router.post("/endpoints/{endpoint_id}/test-fixtures/reset-capability")
async def seed_endpoint_reset_fixture(
    endpoint_id: uuid.UUID,
    _permission: None = Depends(require_permission("endpoint:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> dict[str, str]:
    settings = get_settings()
    if settings.environment == "production" or not settings.test_fixtures_enabled:
        raise HTTPException(status_code=403, detail="test fixtures are disabled")
    endpoint = await _get_endpoint(session, tenant_id, endpoint_id)
    result = _reset_operation_fixture(endpoint)
    endpoint.status = EndpointStatus.reachable
    endpoint.capabilities = {
        **(endpoint.capabilities or {}),
        "systems": True,
        "resource_graph": True,
    }
    endpoint.inventory = {
        **(endpoint.inventory or {}),
        "test_fixture": "reset-capability",
    }
    await persist_exploration_result(session, tenant_id=tenant_id, endpoint=endpoint, result=result)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="endpoint.test_fixture.seed",
        resource_type="endpoint",
        resource_id=str(endpoint.id),
        after={"fixture": "reset-capability"},
    )
    await session.commit()
    return {"status": "seeded", "fixture": "reset-capability"}


@router.get("/credentials", response_model=list[CredentialRead])
async def list_credentials(
    _permission: None = Depends(require_permission("credential:read")),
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
async def preview_endpoint_csv(
    _permission: None = Depends(require_permission("endpoint:write")),
    file: UploadFile = File(...),
) -> CsvImportPreview:
    rows, columns = await _read_endpoint_csv(file)
    required = {"hostname", "address"}
    return CsvImportPreview(
        filename=file.filename or "upload.csv",
        rows_seen=len(rows),
        columns=columns,
        required_columns_present=required.issubset(set(columns)),
    )


@router.post("/imports/endpoints/csv", response_model=CsvImportResult)
async def import_endpoint_csv(
    file: UploadFile = File(...),
    _permission: None = Depends(require_permission("endpoint:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> CsvImportResult:
    rows, columns = await _read_endpoint_csv(file)
    required = {"hostname", "address"}
    if not required.issubset(set(columns)):
        raise HTTPException(status_code=400, detail="CSV requires hostname and address columns")

    created = 0
    updated = 0
    skipped = 0
    errors: list[str] = []
    touched_endpoint_ids: list[str] = []

    for row_number, row in enumerate(rows, start=2):
        hostname = (row.get("hostname") or "").strip()
        address = (row.get("address") or "").strip()
        if not hostname or not address:
            skipped += 1
            errors.append(f"row {row_number}: hostname and address are required")
            continue

        try:
            group_ids = _parse_uuid_list(row.get("group_ids") or row.get("groups") or "")
            labels = _parse_labels(row.get("labels") or "")
            port = _parse_port(row.get("port") or "")
            verify_tls = _parse_bool(row.get("verify_tls") or "", default=True)
        except ValueError as exc:
            skipped += 1
            errors.append(f"row {row_number}: {exc}")
            continue

        for group_id in group_ids:
            await _get_group(session, tenant_id, group_id)

        existing = await session.scalar(
            select(Endpoint).where(Endpoint.tenant_id == tenant_id, Endpoint.hostname == hostname)
        )
        payload = {
            "address": address,
            "scheme": (row.get("scheme") or "https").strip() or "https",
            "port": port,
            "verify_tls": verify_tls,
            "labels": labels,
        }
        if existing is None:
            endpoint = Endpoint(tenant_id=tenant_id, hostname=hostname, **payload)
            session.add(endpoint)
            await session.flush()
            created += 1
        else:
            endpoint = existing
            for key, value in payload.items():
                setattr(endpoint, key, value)
            updated += 1
        await _replace_group_memberships(session, tenant_id, endpoint.id, group_ids)
        touched_endpoint_ids.append(str(endpoint.id))

    result = CsvImportResult(
        filename=file.filename or "upload.csv",
        rows_seen=len(rows),
        created=created,
        updated=updated,
        skipped=skipped,
        errors=errors,
    )
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="endpoint.csv_import",
        resource_type="endpoint",
        resource_id=None,
        after={
            **result.model_dump(),
            "endpoint_ids": touched_endpoint_ids[:1000],
            "endpoint_ids_truncated": len(touched_endpoint_ids) > 1000,
        },
    )
    await session.commit()
    return result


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


def _endpoint_list_query(
    *,
    tenant_id: uuid.UUID,
    q: str | None,
    status: EndpointStatus | None,
    group_id: uuid.UUID | None,
    cursor: str | None,
):
    statement = select(Endpoint).where(Endpoint.tenant_id == tenant_id)
    if group_id is not None:
        statement = statement.join(
            EndpointGroupMembership,
            EndpointGroupMembership.endpoint_id == Endpoint.id,
        ).where(
            EndpointGroupMembership.tenant_id == tenant_id,
            EndpointGroupMembership.group_id == group_id,
        )
    if status is not None:
        statement = statement.where(Endpoint.status == status)
    if q is not None:
        pattern = f"%{q.strip()}%"
        statement = statement.where(
            or_(
                Endpoint.hostname.ilike(pattern),
                Endpoint.address.ilike(pattern),
                Endpoint.serial_number.ilike(pattern),
                Endpoint.vendor.ilike(pattern),
                Endpoint.model.ilike(pattern),
            )
        )
    if cursor is not None:
        cursor_hostname, cursor_id = _decode_endpoint_cursor(cursor)
        statement = statement.where(
            or_(
                Endpoint.hostname > cursor_hostname,
                and_(Endpoint.hostname == cursor_hostname, Endpoint.id > cursor_id),
            )
        )
    return statement.order_by(Endpoint.hostname, Endpoint.id)


def _encode_endpoint_cursor(endpoint: Endpoint) -> str:
    payload = {"hostname": endpoint.hostname, "id": str(endpoint.id)}
    return base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


def _decode_endpoint_cursor(cursor: str) -> tuple[str, uuid.UUID]:
    try:
        decoded = base64.urlsafe_b64decode(cursor.encode("ascii"))
        payload = json.loads(decoded.decode("utf-8"))
        hostname = payload["hostname"]
        endpoint_id = uuid.UUID(payload["id"])
    except (binascii.Error, KeyError, TypeError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="invalid endpoint cursor") from exc
    if not isinstance(hostname, str) or not hostname:
        raise HTTPException(status_code=400, detail="invalid endpoint cursor")
    return hostname, endpoint_id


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


def _reset_operation_fixture(endpoint: Endpoint) -> ExplorationResult:
    service_root = {
        "@odata.id": "/redfish/v1/",
        "@odata.type": "#ServiceRoot.v1_16_0.ServiceRoot",
        "Id": "RootService",
        "Name": "Local Test Redfish Service",
        "RedfishVersion": "1.16.0",
        "UUID": endpoint.redfish_uuid or f"test-{endpoint.id}",
        "Vendor": endpoint.vendor or "LocalTest",
        "Product": endpoint.model or "Fixture System",
        "Systems": {"@odata.id": "/redfish/v1/Systems"},
    }
    systems = {
        "@odata.id": "/redfish/v1/Systems",
        "@odata.type": "#ComputerSystemCollection.ComputerSystemCollection",
        "Name": "Computer System Collection",
        "Members@odata.count": 1,
        "Members": [{"@odata.id": "/redfish/v1/Systems/1"}],
    }
    system = {
        "@odata.id": "/redfish/v1/Systems/1",
        "@odata.type": "#ComputerSystem.v1_20_0.ComputerSystem",
        "Id": "1",
        "Name": endpoint.hostname,
        "PowerState": "On",
        "Status": {"State": "Enabled", "Health": "OK"},
        "Actions": {
            "#ComputerSystem.Reset": {
                "target": "/redfish/v1/Systems/1/Actions/ComputerSystem.Reset",
                "ResetType@Redfish.AllowableValues": [
                    "On",
                    "GracefulShutdown",
                    "ForceOff",
                    "PowerCycle",
                    "ForceRestart",
                    "GracefulRestart",
                ],
            }
        },
    }
    resources = {
        "/redfish/v1/": service_root,
        "/redfish/v1/Systems": systems,
        "/redfish/v1/Systems/1": system,
    }
    explored = {
        uri: ExploredResource(uri=uri, payload=payload, etag=None, payload_hash=stable_hash(payload))
        for uri, payload in resources.items()
    }
    edges = [
        ("/redfish/v1/", Link("Systems", "/redfish/v1/Systems")),
        ("/redfish/v1/Systems", Link("Members[0]", "/redfish/v1/Systems/1")),
    ]
    return ExplorationResult(
        resources=explored,
        edges=edges,
        action_names=["/redfish/v1/Systems/1##ComputerSystem.Reset"],
        schema_type_summary={
            "ServiceRoot": 1,
            "ComputerSystemCollection": 1,
            "ComputerSystem": 1,
        },
        fingerprint=stable_hash(resources),
    )


async def _read_endpoint_csv(file: UploadFile) -> tuple[list[dict[str, str]], list[str]]:
    content = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(content))
    rows = [dict(row) for row in reader]
    return rows, list(reader.fieldnames or [])


def _parse_uuid_list(raw: str) -> list[uuid.UUID]:
    values = [value.strip() for value in raw.replace(";", ",").split(",") if value.strip()]
    return [uuid.UUID(value) for value in values]


def _parse_labels(raw: str) -> dict:
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("labels must be a JSON object")
    return parsed


def _parse_port(raw: str) -> int:
    if not raw.strip():
        return 443
    port = int(raw)
    if port < 1 or port > 65535:
        raise ValueError("port must be between 1 and 65535")
    return port


def _parse_bool(raw: str, *, default: bool) -> bool:
    if not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "t", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "f", "no", "n", "off"}:
        return False
    raise ValueError("verify_tls must be true or false")
