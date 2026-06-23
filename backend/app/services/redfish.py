import asyncio
import ipaddress
import ssl
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

MAX_SCAN_TARGETS = 250_000
HttpxVerify = bool | ssl.SSLContext


@dataclass(frozen=True)
class RedfishProbeTarget:
    address: str
    scheme: str = "https"
    port: int = 443
    verify_tls: HttpxVerify = True

    @property
    def service_root_url(self) -> str:
        return f"{redfish_base_url(self.scheme, self.address, self.port)}/redfish/v1/"

def redfish_netloc(address: str, port: int) -> str:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        host = quote(address, safe=".-_~")
    else:
        host = f"[{parsed.compressed}]" if parsed.version == 6 else parsed.compressed
    return f"{host}:{port}"


def redfish_base_url(scheme: str, address: str, port: int) -> str:
    return f"{scheme}://{redfish_netloc(address, port)}"


class RedfishClient:
    def __init__(self, timeout_seconds: float = 5.0) -> None:
        self.timeout_seconds = timeout_seconds

    async def get_service_root(
        self,
        target: RedfishProbeTarget,
        auth: tuple[str, str] | None = None,
    ) -> dict[str, Any]:
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            verify=target.verify_tls,
            follow_redirects=True,
        ) as client:
            response = await client.get(target.service_root_url, auth=auth)
            response.raise_for_status()
            data = response.json()
            if "RedfishVersion" not in data:
                raise ValueError("service root did not advertise RedfishVersion")
            return data

    async def probe(self, target: RedfishProbeTarget) -> dict[str, Any] | None:
        try:
            return await self.get_service_root(target)
        except (httpx.HTTPError, ValueError):
            return None


def detect_capabilities(service_root: dict[str, Any]) -> dict[str, bool]:
    keys = set(service_root.keys())
    return {
        "systems": "Systems" in keys,
        "chassis": "Chassis" in keys,
        "managers": "Managers" in keys,
        "event_service": "EventService" in keys,
        "update_service": "UpdateService" in keys,
        "account_service": "AccountService" in keys,
        "session_service": "SessionService" in keys,
        "task_service": "TaskService" in keys,
        "telemetry_service": "TelemetryService" in keys,
        "composition_service": "CompositionService" in keys,
    }


def auto_group_labels(service_root: dict[str, Any]) -> dict[str, str]:
    labels: dict[str, str] = {}
    vendor = service_root.get("Vendor") or service_root.get("Oem", {}).get("Vendor")
    product = service_root.get("Product")
    uuid_value = service_root.get("UUID")
    if vendor:
        labels["vendor"] = str(vendor)
    if product:
        labels["product"] = str(product)
    if uuid_value:
        labels["redfish_uuid"] = str(uuid_value)
    oem = service_root.get("Oem") or {}
    if "NVIDIA" in oem or "Nvidia" in oem:
        labels["platform"] = "nvidia"
    return labels


async def scan_targets(
    cidrs: list[str],
    schemes: list[str],
    ports: list[int],
    concurrency: int,
    timeout_seconds: float,
    verify_tls: bool = True,
    verify: HttpxVerify | None = None,
    addresses: list[str] | None = None,
) -> list[dict[str, Any]]:
    client = RedfishClient(timeout_seconds=timeout_seconds)
    semaphore = asyncio.Semaphore(concurrency)
    results: list[dict[str, Any]] = []
    max_pending = concurrency * 4
    scheduled = 0

    async def probe_one(address: str, scheme: str, port: int) -> None:
        async with semaphore:
            target = RedfishProbeTarget(
                address=address,
                scheme=scheme,
                port=port,
                verify_tls=verify if verify is not None else verify_tls,
            )
            service_root = await client.probe(target)
            if service_root:
                results.append(
                    {
                        "address": address,
                        "scheme": scheme,
                        "port": port,
                        "service_root": service_root,
                        "capabilities": detect_capabilities(service_root),
                        "labels": auto_group_labels(service_root),
                    }
                )

    pending: set[asyncio.Task] = set()
    seen_addresses: set[str] = set()

    async def schedule(address: str) -> None:
        nonlocal pending, scheduled
        for scheme in schemes:
            for port in ports:
                scheduled += 1
                if scheduled > MAX_SCAN_TARGETS:
                    raise ValueError(f"scan exceeds maximum target count of {MAX_SCAN_TARGETS}")
                pending.add(asyncio.create_task(probe_one(address, scheme, port)))
                if len(pending) >= max_pending:
                    done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()

    for address in addresses or []:
        normalized = address.strip()
        if normalized and normalized not in seen_addresses:
            await schedule(normalized)
            seen_addresses.add(normalized)

    for cidr in cidrs:
        network = ipaddress.ip_network(cidr, strict=False)
        for ip in network.hosts():
            address = str(ip)
            if address not in seen_addresses:
                await schedule(address)
                seen_addresses.add(address)

    if pending:
        await asyncio.gather(*pending)
    return results
