import base64
import binascii
import csv
import hashlib
import hmac
import io
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from sqlalchemy import and_, delete, exists, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, actor_user_id_dep, auth_context_dep, has_permission, require_permission, session_dep, tenant_id_dep
from app.core.config import get_settings
from app.core.crypto import encrypt_secret
from app.models import Credential, Endpoint, EndpointGroup, EndpointGroupMembership, TrustBundle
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
    TrustBundleCreate,
    TrustBundleRead,
    validate_public_labels,
)
from app.schemas.jobs import CsvImportPreview, CsvImportResult
from app.services.audit import record_audit
from app.services.credentials import CredentialPreview, preview_credential_for_endpoint
from app.services.inventory_persistence import persist_exploration_result
from app.services.trust import validate_ca_pem_bundle

router = APIRouter()

MAX_ENDPOINT_CSV_BYTES = 5 * 1024 * 1024
MAX_ENDPOINT_CSV_ROWS = 10_000
CSV_PREVIEW_TOKEN_TTL = timedelta(minutes=15)
ALLOWED_CSV_CONTENT_TYPES = {
    "",
    "application/csv",
    "application/octet-stream",
    "application/vnd.ms-excel",
    "text/csv",
    "text/plain",
}
REQUIRED_CSV_COLUMNS = {"hostname", "address"}


@dataclass(frozen=True)
class EndpointCsvUpload:
    filename: str
    rows: list[dict[str, str]]
    columns: list[str]
    digest: str


@dataclass(frozen=True)
class PlannedCsvEndpoint:
    hostname: str
    payload: dict
    group_ids: list[uuid.UUID]
    existing_endpoint_id: uuid.UUID | None


@dataclass(frozen=True)
class EndpointCsvImportPlan:
    upload: EndpointCsvUpload
    required_columns_present: bool
    created: int
    updated: int
    skipped: int
    errors: list[str]
    planned_endpoints: list[PlannedCsvEndpoint]

    @property
    def can_import(self) -> bool:
        return self.required_columns_present and not self.errors


