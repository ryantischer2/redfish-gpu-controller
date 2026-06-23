import asyncio
import uuid
from dataclasses import dataclass

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.db.session import AsyncSessionLocal
from app.models import Endpoint, EndpointGroupMembership, Job, OperationConfirmationToken
from app.models.domain import EndpointStatus, JobStatus
from app.redfish.client import DeterministicRedfishClient, HttpxVerify
from app.redfish.explorer import ExploreEndpointRequest, explore_redfish_graph
from app.schemas.jobs import MAX_OPERATION_ENDPOINTS
from app.services.credentials import resolve_credential_for_endpoint
from app.services.audit import record_audit
from app.services.inventory_persistence import persist_exploration_result
from app.services.operation_parameters import execution_operation_parameters
from app.services.operation_resources import resource_payloads_for_operation
from app.services.operation_safety import evaluate_operation_safety, operation_safety_payload
from app.services.redfish import redfish_base_url, scan_targets
from app.services.redfish_operations import RedfishOperationRequest, build_operation_requests, operation_target_plan
from app.services.trust import resolve_trust_for_endpoint, resolve_trust_for_groups
from app.workers.celery_app import celery_app

MAX_OPERATION_REQUESTS_PER_ENDPOINT = 8
MAX_OPERATION_TOTAL_REQUESTS = MAX_OPERATION_ENDPOINTS * MAX_OPERATION_REQUESTS_PER_ENDPOINT
_task_loop: asyncio.AbstractEventLoop | None = None


@dataclass(frozen=True)
class PreparedOperationEndpoint:
    endpoint_id: uuid.UUID
    hostname: str
    base_url: str
    verify_tls: HttpxVerify
    timeout_seconds: float
    auth: tuple[str, str] | None
    requests: list[RedfishOperationRequest]


@dataclass(frozen=True)
class OperationRequestExecutionResult:
    method: str
    uri: str
    status_code: int
    elapsed_ms: int

    def as_dict(self) -> dict:
        return {
            "method": self.method,
            "uri": self.uri,
            "status_code": self.status_code,
            "elapsed_ms": self.elapsed_ms,
        }


@dataclass(frozen=True)
class OperationEndpointExecutionResult:
    endpoint_id: uuid.UUID
    hostname: str
    requests: list[OperationRequestExecutionResult]

    def as_dict(self) -> dict:
        return {
            "endpoint_id": str(self.endpoint_id),
            "hostname": self.hostname,
            "requests": [request.as_dict() for request in self.requests],
        }


@celery_app.task(name="discovery.scan")
def discovery_scan(job_id: str) -> dict:
    return _run_async_task(_discovery_scan(uuid.UUID(job_id)))


@celery_app.task(name="redfish.operation")
def redfish_operation(job_id: str) -> dict:
    return _run_async_task(_redfish_operation(uuid.UUID(job_id)))


def _run_async_task(coro):
    global _task_loop
    if _task_loop is None or _task_loop.is_closed():
        _task_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_task_loop)
    return _task_loop.run_until_complete(coro)


