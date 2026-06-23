from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Literal

from app.redfish.client import RedfishClientError, RedfishMethod, validate_redfish_uri


class RedfishOperationPlanningError(ValueError):
    pass


@dataclass(frozen=True)
class RedfishOperationRequest:
    method: RedfishMethod
    uri: str
    body: dict[str, Any] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)


_RESET_OPERATION_TYPES: dict[str, list[str]] = {
    "power_on": ["On"],
    "power_off": ["GracefulShutdown", "ForceOff"],
    "power_cycle": ["PowerCycle", "ForceRestart", "GracefulRestart"],
    "reset": ["ForceRestart", "GracefulRestart", "PowerCycle"],
}

_OPERATION_RESOURCE_SCHEMAS: dict[str, set[str]] = {
    "power_on": {"ComputerSystem"},
    "power_off": {"ComputerSystem"},
    "power_cycle": {"ComputerSystem"},
    "reset": {"ComputerSystem"},
    "boot_override": {"ComputerSystem"},
    "bios_settings": {"ComputerSystem"},
    "virtual_media_attach": {"VirtualMedia"},
    "virtual_media_detach": {"VirtualMedia"},
}


def resource_schema_names_for_operation(operation: str) -> set[str]:
    if operation not in _OPERATION_RESOURCE_SCHEMAS:
        raise RedfishOperationPlanningError(f"unsupported operation: {operation}")
    return set(_OPERATION_RESOURCE_SCHEMAS[operation])


def operation_target_plan(
    endpoint_requests: list[tuple[str, list[RedfishOperationRequest]]],
) -> list[dict[str, Any]]:
    return [
        {
            "endpoint_id": endpoint_id,
            "requests": [
                {
                    "method": request.method,
                    "uri": request.uri,
                    "body_hash": _stable_hash(request.body),
                    "headers_hash": _stable_hash(request.headers),
                }
                for request in requests
            ],
        }
        for endpoint_id, requests in sorted(endpoint_requests, key=lambda item: item[0])
    ]


def build_operation_requests(
    *,
    operation: str,
    parameters: dict[str, Any],
    resources: dict[str, dict[str, Any]],
) -> list[RedfishOperationRequest]:
    if operation in _RESET_OPERATION_TYPES:
        return _build_reset_requests(operation=operation, parameters=parameters, resources=resources)
    if operation == "boot_override":
        return _build_boot_override_requests(parameters=parameters, resources=resources)
    if operation == "bios_settings":
        return _build_bios_settings_requests(parameters=parameters, resources=resources)
    if operation == "virtual_media_attach":
        return _build_virtual_media_attach_requests(parameters=parameters, resources=resources)
    if operation == "virtual_media_detach":
        return _build_virtual_media_detach_requests(resources=resources)
    raise RedfishOperationPlanningError(f"unsupported operation: {operation}")


def _build_reset_requests(
    *,
    operation: str,
    parameters: dict[str, Any],
    resources: dict[str, dict[str, Any]],
) -> list[RedfishOperationRequest]:
    requests: list[RedfishOperationRequest] = []
    for _uri, payload in _member_resources(resources, "ComputerSystem"):
        action = _action(payload, "#ComputerSystem.Reset")
        target = action.get("target")
        if not isinstance(target, str):
            continue
        target = _safe_redfish_uri(target)
        reset_type = _select_reset_type(
            operation=operation,
            requested=parameters.get("reset_type"),
            allowed=action.get("ResetType@Redfish.AllowableValues"),
        )
        requests.append(RedfishOperationRequest(method="POST", uri=target, body={"ResetType": reset_type}))
    if not requests:
        raise RedfishOperationPlanningError("no ComputerSystem.Reset action discovered")
    return requests


def _build_boot_override_requests(
    *,
    parameters: dict[str, Any],
    resources: dict[str, dict[str, Any]],
) -> list[RedfishOperationRequest]:
    target = parameters.get("target") or parameters.get("boot_source")
    if not isinstance(target, str) or not target.strip():
        raise RedfishOperationPlanningError("boot_override requires parameters.target")
    enabled = str(parameters.get("enabled") or "Once")
    boot: dict[str, Any] = {
        "BootSourceOverrideTarget": target,
        "BootSourceOverrideEnabled": enabled,
    }
    mode = parameters.get("mode")
    if isinstance(mode, str) and mode:
        boot["BootSourceOverrideMode"] = mode

    requests = [
        RedfishOperationRequest(method="PATCH", uri=uri, body={"Boot": boot})
        for uri, _payload in _member_resources(resources, "ComputerSystem")
    ]
    if not requests:
        raise RedfishOperationPlanningError("no ComputerSystem resource discovered for boot override")
    return requests


