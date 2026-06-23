import ssl
import uuid
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EndpointGroupMembership, TrustBundle
from app.redfish.client import HttpxVerify


PRIVATE_KEY_MARKERS = (
    "-----BEGIN PRIVATE KEY-----",
    "-----BEGIN RSA PRIVATE KEY-----",
    "-----BEGIN EC PRIVATE KEY-----",
    "-----BEGIN OPENSSH PRIVATE KEY-----",
)


@dataclass(frozen=True)
class EffectiveTrust:
    verify: HttpxVerify
    verify_tls: bool
    mode: str


SYSTEM_TRUST = EffectiveTrust(verify=True, verify_tls=True, mode="system")
INSECURE_TRUST = EffectiveTrust(verify=False, verify_tls=False, mode="insecure")


def ssl_context_from_pem_bundle(pem_bundle: str) -> ssl.SSLContext:
    normalized = validate_ca_pem_bundle(pem_bundle)
    try:
        return ssl.create_default_context(cadata=normalized)
    except ssl.SSLError as exc:
        raise ValueError("PEM bundle must contain valid CA certificates") from exc


def validate_ca_pem_bundle(pem_bundle: str) -> str:
    normalized = pem_bundle.strip()
    if not normalized:
        return ""
    if any(marker in normalized for marker in PRIVATE_KEY_MARKERS):
        raise ValueError("PEM bundle must not include private keys")
    if "-----BEGIN CERTIFICATE-----" not in normalized or "-----END CERTIFICATE-----" not in normalized:
        raise ValueError("PEM bundle must include a certificate block")
    ssl_context_from_pem_bundle_no_recurse(normalized)
    return normalized


def ssl_context_from_pem_bundle_no_recurse(pem_bundle: str) -> ssl.SSLContext:
    try:
        return ssl.create_default_context(cadata=pem_bundle)
    except ssl.SSLError as exc:
        raise ValueError("PEM bundle must contain valid CA certificates") from exc


async def resolve_trust_for_endpoint(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
) -> EffectiveTrust:
    group_result = await session.scalars(
        select(EndpointGroupMembership.group_id).where(
            EndpointGroupMembership.tenant_id == tenant_id,
            EndpointGroupMembership.endpoint_id == endpoint_id,
        )
    )
    return await resolve_trust_for_groups(session, tenant_id, _result_values(group_result))


async def resolve_trust_for_groups(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    group_ids: Iterable[uuid.UUID],
    *,
    allow_insecure_override: bool = False,
) -> EffectiveTrust:
    if allow_insecure_override:
        return INSECURE_TRUST

    normalized_group_ids = sorted(set(group_ids), key=str)
    if normalized_group_ids:
        group_result = await session.scalars(
            select(TrustBundle)
            .where(
                TrustBundle.tenant_id == tenant_id,
                TrustBundle.group_id.in_(normalized_group_ids),
            )
            .order_by(TrustBundle.name, TrustBundle.id)
        )
        group_trust = _effective_trust_from_bundles(_result_values(group_result))
        if group_trust is not None:
            return group_trust

    tenant_result = await session.scalars(
        select(TrustBundle)
        .where(TrustBundle.tenant_id == tenant_id, TrustBundle.group_id.is_(None))
        .order_by(TrustBundle.name, TrustBundle.id)
    )
    return _effective_trust_from_bundles(_result_values(tenant_result)) or SYSTEM_TRUST


def _effective_trust_from_bundles(bundles: list[TrustBundle]) -> EffectiveTrust | None:
    if not bundles:
        return None
    if any(bundle.allow_insecure for bundle in bundles):
        return INSECURE_TRUST
    pem_bundle = "\n".join(bundle.pem_bundle.strip() for bundle in bundles if bundle.pem_bundle.strip())
    if pem_bundle:
        return EffectiveTrust(
            verify=ssl_context_from_pem_bundle(pem_bundle),
            verify_tls=True,
            mode="ca_bundle",
        )
    return None


def _result_values(result) -> list:
    if hasattr(result, "all"):
        return list(result.all())
    return list(result)
