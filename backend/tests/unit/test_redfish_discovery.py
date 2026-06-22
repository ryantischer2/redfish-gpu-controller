import asyncio
import uuid

import pytest
from pydantic import ValidationError

from app.models import Endpoint
from app.schemas.jobs import DiscoveryJobCreate
from app.services import redfish
from app.services.redfish import RedfishClient, RedfishProbeTarget, redfish_base_url, scan_targets
from app.workers.tasks import _apply_discovery_connection


def test_probe_target_formats_ipv6_service_root_url() -> None:
    target = RedfishProbeTarget(address="::1", scheme="http", port=8080)

    assert target.service_root_url == "http://[::1]:8080/redfish/v1/"
    assert redfish_base_url("http", "::1", 8080) == "http://[::1]:8080"


def test_scan_targets_accepts_explicit_addresses(monkeypatch) -> None:
    probed: list[RedfishProbeTarget] = []

    async def fake_probe(self, target: RedfishProbeTarget):
        probed.append(target)
        return {
            "RedfishVersion": "1.16.0",
            "UUID": "sim-uuid",
            "Vendor": "NVIDIA",
            "Product": "NVIDIA DGX H100",
            "Systems": {"@odata.id": "/redfish/v1/Systems"},
            "Oem": {"NVIDIA": {}},
        }

    monkeypatch.setattr(RedfishClient, "probe", fake_probe)

    results = asyncio.run(
        scan_targets(
            cidrs=[],
            addresses=["redfish-redfish-controller-simulator"],
            schemes=["http"],
            ports=[8080],
            concurrency=4,
            timeout_seconds=1.0,
        )
    )

    assert [target.address for target in probed] == ["redfish-redfish-controller-simulator"]
    assert results[0]["capabilities"]["systems"] is True
    assert results[0]["labels"]["platform"] == "nvidia"


def test_scan_targets_rejects_excessive_target_count(monkeypatch) -> None:
    monkeypatch.setattr(redfish, "MAX_SCAN_TARGETS", 1)

    with pytest.raises(ValueError, match="maximum target count"):
        asyncio.run(
            scan_targets(
                cidrs=[],
                addresses=["bmc-01.example.com"],
                schemes=["http"],
                ports=[8080, 8443],
                concurrency=1,
                timeout_seconds=1.0,
            )
        )


def test_discovery_job_normalizes_direct_addresses_and_cidrs() -> None:
    payload = DiscoveryJobCreate(
        cidrs=["10.0.0.1/24"],
        addresses=[" Sim-DGX-H100-01. ", "sim-dgx-h100-01", "::1"],
        schemes=["HTTPS", "http", "https"],
        ports=[443, 443, 8080],
    )

    assert payload.cidrs == ["10.0.0.0/24"]
    assert payload.addresses == ["sim-dgx-h100-01", "::1"]
    assert payload.schemes == ["https", "http"]
    assert payload.ports == [443, 8080]


@pytest.mark.parametrize("address", ["   ", "http://bmc.example.com", "bmc.example.com:8443", "bad/path"])
def test_discovery_job_rejects_invalid_direct_addresses(address: str) -> None:
    with pytest.raises(ValidationError):
        DiscoveryJobCreate(addresses=[address], schemes=["http"], ports=[8080])


def test_rediscovery_updates_existing_endpoint_connection_tuple() -> None:
    endpoint = Endpoint(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        hostname="sim-dgx-h100-01",
        address="old-bmc.example.com",
        scheme="https",
        port=443,
        verify_tls=True,
    )

    _apply_discovery_connection(
        endpoint,
        {"address": "redfish-redfish-controller-simulator", "scheme": "http", "port": 8080},
        verify_tls=False,
    )

    assert endpoint.address == "redfish-redfish-controller-simulator"
    assert endpoint.scheme == "http"
    assert endpoint.port == 8080
    assert endpoint.verify_tls is False
