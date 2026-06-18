import uuid

from app.models import Endpoint
from app.services.operation_safety import evaluate_operation_safety, operation_safety_payload


def test_operation_safety_allows_when_required_capability_present() -> None:
    endpoint = Endpoint(id=uuid.uuid4(), capabilities={"systems": True})

    decision = evaluate_operation_safety("reset", [endpoint])

    assert decision.allowed is True
    assert decision.required_capabilities == ["systems"]


def test_operation_safety_blocks_missing_capability_with_endpoint_detail() -> None:
    endpoint = Endpoint(id=uuid.uuid4(), capabilities={"systems": True, "managers": False})

    decision = evaluate_operation_safety("virtual_media_attach", [endpoint])

    assert decision.allowed is False
    assert decision.blocked == {endpoint.id: ["managers"]}
    assert operation_safety_payload(decision)["blocked"] == {str(endpoint.id): ["managers"]}