def _build_bios_settings_requests(
    *,
    parameters: dict[str, Any],
    resources: dict[str, dict[str, Any]],
) -> list[RedfishOperationRequest]:
    attributes = parameters.get("attributes")
    if not isinstance(attributes, dict) or not attributes:
        raise RedfishOperationPlanningError("bios_settings requires non-empty parameters.attributes")

    requests: list[RedfishOperationRequest] = []
    for _uri, payload in _member_resources(resources, "ComputerSystem"):
        bios_uri = ((payload.get("Bios") or {}).get("@odata.id") if isinstance(payload.get("Bios"), dict) else None)
        if isinstance(bios_uri, str):
            bios_uri = _safe_redfish_uri(bios_uri)
            requests.append(
                RedfishOperationRequest(
                    method="PATCH",
                    uri=_safe_redfish_uri(f"{bios_uri.rstrip('/')}/Settings"),
                    body={"Attributes": attributes},
                )
            )
    if not requests:
        raise RedfishOperationPlanningError("no BIOS settings target discovered")
    return requests


def _build_virtual_media_attach_requests(
    *,
    parameters: dict[str, Any],
    resources: dict[str, dict[str, Any]],
) -> list[RedfishOperationRequest]:
    image = parameters.get("image")
    if not isinstance(image, str) or not image.strip():
        raise RedfishOperationPlanningError("virtual_media_attach requires parameters.image")
    body = {
        "Image": image,
        "Inserted": bool(parameters.get("inserted", True)),
        "WriteProtected": bool(parameters.get("write_protected", True)),
    }
    return _virtual_media_action_requests(resources, "#VirtualMedia.InsertMedia", body)


def _build_virtual_media_detach_requests(
    *,
    resources: dict[str, dict[str, Any]],
) -> list[RedfishOperationRequest]:
    return _virtual_media_action_requests(resources, "#VirtualMedia.EjectMedia", {})


def _virtual_media_action_requests(
    resources: dict[str, dict[str, Any]],
    action_name: str,
    body: dict[str, Any],
) -> list[RedfishOperationRequest]:
    requests: list[RedfishOperationRequest] = []
    for _uri, payload in _member_resources(resources, "VirtualMedia"):
        target = _action(payload, action_name).get("target")
        if isinstance(target, str):
            requests.append(RedfishOperationRequest(method="POST", uri=_safe_redfish_uri(target), body=body))
    if not requests:
        raise RedfishOperationPlanningError(f"no {action_name} action discovered")
    return requests


def _member_resources(
    resources: dict[str, dict[str, Any]],
    schema_name: Literal["ComputerSystem", "VirtualMedia"],
) -> list[tuple[str, dict[str, Any]]]:
    return [
        (uri, payload)
        for uri, payload in resources.items()
        if _is_schema_member(uri, payload, schema_name)
    ]


def _is_schema_member(uri: str, payload: dict[str, Any], schema_name: str) -> bool:
    odata_type = str(payload.get("@odata.type") or "")
    if schema_name not in odata_type:
        return False
    if "Members" in payload and str(uri).rstrip("/").endswith(f"/{schema_name}s"):
        return False
    return True


def _action(payload: dict[str, Any], action_name: str) -> dict[str, Any]:
    action = (payload.get("Actions") or {}).get(action_name)
    return action if isinstance(action, dict) else {}


def _safe_redfish_uri(uri: str) -> str:
    try:
        return validate_redfish_uri(uri)
    except RedfishClientError as exc:
        raise RedfishOperationPlanningError(str(exc)) from exc


def _select_reset_type(
    *,
    operation: str,
    requested: Any,
    allowed: Any,
) -> str:
    candidates = [requested] if isinstance(requested, str) and requested else []
    candidates.extend(_RESET_OPERATION_TYPES[operation])
    allowed_values = set(allowed) if isinstance(allowed, list) else set()
    for candidate in candidates:
        if not allowed_values or candidate in allowed_values:
            return str(candidate)
    raise RedfishOperationPlanningError(
        f"discovered ComputerSystem.Reset action does not allow {operation}"
    )


def _stable_hash(value: Any) -> str:
    payload = json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
