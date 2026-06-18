import asyncio
import uuid

from sqlalchemy import or_, select

from app.db.session import AsyncSessionLocal
from app.models import Endpoint, EndpointGroupMembership, Job
from app.models.domain import EndpointStatus, JobStatus
from app.services.redfish import scan_targets
from app.workers.celery_app import celery_app


@celery_app.task(name="discovery.scan")
def discovery_scan(job_id: str) -> dict:
    return asyncio.run(_discovery_scan(uuid.UUID(job_id)))


async def _discovery_scan(job_id: uuid.UUID) -> dict:
    async with AsyncSessionLocal() as session:
        job = await session.get(Job, job_id)
        if not job:
            return {"error": "job not found"}
        job.status = JobStatus.running
        await session.commit()

        params = job.parameters
        findings = await scan_targets(
            cidrs=params["cidrs"],
            schemes=params.get("schemes", ["https", "http"]),
            ports=params.get("ports", [443, 80]),
            concurrency=params.get("concurrency", 128),
            timeout_seconds=params.get("timeout_seconds", 3.0),
            verify_tls=not params.get("allow_insecure_tls", False),
        )

        created = 0
        updated = 0
        for finding in findings:
            service_root = finding["service_root"]
            hostname = service_root.get("HostName") or finding["address"]
            redfish_uuid = service_root.get("UUID")
            match_conditions = [
                Endpoint.hostname == hostname,
                Endpoint.address == finding["address"],
            ]
            if redfish_uuid:
                match_conditions.insert(0, Endpoint.redfish_uuid == redfish_uuid)
            existing = await session.scalar(
                select(Endpoint).where(
                    Endpoint.tenant_id == job.tenant_id,
                    or_(*match_conditions),
                )
            )
            if existing:
                endpoint = existing
                updated += 1
            else:
                endpoint = Endpoint(
                    tenant_id=job.tenant_id,
                    hostname=hostname,
                    address=finding["address"],
                    scheme=finding["scheme"],
                    port=finding["port"],
                    verify_tls=not params.get("allow_insecure_tls", False),
                )
                session.add(endpoint)
                created += 1
            endpoint.redfish_uuid = redfish_uuid
            endpoint.vendor = service_root.get("Vendor")
            endpoint.model = service_root.get("Product")
            endpoint.status = EndpointStatus.reachable
            endpoint.capabilities = finding["capabilities"]
            endpoint.inventory = {"service_root": service_root}
            endpoint.labels = {**(endpoint.labels or {}), **finding["labels"]}
            await session.flush()
            for group_id in params.get("assign_group_ids", []):
                membership = await session.get(
                    EndpointGroupMembership,
                    {
                        "endpoint_id": endpoint.id,
                        "group_id": uuid.UUID(str(group_id)),
                    },
                )
                if not membership:
                    session.add(
                        EndpointGroupMembership(
                            tenant_id=job.tenant_id,
                            endpoint_id=endpoint.id,
                            group_id=uuid.UUID(str(group_id)),
                        )
                    )

        job.status = JobStatus.succeeded
        job.progress = 100
        job.result = {"created": created, "updated": updated, "findings": len(findings)}
        await session.commit()
        return job.result
