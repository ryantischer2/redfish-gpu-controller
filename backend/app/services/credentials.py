import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_secret
from app.models import Credential, EndpointGroupMembership

CredentialScope = Literal["endpoint", "group", "tenant"]


@dataclass(frozen=True)
class CredentialMatch:
    credential: Credential
    scope: CredentialScope
    group_id: uuid.UUID | None


@dataclass(frozen=True)
class ResolvedCredential:
    credential_id: uuid.UUID
    name: str
    scope: CredentialScope
    group_id: uuid.UUID | None
    priority: int
    username: str
    password: str


@dataclass(frozen=True)
class CredentialPreview:
    endpoint_id: uuid.UUID
    resolved: bool
    credential_id: uuid.UUID | None = None
    credential_name: str | None = None
    scope: CredentialScope | None = None
    group_id: uuid.UUID | None = None
    priority: int | None = None
    can_decrypt: bool | None = None
    username_configured: bool = False
    password_configured: bool = False


async def select_credential_for_endpoint(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
) -> CredentialMatch | None:
    endpoint_credential = await _first_credential(
        session,
        select(Credential)
        .where(
            Credential.tenant_id == tenant_id,
            Credential.enabled.is_(True),
            Credential.endpoint_id == endpoint_id,
        )
        .order_by(Credential.priority, Credential.name)
        .limit(1),
    )
    if endpoint_credential is not None:
        return CredentialMatch(
            credential=endpoint_credential,
            scope="endpoint",
            group_id=endpoint_credential.group_id,
        )

    group_ids_result = await session.scalars(
        select(EndpointGroupMembership.group_id).where(
            EndpointGroupMembership.tenant_id == tenant_id,
            EndpointGroupMembership.endpoint_id == endpoint_id,
        )
    )
    group_ids = list(group_ids_result.all())
    if group_ids:
        group_credential = await _first_credential(
            session,
            select(Credential)
            .where(
                Credential.tenant_id == tenant_id,
                Credential.enabled.is_(True),
                Credential.endpoint_id.is_(None),
                Credential.group_id.in_(group_ids),
            )
            .order_by(Credential.priority, Credential.name)
            .limit(1),
        )
        if group_credential is not None:
            return CredentialMatch(
                credential=group_credential,
                scope="group",
                group_id=group_credential.group_id,
            )

    tenant_credential = await _first_credential(
        session,
        select(Credential)
        .where(
            Credential.tenant_id == tenant_id,
            Credential.enabled.is_(True),
            Credential.endpoint_id.is_(None),
            Credential.group_id.is_(None),
        )
        .order_by(Credential.priority, Credential.name)
        .limit(1),
    )
    if tenant_credential is None:
        return None
    return CredentialMatch(credential=tenant_credential, scope="tenant", group_id=None)


async def resolve_credential_for_endpoint(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
) -> ResolvedCredential | None:
    match = await select_credential_for_endpoint(session, tenant_id, endpoint_id)
    if match is None:
        return None

    credential = match.credential
    return ResolvedCredential(
        credential_id=credential.id,
        name=credential.name,
        scope=match.scope,
        group_id=match.group_id,
        priority=credential.priority,
        username=decrypt_secret(credential.encrypted_username),
        password=decrypt_secret(credential.encrypted_password),
    )


async def preview_credential_for_endpoint(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
) -> CredentialPreview:
    match = await select_credential_for_endpoint(session, tenant_id, endpoint_id)
    if match is None:
        return CredentialPreview(endpoint_id=endpoint_id, resolved=False)

    credential = match.credential
    try:
        username = decrypt_secret(credential.encrypted_username)
        password = decrypt_secret(credential.encrypted_password)
        can_decrypt = True
        username_configured = bool(username)
        password_configured = bool(password)
    except ValueError:
        can_decrypt = False
        username_configured = False
        password_configured = False

    return CredentialPreview(
        endpoint_id=endpoint_id,
        resolved=True,
        credential_id=credential.id,
        credential_name=credential.name,
        scope=match.scope,
        group_id=match.group_id,
        priority=credential.priority,
        can_decrypt=can_decrypt,
        username_configured=username_configured,
        password_configured=password_configured,
    )


async def _first_credential(session: AsyncSession, statement: object) -> Credential | None:
    result = await session.scalars(statement)
    return result.first()
