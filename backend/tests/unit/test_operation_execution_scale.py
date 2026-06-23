import asyncio
import uuid

from app.services.operation_resources import resource_payloads_for_operation
from app.services.redfish_operations import (
    RedfishOperationRequest,
    operation_target_plan,
    resource_schema_names_for_operation,
)
from app.workers import tasks
from app.workers.tasks import (
    PreparedOperationEndpoint,
    _execute_prepared_operation_endpoints,
    _operation_execution_results_payload,
)


class FakeResourceNode:
    def __init__(self, uri: str, raw_json: dict) -> None:
        self.uri = uri
        self.raw_json = raw_json


class FakeResourceSession:
    def __init__(self) -> None:
        self.statement = None

    async def scalars(self, statement):
        self.statement = statement
        return [
            FakeResourceNode(
                "/redfish/v1/Systems/1",
                {"@odata.type": "#ComputerSystem.v1_20_0.ComputerSystem"},
            )
        ]


def test_operation_resource_schema_mapping_is_operation_specific() -> None:
    assert resource_schema_names_for_operation("reset") == {"ComputerSystem"}
    assert resource_schema_names_for_operation("virtual_media_attach") == {"VirtualMedia"}


def test_operation_resource_query_filters_to_required_schema() -> None:
    session = FakeResourceSession()

    payloads = asyncio.run(
        resource_payloads_for_operation(
            session,
            tenant_id=uuid.uuid4(),
            endpoint_id=uuid.uuid4(),
            operation="reset",
        )
    )

    compiled = session.statement.compile()
    assert compiled.params["schema_name_1"] == ["ComputerSystem"]
    assert list(payloads) == ["/redfish/v1/Systems/1"]


def test_operation_target_plan_hashes_request_bodies_without_storing_payloads() -> None:
    plan = operation_target_plan(
        [
            (
                "endpoint-b",
                [
                    RedfishOperationRequest(
                        method="PATCH",
                        uri="/redfish/v1/Systems/1",
                        body={"Boot": {"BootSourceOverrideTarget": "Pxe"}},
                    )
                ],
            ),
            (
                "endpoint-a",
                [
                    RedfishOperationRequest(
                        method="POST",
                        uri="/redfish/v1/Systems/1/Actions/ComputerSystem.Reset",
                        body={"ResetType": "ForceRestart"},
                    )
                ],
            ),
        ]
    )

    assert [entry["endpoint_id"] for entry in plan] == ["endpoint-a", "endpoint-b"]
    assert plan[0]["requests"][0]["method"] == "POST"
    assert "ResetType" not in plan[0]["requests"][0]
    assert len(plan[0]["requests"][0]["body_hash"]) == 64


def test_prepared_operation_executor_honors_concurrency_limit(monkeypatch) -> None:
    active = 0
    peak = 0

    class FakeResponse:
        method = "POST"
        uri = "/redfish/v1/Systems/1/Actions/ComputerSystem.Reset"
        status_code = 200
        elapsed_ms = 1.0

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        async def request(self, *args, **kwargs):
            nonlocal active, peak
            del args, kwargs
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            return FakeResponse()

    monkeypatch.setattr(tasks, "DeterministicRedfishClient", FakeClient)
    endpoints = [
        PreparedOperationEndpoint(
            endpoint_id=uuid.uuid4(),
            hostname=f"bmc-{index}",
            base_url=f"https://10.0.0.{index}:443",
            verify_tls=True,
            timeout_seconds=1.0,
            auth=None,
            requests=[
                RedfishOperationRequest(
                    method="POST",
                    uri="/redfish/v1/Systems/1/Actions/ComputerSystem.Reset",
                    body={"ResetType": "ForceRestart"},
                )
            ],
        )
        for index in range(6)
    ]

    results = asyncio.run(_execute_prepared_operation_endpoints(endpoints, concurrency=2))

    assert peak == 2
    assert len(results) == 6
    assert results[0].hostname == "bmc-0"
    assert results[0].requests[0].status_code == 200
    payload = _operation_execution_results_payload(results)
    assert payload[0]["endpoint_id"] == str(endpoints[0].endpoint_id)
    assert payload[0]["requests"][0]["uri"] == "/redfish/v1/Systems/1/Actions/ComputerSystem.Reset"
