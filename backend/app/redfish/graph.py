import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Link:
    relation_name: str
    uri: str


def stable_hash(payload: Any) -> str:
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def iter_redfish_links(payload: Any, prefix: str = "") -> Iterable[Link]:
    if isinstance(payload, dict):
        odata_id = payload.get("@odata.id")
        if isinstance(odata_id, str) and odata_id.startswith("/redfish/v1/"):
            yield Link(prefix.rstrip(".") or "@odata.id", odata_id)
        for key, value in payload.items():
            relation = f"{prefix}.{key}" if prefix else key
            if key == "Actions":
                continue
            yield from iter_redfish_links(value, relation)
    elif isinstance(payload, list):
        for index, item in enumerate(payload):
            yield from iter_redfish_links(item, f"{prefix}[{index}]")


def summarize_types(resources: dict[str, dict]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for payload in resources.values():
        odata_type = str(payload.get("@odata.type", "unknown"))
        schema = odata_type.split(".")[0].lstrip("#") or "unknown"
        summary[schema] = summary.get(schema, 0) + 1
    return summary


def collect_action_names(resources: dict[str, dict]) -> list[str]:
    actions: set[str] = set()
    for uri, payload in resources.items():
        raw_actions = payload.get("Actions")
        if isinstance(raw_actions, dict):
            for action_name in raw_actions:
                actions.add(f"{uri}#{action_name}")
    return sorted(actions)

