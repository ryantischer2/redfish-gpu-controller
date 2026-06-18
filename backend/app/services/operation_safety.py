import uuid
from dataclasses import dataclass

from app.models import Endpoint


OPERATION_CAPABILITY_REQUIREMENTS: dict[str, set[str]] = {
    "power_on": {"systems"},
    "power_off": {"systems"},
    "power_cycle": {"systems"},
    "reset": {"systems"},
    "boot_override": {"systems"},
    "bios_settings": {"systems"},
    "virtual_media_attach": {"managers"},
    "virtual_media_detach": {"managers"},
}


@dataclass(frozen=True)
class OperationSafetyDecision:
    allowed: bool
    blocked: dict[uuid.UUID, list[str]]
    required_capabilities: list[str]


def evaluate_operation_safety(operation: str, endpoints: list[Endpoint]) -> OperationSafetyDecision:
    required = sorted(OPERATION_CAPABILITY_REQUIREMENTS.get(operation, set()))
    blocked: dict[uuid.UUID, list[str]] = {}
    for endpoint in endpoints:
        missing = [
            capability
            for capability in required
            if not bool((endpoint.capabilities or {}).get(capability))
        ]
        if missing:
            blocked[endpoint.id] = missing
    return OperationSafetyDecision(
        allowed=not blocked,
        blocked=blocked,
        required_capabilities=required,
    )


def operation_safety_payload(decision: OperationSafetyDecision) -> dict:
    return {
        "allowed": decision.allowed,
        "required_capabilities": decision.required_capabilities,
        "blocked": {str(endpoint_id): missing for endpoint_id, missing in decision.blocked.items()},
    }
