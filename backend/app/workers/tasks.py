import asyncio
import uuid

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.models import Endpoint, EndpointGroupMembership, Job
from app.models.domain import EndpointStatus, JobStatus
from app.redfish.client import DeterministicRedfishClient
from app.redfish.explorer import ExploreEndpointRequest, explore_redfish_graph
from app.services.credentials import resolve_credential_for_endpoint
from app.services.inventory_persistence import persist_exploration_result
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

        try:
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
            graph_errors = 0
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

                if get_settings().explorer_enabled:
                    try:
                        await _persist_endpoint_exploration(session, job.tenant_id, endpoint, params)
                    except Exception as exc:
                        graph_errors += 1
                        endpoint.inventory = {
                            **(endpoint.inventory or {}),
                            "graph_error": exc.__class__.__name__,
                        }

            job.status = JobStatus.succeeded
            job.progress = 100
            job.result = {
                "created": created,
                "updated": updated,
                "findings": len(findings),
                "graph_errors": graph_errors,
            }
            await session.commit()
            return job.result
        except Exception as exc:
            await session.rollback()
            job.status = JobStatus.failed
            job.error = f"{exc.__class__.__name__}: {str(exc)[:500]}"
            await session.commit()
            return {"error": job.error}


async def _persist_endpoint_exploration(session, tenant_id: uuid.UUID, endpoint: Endpoint, params: dict) -> None:
    credential = await resolve_credential_for_endpoint(session, tenant_id, endpoint.id)
    client = DeterministicRedfishClient(
        f"{endpoint.scheme}://{endpoint.address}:{endpoint.port}",
        verify_tls=endpoint.verify_tls,
        timeout_seconds=params.get("timeout_seconds", 3.0),
        auth=(credential.username, credential.password) if credential else None,
    )
    result = await explore_redfish_graph(
        client,
        ExploreEndpointRequest(
            device_id=str(endpoint.id),
            mode="light",
            max_depth=get_settings().explorer_max_depth,
            max_resources=get_settings().explorer_max_resources,
        ),
    )
    await persist_exploration_result(session, tenant_id=tenant_id, endpoint=endpoint, result=result)