@router.get("/groups", response_model=list[GroupRead])
async def list_groups(
    _permission: None = Depends(require_permission("endpoint:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> list[EndpointGroup]:
    statement = select(EndpointGroup).where(EndpointGroup.tenant_id == tenant_id)
    if auth_context.endpoint_group_ids is not None:
        if not auth_context.endpoint_group_ids:
            return []
        statement = statement.where(EndpointGroup.id.in_(auth_context.endpoint_group_ids))
    result = await session.scalars(statement.order_by(EndpointGroup.name))
    return list(result)


@router.post("/groups", response_model=GroupRead)
async def create_group(
    payload: GroupCreate,
    _permission: None = Depends(require_permission("endpoint:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> EndpointGroup:
    _require_unscoped_endpoint_write(auth_context)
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
    auth_context: AuthContext = Depends(auth_context_dep),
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
            _endpoint_list_query(
                tenant_id=tenant_id,
                q=None,
                status=None,
                group_id=None,
                cursor=None,
                endpoint_group_ids=auth_context.endpoint_group_ids,
            ).limit(limit)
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
            endpoint_group_ids=auth_context.endpoint_group_ids,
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
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Endpoint:
    return await _get_endpoint(session, tenant_id, endpoint_id, auth_context.endpoint_group_ids)


@router.post("/endpoints", response_model=EndpointRead)
async def create_endpoint(
    payload: EndpointCreate,
    _permission: None = Depends(require_permission("endpoint:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Endpoint:
    _require_unscoped_endpoint_write(auth_context)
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
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Endpoint:
    _require_unscoped_endpoint_write(auth_context)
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
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> CredentialPreviewRead:
    await _get_endpoint(session, tenant_id, endpoint_id, auth_context.endpoint_group_ids)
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
    return _credential_preview_read(preview, auth_context)


@router.post("/credentials", response_model=CredentialRead)
async def create_credential(
    payload: CredentialCreate,
    _permission: None = Depends(require_permission("credential:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> Credential:
    _require_unscoped_endpoint_write(auth_context)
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
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> dict[str, str]:
    _require_unscoped_endpoint_write(auth_context)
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
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[Credential]:
    result = await session.scalars(
        _credential_list_query(
            tenant_id=tenant_id,
            endpoint_group_ids=auth_context.endpoint_group_ids,
        )
        .order_by(Credential.priority, Credential.name)
        .limit(limit)
    )
    return list(result)


@router.get("/trust-bundles", response_model=list[TrustBundleRead])
async def list_trust_bundles(
    _permission: None = Depends(require_permission("trust:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[TrustBundleRead]:
    result = await session.scalars(
        _trust_bundle_list_query(
            tenant_id=tenant_id,
            endpoint_group_ids=auth_context.endpoint_group_ids,
        )
        .order_by(TrustBundle.name)
        .limit(limit)
    )
    return [_trust_bundle_read(bundle) for bundle in result]


@router.post("/trust-bundles", response_model=TrustBundleRead)
async def create_trust_bundle(
    payload: TrustBundleCreate,
    _permission: None = Depends(require_permission("trust:write")),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
    auth_context: AuthContext = Depends(auth_context_dep),
    authorization: str | None = Header(default=None),
    x_permissions: str | None = Header(default=None),
) -> TrustBundleRead:
    _require_unscoped_endpoint_write(auth_context)
    try:
        pem_bundle = validate_ca_pem_bundle(payload.pem_bundle)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not pem_bundle and not payload.allow_insecure:
        raise HTTPException(status_code=400, detail="PEM bundle or allow_insecure is required")
    if payload.allow_insecure and not _request_has_permission(
        "trust:insecure",
        authorization=authorization,
        x_permissions=x_permissions,
        auth_context=auth_context,
    ):
        raise HTTPException(status_code=403, detail="missing permission: trust:insecure")
    if payload.group_id:
        await _get_group(session, tenant_id, payload.group_id)

    trust_bundle = TrustBundle(
        tenant_id=tenant_id,
        group_id=payload.group_id,
        name=payload.name,
        pem_bundle=pem_bundle,
        allow_insecure=payload.allow_insecure,
    )
    session.add(trust_bundle)
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="trust_bundle.create",
        resource_type="trust_bundle",
        resource_id=str(trust_bundle.id),
        sensitivity="high_risk" if trust_bundle.allow_insecure else "secret",
        after={"redacted": True},
    )
    await session.commit()
    await session.refresh(trust_bundle)
    return _trust_bundle_read(trust_bundle)


@router.post("/imports/endpoints/csv/preview", response_model=CsvImportPreview)
async def preview_endpoint_csv(
    _permission: None = Depends(require_permission("endpoint:write")),
    file: UploadFile = File(...),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> CsvImportPreview:
    _require_unscoped_endpoint_write(auth_context)
    upload = await _read_endpoint_csv(file)
    plan = await _plan_endpoint_csv_import(session, tenant_id, upload)
    token: str | None = None
    expires_at: datetime | None = None
    if plan.can_import:
        token, expires_at = _create_csv_preview_token(
            secret=get_settings().jwt_secret,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            upload=upload,
        )
    preview = _csv_preview_response(plan, token, expires_at)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="endpoint.csv_import.preview",
        resource_type="endpoint",
        resource_id=None,
        after={
            "filename": preview.filename,
            "rows_seen": preview.rows_seen,
            "columns": preview.columns,
            "required_columns_present": preview.required_columns_present,
            "created": preview.created,
            "updated": preview.updated,
            "skipped": preview.skipped,
            "error_count": len(preview.errors),
            "digest": upload.digest,
        },
    )
    await session.commit()
    return preview


@router.post("/imports/endpoints/csv", response_model=CsvImportResult)
async def import_endpoint_csv(
    file: UploadFile = File(...),
    preview_token: str = Form(...),
    _permission: None = Depends(require_permission("endpoint:write")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    actor_user_id: uuid.UUID | None = Depends(actor_user_id_dep),
    session: AsyncSession = Depends(session_dep),
) -> CsvImportResult:
    _require_unscoped_endpoint_write(auth_context)
    upload = await _read_endpoint_csv(file)
    try:
        _verify_csv_preview_token(
            secret=get_settings().jwt_secret,
            token=preview_token,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            upload=upload,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"CSV import requires a valid preview token: {exc}") from exc

    plan = await _plan_endpoint_csv_import(session, tenant_id, upload)
    if not plan.can_import:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "CSV import no longer matches a valid preview",
                "errors": plan.errors,
                "required_columns_present": plan.required_columns_present,
            },
        )

    touched_endpoint_ids: list[str] = []
    changed_fields: list[dict[str, object]] = []
    for row in plan.planned_endpoints:
        if row.existing_endpoint_id is None:
            endpoint = Endpoint(tenant_id=tenant_id, hostname=row.hostname, **row.payload)
            session.add(endpoint)
            await session.flush()
            changed_fields.append({"endpoint_id": str(endpoint.id), "mode": "created"})
        else:
            endpoint = await _get_endpoint(session, tenant_id, row.existing_endpoint_id)
            changes = {
                key: {"before": getattr(endpoint, key), "after": value}
                for key, value in row.payload.items()
                if getattr(endpoint, key) != value
            }
            for key, value in row.payload.items():
                setattr(endpoint, key, value)
            changed_fields.append({"endpoint_id": str(endpoint.id), "mode": "updated", "changes": changes})
        await _replace_group_memberships(session, tenant_id, endpoint.id, row.group_ids)
        touched_endpoint_ids.append(str(endpoint.id))

    result = CsvImportResult(
        filename=upload.filename,
        rows_seen=len(upload.rows),
        created=plan.created,
        updated=plan.updated,
        skipped=plan.skipped,
        errors=plan.errors,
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
            "digest": upload.digest,
            "endpoint_ids": touched_endpoint_ids[:1000],
            "endpoint_ids_truncated": len(touched_endpoint_ids) > 1000,
            "changed_fields": changed_fields[:250],
            "changed_fields_truncated": len(changed_fields) > 250,
        },
    )
    await session.commit()
    return result


def _csv_preview_response(plan: EndpointCsvImportPlan, token: str | None, expires_at: datetime | None) -> CsvImportPreview:
    return CsvImportPreview(
        filename=plan.upload.filename,
        rows_seen=len(plan.upload.rows),
        columns=plan.upload.columns,
        required_columns_present=plan.required_columns_present,
        created=plan.created,
        updated=plan.updated,
        skipped=plan.skipped,
        errors=plan.errors,
        preview_token=token,
        expires_at=expires_at,
    )


async def _get_endpoint(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    endpoint_group_ids: frozenset[uuid.UUID] | None = None,
) -> Endpoint:
    endpoint = await session.get(Endpoint, endpoint_id)
    if not endpoint or endpoint.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="endpoint not found")
    if not await _endpoint_in_group_scope(session, tenant_id, endpoint_id, endpoint_group_ids):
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
    endpoint_group_ids: frozenset[uuid.UUID] | None,
):
    statement = select(Endpoint).where(Endpoint.tenant_id == tenant_id)
    if endpoint_group_ids is not None:
        if not endpoint_group_ids:
            statement = statement.where(false())
        else:
            statement = statement.where(_endpoint_group_scope_exists(tenant_id, endpoint_group_ids))
    if group_id is not None:
        if endpoint_group_ids is not None and group_id not in endpoint_group_ids:
            statement = statement.where(false())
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


def _credential_list_query(
    *,
    tenant_id: uuid.UUID,
    endpoint_group_ids: frozenset[uuid.UUID] | None,
):
    statement = select(Credential).where(Credential.tenant_id == tenant_id)
    if endpoint_group_ids is None:
        return statement
    if not endpoint_group_ids:
        return statement.where(false())
    scoped_endpoint_ids = select(EndpointGroupMembership.endpoint_id).where(
        EndpointGroupMembership.tenant_id == tenant_id,
        EndpointGroupMembership.group_id.in_(endpoint_group_ids),
    )
    return statement.where(
        or_(
            Credential.group_id.in_(endpoint_group_ids),
            Credential.endpoint_id.in_(scoped_endpoint_ids),
        )
    )


def _trust_bundle_list_query(
    *,
    tenant_id: uuid.UUID,
    endpoint_group_ids: frozenset[uuid.UUID] | None,
):
    statement = select(TrustBundle).where(TrustBundle.tenant_id == tenant_id)
    if endpoint_group_ids is None:
        return statement
    if not endpoint_group_ids:
        return statement.where(false())
    return statement.where(TrustBundle.group_id.in_(endpoint_group_ids))


def _endpoint_group_scope_exists(
    tenant_id: uuid.UUID,
    endpoint_group_ids: frozenset[uuid.UUID],
):
    return exists(
        select(EndpointGroupMembership.endpoint_id).where(
            EndpointGroupMembership.tenant_id == tenant_id,
            EndpointGroupMembership.endpoint_id == Endpoint.id,
            EndpointGroupMembership.group_id.in_(endpoint_group_ids),
        )
    )


async def _endpoint_in_group_scope(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    endpoint_group_ids: frozenset[uuid.UUID] | None,
) -> bool:
    if endpoint_group_ids is None:
        return True
    if not endpoint_group_ids:
        return False
    scoped_endpoint_id = await session.scalar(
        select(EndpointGroupMembership.endpoint_id)
        .where(
            EndpointGroupMembership.tenant_id == tenant_id,
            EndpointGroupMembership.endpoint_id == endpoint_id,
            EndpointGroupMembership.group_id.in_(endpoint_group_ids),
        )
        .limit(1)
    )
    return scoped_endpoint_id is not None


def _require_unscoped_endpoint_write(auth_context: AuthContext) -> None:
    if auth_context.endpoint_group_ids is not None:
        raise HTTPException(status_code=403, detail="group-scoped membership cannot perform tenant-level endpoint writes")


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


def _trust_bundle_read(bundle: TrustBundle) -> TrustBundleRead:
    return TrustBundleRead(
        id=bundle.id,
        tenant_id=bundle.tenant_id,
        group_id=bundle.group_id,
        name=bundle.name,
        allow_insecure=bundle.allow_insecure,
        pem_configured=bool(bundle.pem_bundle),
        created_at=bundle.created_at,
        updated_at=bundle.updated_at,
    )


def _credential_preview_read(preview: CredentialPreview, auth_context: AuthContext) -> CredentialPreviewRead:
    payload = dict(preview.__dict__)
    if auth_context.endpoint_group_ids is not None and preview.scope == "tenant":
        payload.update(
            credential_id=None,
            credential_name=None,
            group_id=None,
            priority=None,
        )
    return CredentialPreviewRead(**payload)


def _request_has_permission(
    permission: str,
    *,
    authorization: str | None,
    x_permissions: str | None,
    auth_context: AuthContext,
) -> bool:
    settings = get_settings()
    if settings.environment != "production" and settings.dev_header_auth_enabled and not authorization:
        if not x_permissions:
            return True
        permissions = {item.strip() for item in x_permissions.split(",") if item.strip()}
        return permission in permissions or "*" in permissions
    return has_permission(auth_context.permissions, permission)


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


async def _read_endpoint_csv(file: UploadFile) -> EndpointCsvUpload:
    filename = file.filename or "upload.csv"
    _validate_csv_upload_metadata(filename, file.content_type)
    raw = await file.read(MAX_ENDPOINT_CSV_BYTES + 1)
    if len(raw) > MAX_ENDPOINT_CSV_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"CSV upload exceeds {MAX_ENDPOINT_CSV_BYTES // (1024 * 1024)} MiB limit",
        )
    try:
        content = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(content))
        rows: list[dict[str, str]] = []
        for index, row in enumerate(reader, start=1):
            if index > MAX_ENDPOINT_CSV_ROWS:
                raise HTTPException(status_code=413, detail=f"CSV exceeds {MAX_ENDPOINT_CSV_ROWS} row limit")
            rows.append({key: value or "" for key, value in row.items() if key is not None})
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded") from exc
    except csv.Error as exc:
        raise HTTPException(status_code=400, detail=f"CSV could not be parsed: {exc}") from exc
    return EndpointCsvUpload(
        filename=filename,
        rows=rows,
        columns=list(reader.fieldnames or []),
        digest=hashlib.sha256(raw).hexdigest(),
    )


async def _plan_endpoint_csv_import(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    upload: EndpointCsvUpload,
) -> EndpointCsvImportPlan:
    columns = set(upload.columns)
    required_columns_present = REQUIRED_CSV_COLUMNS.issubset(columns)
    errors: list[str] = []
    planned_rows: list[tuple[int, str, dict, list[uuid.UUID]]] = []
    seen_hostnames: set[str] = set()
    requested_group_ids: set[uuid.UUID] = set()
    candidate_hostnames: set[str] = set()

    if not required_columns_present:
        missing = ", ".join(sorted(REQUIRED_CSV_COLUMNS - columns))
        errors.append(f"missing required columns: {missing}")

    for row_number, row in enumerate(upload.rows, start=2):
        if not required_columns_present:
            continue
        try:
            hostname, payload, group_ids = _parse_endpoint_csv_row(row)
        except ValueError as exc:
            errors.append(f"row {row_number}: {exc}")
            continue
        if hostname in seen_hostnames:
            errors.append(f"row {row_number}: duplicate hostname {hostname!r} in upload")
            continue
        seen_hostnames.add(hostname)
        candidate_hostnames.add(hostname)
        requested_group_ids.update(group_ids)
        planned_rows.append((row_number, hostname, payload, group_ids))

    existing_by_hostname: dict[str, Endpoint] = {}
    if candidate_hostnames:
        result = await session.scalars(
            select(Endpoint).where(Endpoint.tenant_id == tenant_id, Endpoint.hostname.in_(candidate_hostnames))
        )
        existing_by_hostname = {endpoint.hostname: endpoint for endpoint in result.all()}

    if requested_group_ids:
        result = await session.scalars(
            select(EndpointGroup).where(
                EndpointGroup.tenant_id == tenant_id,
                EndpointGroup.id.in_(requested_group_ids),
            )
        )
        found_group_ids = {group.id for group in result.all()}
        missing_group_ids = requested_group_ids - found_group_ids
        if missing_group_ids:
            missing = ", ".join(sorted(str(group_id) for group_id in missing_group_ids))
            errors.append(f"group_ids do not exist in tenant: {missing}")

    planned_endpoints = [
        PlannedCsvEndpoint(
            hostname=hostname,
            payload=payload,
            group_ids=group_ids,
            existing_endpoint_id=existing_by_hostname[hostname].id if hostname in existing_by_hostname else None,
        )
        for _, hostname, payload, group_ids in planned_rows
    ]
    committable_endpoints = planned_endpoints if not errors else []
    return EndpointCsvImportPlan(
        upload=upload,
        required_columns_present=required_columns_present,
        created=sum(1 for endpoint in committable_endpoints if endpoint.existing_endpoint_id is None),
        updated=sum(1 for endpoint in committable_endpoints if endpoint.existing_endpoint_id is not None),
        skipped=len(upload.rows) - len(committable_endpoints),
        errors=errors,
        planned_endpoints=committable_endpoints,
    )


def _parse_endpoint_csv_row(row: dict[str, str]) -> tuple[str, dict, list[uuid.UUID]]:
    hostname = (row.get("hostname") or "").strip()
    address = (row.get("address") or "").strip()
    scheme = (row.get("scheme") or "https").strip().lower() or "https"
    if not hostname or not address:
        raise ValueError("hostname and address are required")
    if len(hostname) > 255:
        raise ValueError("hostname must be 255 characters or less")
    if len(address) > 255:
        raise ValueError("address must be 255 characters or less")
    if scheme not in {"http", "https"}:
        raise ValueError("scheme must be http or https")
    group_ids = _parse_uuid_list(row.get("group_ids") or row.get("groups") or "")
    labels = _parse_labels(row.get("labels") or "")
    port = _parse_port(row.get("port") or "")
    verify_tls = _parse_bool(row.get("verify_tls") or "", default=True)
    return (
        hostname,
        {
            "address": address,
            "scheme": scheme,
            "port": port,
            "verify_tls": verify_tls,
            "labels": labels,
        },
        group_ids,
    )


def _validate_csv_upload_metadata(filename: str, content_type: str | None) -> None:
    normalized_type = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_type not in ALLOWED_CSV_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="upload must be a CSV file")
    if "." in filename and not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="upload filename must end with .csv")


def _create_csv_preview_token(
    *,
    secret: str,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    upload: EndpointCsvUpload,
    ttl: timedelta = CSV_PREVIEW_TOKEN_TTL,
) -> tuple[str, datetime]:
    expires_at = datetime.fromtimestamp(int((datetime.now(UTC) + ttl).timestamp()), tz=UTC)
    payload = {
        "tenant_id": str(tenant_id),
        "actor_user_id": str(actor_user_id) if actor_user_id else None,
        "digest": upload.digest,
        "filename": upload.filename,
        "rows_seen": len(upload.rows),
        "expires_at": int(expires_at.timestamp()),
        "nonce": uuid.uuid4().hex,
    }
    payload_segment = _base64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = _sign_csv_preview_token(secret, payload_segment)
    return f"csvpreview.{payload_segment}.{signature}", expires_at


def _verify_csv_preview_token(
    *,
    secret: str,
    token: str | None,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    upload: EndpointCsvUpload,
    now: datetime | None = None,
) -> None:
    if not token:
        raise ValueError("missing preview token")
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "csvpreview":
        raise ValueError("invalid preview token format")
    _, payload_segment, signature = parts
    expected_signature = _sign_csv_preview_token(secret, payload_segment)
    if not hmac.compare_digest(signature, expected_signature):
        raise ValueError("invalid preview token signature")
    try:
        payload = json.loads(_base64url_decode(payload_segment).decode("utf-8"))
        payload_tenant_id = uuid.UUID(payload["tenant_id"])
        payload_actor_user_id = uuid.UUID(payload["actor_user_id"]) if payload.get("actor_user_id") else None
        expires_at = datetime.fromtimestamp(int(payload["expires_at"]), tz=UTC)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, binascii.Error) as exc:
        raise ValueError("invalid preview token payload") from exc
    if (
        payload_tenant_id != tenant_id
        or payload_actor_user_id != actor_user_id
        or payload.get("digest") != upload.digest
        or payload.get("filename") != upload.filename
        or payload.get("rows_seen") != len(upload.rows)
    ):
        raise ValueError("preview token does not match uploaded CSV")
    if expires_at <= (now or datetime.now(UTC)):
        raise ValueError("preview token expired")


def _sign_csv_preview_token(secret: str, payload_segment: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_segment.encode("ascii"), hashlib.sha256).digest()
    return _base64url_encode(digest)


def _base64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _base64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}".encode("ascii"))


def _parse_uuid_list(raw: str) -> list[uuid.UUID]:
    values = [value.strip() for value in raw.replace(";", ",").split(",") if value.strip()]
    return [uuid.UUID(value) for value in values]


def _parse_labels(raw: str) -> dict:
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("labels must be a JSON object")
    return validate_public_labels(parsed)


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
