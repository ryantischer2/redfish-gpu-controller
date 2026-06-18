import asyncio
import uuid

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.models import Endpoint, EndpointGroupMembership, Job, OperationConfirmationToken, ResourceNode
from app.models.domain import EndpointStatus, JobStatus
from app.redfish.client import DeterministicRedfishClient
from app.redfish.explorer import ExploreEndpointRequest, explore_redfish_graph
from app.services.credentials import resolve_credential_for_endpoint
from app.services.audit import record_audit
from app.services.inventory_persistence import persist_exploration_result
from app.services.operation_safety import evaluate_operation_safety, operation_safety_payload
from app.services.redfish_operations import build_operation_requests
from app.services.redfish import scan_targets
from app.workers.celery_app import celery_app


@celery_app.task(name="discovery.scan")
def discovery_scan(job_id: str) -> dict:
    return asyncio.run(_discovery_scan(uuid.UUID(job_id)))


@celery_app.task(name="redfish.operation")
def redfish_operation(job_id: str) -> dict:
    return asyncio.run(_redfish_operation(uuid.UUID(job_id)))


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


async def _redfish_operation(job_id: uuid.UUID) -> dict:
    async with AsyncSessionLocal() as session:
        job = await _claim_queued_operation_job(session, job_id)
        if not job:
            return {"skipped": "job not found or already claimed"}

        execution_results = []
        try:
            if not get_settings().redfish_operation_execution_enabled:
                raise RuntimeError("Redfish operation execution is disabled")

            params = job.parameters or {}
            operation = str(params["operation"])
            await _validate_executable_operation_job(session, job, operation, params)
            endpoint_ids = [uuid.UUID(str(endpoint_id)) for endpoint_id in params.get("endpoint_ids", [])]
            endpoint_result = await session.scalars(
                select(Endpoint).where(Endpoint.tenant_id == job.tenant_id, Endpoint.id.in_(endpoint_ids))
            )
            endpoints = list(endpoint_result)
            if {endpoint.id for endpoint in endpoints} != set(endpoint_ids):
                raise RuntimeError("one or more endpoints were not found in tenant")

            safety = evaluate_operation_safety(operation, endpoints)
            if not safety.allowed:
                raise RuntimeError(f"operation safety check failed: {operation_safety_payload(safety)}")

            execution_results = []
            for endpoint in endpoints:
                resources = await _resource_payloads_for_endpoint(session, job.tenant_id, endpoint.id)
                requests = build_operation_requests(
                    operation=operation,
                    parameters=params.get("parameters") or {},
                    resources=resources,
                )
                credential = await resolve_credential_for_endpoint(session, job.tenant_id, endpoint.id)
                client = DeterministicRedfishClient(
                    f"{endpoint.scheme}://{endpoint.address}:{endpoint.port}",
                    verify_tls=endpoint.verify_tls,
                    timeout_seconds=float(params.get("timeout_seconds", 10.0)),
                    auth=(credential.username, credential.password) if credential else None,
                    allow_writes=True,
                )
                endpoint_results = []
                for request in requests:
                    response = await client.request(
                        request.method,
                        request.uri,
                        json_body=request.body,
                        headers=request.headers or None,
                    )
                    endpoint_results.append(
                        {
                            "method": response.method,
                            "uri": response.uri,
                            "status_code": response.status_code,
                            "elapsed_ms": response.elapsed_ms,
                        }
                    )
                    await record_audit(
                        session,
                        tenant_id=job.tenant_id,
                        actor_user_id=job.created_by_user_id,
                        action="redfish.operation.request",
                        resource_type="endpoint",
                        resource_id=str(endpoint.id),
                        sensitivity="high_risk",
                        after={
                            "job_id": str(job.id),
                            "operation": operation,
                            "method": response.method,
                            "uri": response.uri,
                            "status_code": response.status_code,
                            "elapsed_ms": response.elapsed_ms,
                        },
                    )
                    await session.commit()
                    if response.status_code >= 400:
                        raise RuntimeError(
                            f"{endpoint.hostname} {request.method} {request.uri} returned {response.status_code}"
                        )
                execution_results.append(
                    {
                        "endpoint_id": str(endpoint.id),
                        "hostname": endpoint.hostname,
                        "requests": endpoint_results,
                    }
                )

            job.status = JobStatus.succeeded
            job.progress = 100
            job.result = {"operation": operation, "endpoints": execution_results}
            await record_audit(
                session,
                tenant_id=job.tenant_id,
                actor_user_id=job.created_by_user_id,
                action="redfish.operation.execute",
                resource_type="job",
                resource_id=str(job.id),
                sensitivity="high_risk",
                after=job.result,
            )
            await session.commit()
            return job.result
        except Exception as exc:
            await session.rollback()
            job.status = JobStatus.failed
            job.error = f"{exc.__class__.__name__}: {str(exc)[:500]}"
            await record_audit(
                session,
                tenant_id=job.tenant_id,
                actor_user_id=job.created_by_user_id,
                action="redfish.operation.execute",
                resource_type="job",
                resource_id=str(job.id),
                sensitivity="high_risk",
                after={"error": job.error, "partial_results": execution_results},
                result="failed",
            )
            await session.commit()
            return {"error": job.error}


async def _claim_queued_operation_job(session, job_id: uuid.UUID) -> Job | None:
    job = await session.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        await session.commit()
        return None
    if job.status != JobStatus.queued:
        await record_audit(
            session,
            tenant_id=job.tenant_id,
            actor_user_id=job.created_by_user_id,
            action="redfish.operation.duplicate_delivery",
            resource_type="job",
            resource_id=str(job.id),
            sensitivity="high_risk",
            after={"status": job.status.value if hasattr(job.status, "value") else str(job.status)},
            result="skipped",
        )
        await session.commit()
        return None
    job.status = JobStatus.running
    await session.commit()
    return job


async def _resource_payloads_for_endpoint(
    session,
    tenant_id: uuid.UUID,
    endpoint_id: uuid.UUID,
) -> dict[str, dict]:
    rows = await session.scalars(
        select(ResourceNode).where(ResourceNode.tenant_id == tenant_id, ResourceNode.endpoint_id == endpoint_id)
    )
    return {node.uri: node.raw_json for node in rows}


async def _validate_executable_operation_job(session, job: Job, operation: str, params: dict) -> None:
    expected_job_type = f"redfish.operation.{operation}"
    policy = params.get("policy") or {}
    confirmation = params.get("confirmation") or {}
    if job.job_type != expected_job_type:
        raise RuntimeError(f"refusing non-executable Redfish job type: {job.job_type}")
    if params.get("mode") != "execution-enabled":
        raise RuntimeError("refusing Redfish operation job without execution-enabled mode")
    if policy.get("execution_enabled") is not True or policy.get("advisory_only") is not False:
        raise RuntimeError("refusing Redfish operation job without execution policy approval")
    token_fingerprint = confirmation.get("token_fingerprint")
    if not isinstance(token_fingerprint, str) or not token_fingerprint:
        raise RuntimeError("refusing Redfish operation job without confirmation fingerprint")
    consumed_confirmation = await session.scalar(
        select(OperationConfirmationToken).where(
            OperationConfirmationToken.tenant_id == job.tenant_id,
            OperationConfirmationToken.consumed_by_job_id == job.id,
            OperationConfirmationToken.operation == operation,
            OperationConfirmationToken.token_fingerprint == token_fingerprint,
            OperationConfirmationToken.consumed_at.is_not(None),
        )
    )
    if consumed_confirmation is None:
        raise RuntimeError("refusing Redfish operation job without consumed confirmation record")
