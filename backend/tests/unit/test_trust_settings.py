import asyncio
import ssl
import uuid

import pytest

from app.models import TrustBundle
from app.services.trust import (
    INSECURE_TRUST,
    resolve_trust_for_endpoint,
    resolve_trust_for_groups,
    validate_ca_pem_bundle,
)


VALID_TEST_CA_PEM = """-----BEGIN CERTIFICATE-----
MIIDFTCCAf2gAwIBAgIUJB5MWojP5yIsBHvsusFTes4WfzwwDQYJKoZIhvcNAQEL
BQAwGjEYMBYGA1UEAwwPcmVkZmlzaC10ZXN0LWNhMB4XDTI2MDYyMzE1MzgyOFoX
DTI2MDcyMzE1MzgyOFowGjEYMBYGA1UEAwwPcmVkZmlzaC10ZXN0LWNhMIIBIjAN
BgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAqw5R/c8jBxq+kqvz8JFbkcAm+Ibo
SnCZpZuBkX8aKXjKuKLXk+WH+bbAfYTclizz/H5irlZzzrmR1gEoc5hT8Mxv/bJ5
gOqXkbzOrj+snVvQ63AzXJVnaFeTBZnpzaiMv0qvdOgVc5UerX6kL/a0tF4hi4Gm
TosVXNU3Cw3ie5Jli81jndd69apkp8Uz/W/BlExH7vDjkaMRhh1tgthQh8iuBXyS
2kksUXzyW0SsUdZa0nJS36WhXluGVhbtTTMzwjDZdpS87Dn5iK8ld1RwOie17j0d
ahaexjEOyWfvlxaOZjrYfv2vc2/PhUSvjk1/3xnL+AEyfEIRXup1ypXlvwIDAQAB
o1MwUTAdBgNVHQ4EFgQUnOzmfpEFC2IYngtOb++DTLvdDwIwHwYDVR0jBBgwFoAU
nOzmfpEFC2IYngtOb++DTLvdDwIwDwYDVR0TAQH/BAUwAwEB/zANBgkqhkiG9w0B
AQsFAAOCAQEAiADFDItvdD12nxITgWi43pdt1hkA1s68qJ2DzbIgI5Vd9Ug1h7nD
XaPqSF3j66N+1zs0uMDe1DTY932BKcior6ubE9k0/2tgOtxLKNsVvkLGKk7OGwqe
p0l19t6sg1dFT4aZOdyLy5+9A2Kh5kkeXlzxovTwEM7Vrt0LFRugsLWKFpM87OIY
BO+B49Gf6DiAjVHBOdkejMRpyDQ8B98A6UyM/3Ala+Yj/npzeRF2G/Q2GOD8YWXU
vooIEjrxGNgL9HhZ4D/HXZxa6CheFJn4Bp2OR4oRPFDOlrCeYxDV1gsgF1bxloTy
fBFcTH7vnSDn2gXoyPl8DufgllMvnNUf+Q==
-----END CERTIFICATE-----"""


class FakeScalarResult:
    def __init__(self, values: list) -> None:
        self._values = values

    def all(self) -> list:
        return self._values


class FakeTrustSession:
    def __init__(self, results: list[list]) -> None:
        self.results = results
        self.calls = 0

    async def scalars(self, _statement):
        result = FakeScalarResult(self.results[self.calls])
        self.calls += 1
        return result


def _trust_bundle(
    *,
    tenant_id: uuid.UUID,
    group_id: uuid.UUID | None,
    allow_insecure: bool = False,
    pem_bundle: str = VALID_TEST_CA_PEM,
) -> TrustBundle:
    return TrustBundle(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        group_id=group_id,
        name="test trust",
        allow_insecure=allow_insecure,
        pem_bundle=pem_bundle,
    )


def test_group_trust_bundle_resolves_to_ssl_context_before_tenant_default() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    group_bundle = _trust_bundle(tenant_id=tenant_id, group_id=group_id)
    tenant_bundle = _trust_bundle(tenant_id=tenant_id, group_id=None, allow_insecure=True, pem_bundle="")

    trust = asyncio.run(resolve_trust_for_groups(FakeTrustSession([[group_bundle], [tenant_bundle]]), tenant_id, [group_id]))

    assert trust.mode == "ca_bundle"
    assert trust.verify_tls is True
    assert isinstance(trust.verify, ssl.SSLContext)


def test_insecure_trust_bundle_turns_off_tls_verification() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()
    group_bundle = _trust_bundle(tenant_id=tenant_id, group_id=group_id, allow_insecure=True, pem_bundle="")

    trust = asyncio.run(resolve_trust_for_groups(FakeTrustSession([[group_bundle]]), tenant_id, [group_id]))

    assert trust == INSECURE_TRUST


def test_endpoint_trust_uses_endpoint_group_memberships() -> None:
    tenant_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    group_id = uuid.uuid4()
    group_bundle = _trust_bundle(tenant_id=tenant_id, group_id=group_id)

    trust = asyncio.run(
        resolve_trust_for_endpoint(
            FakeTrustSession([[group_id], [group_bundle]]),
            tenant_id,
            endpoint_id,
        )
    )

    assert trust.mode == "ca_bundle"
    assert isinstance(trust.verify, ssl.SSLContext)


def test_validate_ca_pem_bundle_rejects_private_keys_and_invalid_certificates() -> None:
    assert validate_ca_pem_bundle(VALID_TEST_CA_PEM) == VALID_TEST_CA_PEM
    with pytest.raises(ValueError, match="private keys"):
        validate_ca_pem_bundle("-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----")
    with pytest.raises(ValueError, match="valid CA certificates"):
        validate_ca_pem_bundle("-----BEGIN CERTIFICATE-----\nMIIFAKE\n-----END CERTIFICATE-----")
