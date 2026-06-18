from collections import deque
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from app.redfish.client import DeterministicRedfishClient
from app.redfish.graph import Link, collect_action_names, iter_redfish_links, stable_hash, summarize_types


class ExploreEndpointRequest(BaseModel):
    device_id: str
    mode: Literal["light", "full", "post_update"] = "light"
    max_depth: int = Field(default=8, ge=1, le=32)
    max_resources: int = Field(default=2000, ge=1, le=20000)
    read_oem_sections: bool = True
    include_raw_payloads: bool = True


@dataclass
class ExploredResource:
    uri: str
    payload: dict
    etag: str | None
    payload_hash: str


@dataclass
class ExplorationResult:
    resources: dict[str, ExploredResource]
    edges: list[tuple[str, Link]]
    action_names: list[str]
    schema_type_summary: dict[str, int]
    fingerprint: str


DENIED_URI_PARTS = ("/Actions/", "/SessionService/Sessions")


async def explore_redfish_graph(
    client: DeterministicRedfishClient,
    request: ExploreEndpointRequest,
) -> ExplorationResult:
    queue: deque[tuple[str, int]] = deque([("/redfish/v1/", 0)])
    seen: set[str] = set()
    resources: dict[str, ExploredResource] = {}
    edges: list[tuple[str, Link]] = []

    while queue and len(resources) < request.max_resources:
        uri, depth = queue.popleft()
        if uri in seen or depth > request.max_depth or _is_denied(uri):
            continue
        seen.add(uri)
        response = await client.get(uri)
        if response.status_code >= 400 or not isinstance(response.json_body, dict):
            continue
        payload = response.json_body
        if not request.read_oem_sections:
            payload = {key: value for key, value in payload.items() if key != "Oem"}
        resources[uri] = ExploredResource(
            uri=uri,
            payload=payload,
            etag=response.etag,
            payload_hash=stable_hash(payload),
        )
        if depth == request.max_depth:
            continue
        for link in iter_redfish_links(payload):
            if link.uri != uri:
                edges.append((uri, link))
                if link.uri not in seen and not _is_denied(link.uri):
                    queue.append((link.uri, depth + 1))

    raw_payloads = {uri: resource.payload for uri, resource in resources.items()}
    action_names = collect_action_names(raw_payloads)
    schema_type_summary = summarize_types(raw_payloads)
    fingerprint = stable_hash(
        {
            "uris": sorted(resources),
            "actions": action_names,
            "schemas": schema_type_summary,
        }
    )
    return ExplorationResult(resources, edges, action_names, schema_type_summary, fingerprint)


def _is_denied(uri: str) -> bool:
    return any(part in uri for part in DENIED_URI_PARTS)