async def _discovery_scan(job_id: uuid.UUID) -> dict:
    async with AsyncSessionLocal() as session:
        job = await session.get(Job, job_id)
        if not job:
            return {"error": "job not found"}
        job.status = JobStatus.running
        await session.commit()

        try:
            params = job.parameters
            assigned_group_ids = [uuid.UUID(str(group_id)) for group_id in params.get("assign_group_ids", [])]
            effective_trust = await resolve_trust_for_groups(
                session,
                job.tenant_id,
                assigned_group_ids,
                allow_insecure_override=params.get("allow_insecure_tls", False),
            )
            findings = await scan_targets(
                cidrs=params["cidrs"],
                schemes=params.get("schemes", ["https", "http"]),
                ports=params.get("ports", [443, 80]),
                concurrency=params.get("concurrency", 128),
                timeout_seconds=params.get("timeout_seconds", 3.0),
                verify=effective_trust.verify,
                addresses=params.get("addresses", []),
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
                        verify_tls=effective_trust.verify_tls,
                    )
                    session.add(endpoint)
                    created += 1
                _apply_discovery_connection(endpoint, finding, verify_tls=effective_trust.verify_tls)
                endpoint.redfish_uuid = redfish_uuid
                endpoint.vendor = service_root.get("Vendor")
                endpoint.model = service_root.get("Product")
                endpoint.status = EndpointStatus.reachable
                endpoint.capabilities = finding["capabilities"]
                endpoint.inventory = {"service_root": service_root}
                endpoint.labels = {**(endpoint.labels or {}), **finding["labels"]}
                await session.flush()
                for group_id in assigned_group_ids:
                    membership = await session.get(
                        EndpointGroupMembership,
                        {
                            "endpoint_id": endpoint.id,
                            "group_id": group_id,
                        },
                    )
                    if not membership:
                        session.add(
                            EndpointGroupMembership(
                                tenant_id=job.tenant_id,
                                endpoint_id=endpoint.id,
                                group_id=group_id,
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
    effective_trust = await resolve_trust_for_endpoint(session, tenant_id, endpoint.id)
    client = DeterministicRedfishClient(
        redfish_base_url(endpoint.scheme, endpoint.address, endpoint.port),
        verify_tls=effective_trust.verify,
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


def _apply_discovery_connection(endpoint: Endpoint, finding: dict, *, verify_tls: bool) -> None:
    endpoint.address = finding["address"]
    endpoint.scheme = finding["scheme"]
    endpoint.port = finding["port"]
    endpoint.verify_tls = verify_tls


async def _redfish_operation(job_id: uuid.UUID) -> dict:
    async with AsyncSessionLocal() as session:
        job = await _claim_queued_operation_job(session, job_id)
        if not job:
            return {"skipped": "job not found or already claimed"}

        execution_results: list[OperationEndpointExecutionResult] = []
        try:
            if not get_settings().redfish_operation_execution_enabled:
                raise RuntimeError("Redfish operation execution is disabled")

            params = job.parameters or {}
            operation = str(params["operation"])
            operation_parameters = execution_operation_parameters(params)
            confirmation_record = await _validate_executable_operation_job(session, job, operation, params)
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

            prepared_endpoints = []
            for endpoint in endpoints:
                resources = await resource_payloads_for_operation(
                    session,
                    tenant_id=job.tenant_id,
                    endpoint_id=endpoint.id,
                    operation=operation,
                )
                requests = build_operation_requests(
                    operation=operation,
                    parameters=operation_parameters,
                    resources=resources,
                )
                if len(requests) > MAX_OPERATION_REQUESTS_PER_ENDPOINT:
                    raise RuntimeError(
                        f"{endpoint.hostname} produced {len(requests)} Redfish requests, "
                        f"limit is {MAX_OPERATION_REQUESTS_PER_ENDPOINT}"
                    )
                credential = await resolve_credential_for_endpoint(session, job.tenant_id, endpoint.id)
                effective_trust = await resolve_trust_for_endpoint(session, job.tenant_id, endpoint.id)
                prepared_endpoints.append(
                    PreparedOperationEndpoint(
                        endpoint_id=endpoint.id,
                        hostname=endpoint.hostname,
                        base_url=redfish_base_url(endpoint.scheme, endpoint.address, endpoint.port),
                        verify_tls=effective_trust.verify,
                        timeout_seconds=float(params.get("timeout_seconds", 10.0)),
                        auth=(credential.username, credential.password) if credential else None,
                        requests=requests,
                    )
                )

            total_requests = sum(len(prepared.requests) for prepared in prepared_endpoints)
            if total_requests > MAX_OPERATION_TOTAL_REQUESTS:
                raise RuntimeError(
                    f"operation produced {total_requests} Redfish requests, limit is {MAX_OPERATION_TOTAL_REQUESTS}"
                )
            current_target_plan = operation_target_plan(
                [(str(prepared.endpoint_id), prepared.requests) for prepared in prepared_endpoints]
            )
            if params.get("operation_targets") != confirmation_record.operation_targets:
                raise RuntimeError("refusing Redfish operation job with mismatched preview targets")
            if current_target_plan != confirmation_record.operation_targets:
                raise RuntimeError("refusing Redfish operation job because preview targets changed")

            execution_results = await _execute_prepared_operation_endpoints(
                prepared_endpoints,
                concurrency=get_settings().redfish_operation_concurrency,
            )

            failed_requests = []
            for endpoint_result in execution_results:
                for request_result in endpoint_result.requests:
                    await record_audit(
                        session,
                        tenant_id=job.tenant_id,
                        actor_user_id=job.created_by_user_id,
                        action="redfish.operation.request",
                        resource_type="endpoint",
                        resource_id=str(endpoint_result.endpoint_id),
                        sensitivity="high_risk",
                        after={
                            "job_id": str(job.id),
                            "operation": operation,
                            "method": request_result.method,
                            "uri": request_result.uri,
                            "status_code": request_result.status_code,
                            "elapsed_ms": request_result.elapsed_ms,
                        },
                        result="failed" if request_result.status_code >= 400 else "succeeded",
                    )
                    if request_result.status_code >= 400:
                        failed_requests.append(
                            f"{endpoint_result.hostname} {request_result.method} "
                            f"{request_result.uri} returned {request_result.status_code}"
                        )
            await session.commit()

            if failed_requests:
                raise RuntimeError("; ".join(failed_requests[:5]))

            job.status = JobStatus.succeeded
            job.progress = 100
            job.result = {"operation": operation, "endpoints": _operation_execution_results_payload(execution_results)}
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
                after={
                    "error": job.error,
                    "partial_results": _operation_execution_results_payload(execution_results),
                },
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


async def _validate_executable_operation_job(
    session, job: Job, operation: str, params: dict
) -> OperationConfirmationToken:
    expected_job_type = f"redfish.operation.{operation}"
    policy = params.get("policy") or {}
    confirmation = params.get("confirmation") or {}
    if job.job_type != expected_job_type:
        raise RuntimeError(f"refusing non-executable Redfish job type: {job.job_type}")
    if params.get("mode") != "execution-enabled":
        raise RuntimeError("refusing Redfish operation job without execution-enabled mode")
    if policy.get("execution_enabled") is not True or policy.get("advisory_only") is not False:
        raise RuntimeError("refusing Redfish operation job without execution policy approval")
    endpoint_ids = params.get("endpoint_ids")
    if not isinstance(endpoint_ids, list) or not endpoint_ids:
        raise RuntimeError("refusing Redfish operation job without endpoints")
    if len(endpoint_ids) > MAX_OPERATION_ENDPOINTS:
        raise RuntimeError(
            f"refusing Redfish operation job with {len(endpoint_ids)} endpoints; "
            f"limit is {MAX_OPERATION_ENDPOINTS}"
        )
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
    return consumed_confirmation


async def _execute_prepared_operation_endpoints(
    endpoints: list[PreparedOperationEndpoint],
    *,
    concurrency: int,
) -> list[OperationEndpointExecutionResult]:
    limit = max(1, min(concurrency, 32))
    semaphore = asyncio.Semaphore(limit)

    async def execute_endpoint(endpoint: PreparedOperationEndpoint) -> OperationEndpointExecutionResult:
        async with semaphore:
            client = DeterministicRedfishClient(
                endpoint.base_url,
                verify_tls=endpoint.verify_tls,
                timeout_seconds=endpoint.timeout_seconds,
                auth=endpoint.auth,
                allow_writes=True,
            )
            endpoint_results: list[OperationRequestExecutionResult] = []
            for request in endpoint.requests:
                response = await client.request(
                    request.method,
                    request.uri,
                    json_body=request.body,
                    headers=request.headers or None,
                )
                endpoint_results.append(
                    OperationRequestExecutionResult(
                        method=response.method,
                        uri=response.uri,
                        status_code=response.status_code,
                        elapsed_ms=response.elapsed_ms,
                    )
                )
            return OperationEndpointExecutionResult(
                endpoint_id=endpoint.endpoint_id,
                hostname=endpoint.hostname,
                requests=endpoint_results,
            )

    return await asyncio.gather(*(execute_endpoint(endpoint) for endpoint in endpoints))


def _operation_execution_results_payload(results: list[OperationEndpointExecutionResult]) -> list[dict]:
    return [result.as_dict() for result in results]
