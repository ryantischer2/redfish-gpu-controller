import uuid
import hmac
import json
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    _decode_bearer_claims,
    auth_context_dep,
    has_permission,
    require_permission,
    session_dep,
    tenant_id_dep,
)
from app.core.config import get_settings
from app.models import Endpoint, EventLog, Tenant
from app.services.audit import record_audit
from app.services.endpoint_scope import apply_endpoint_group_scope

router = APIRouter()


class EventLogRead(BaseModel):
    id: uuid.UUID
    endpoint_id: uuid.UUID | None
    event_type: str
    severity: str | None
    message: str
    origin: str | None
    created_at: datetime


@router.post("/events/redfish/{tenant_id}")
async def receive_redfish_event(
    tenant_id: uuid.UUID,
    request: Request,
    x_redfish_event_secret: str | None = Header(default=None),
    session: AsyncSession = Depends(session_dep),
) -> dict:
    settings = get_settings()
    expected_secret = settings.event_ingest_secret
    if not expected_secret and settings.environment == "production":
        raise HTTPException(status_code=503, detail="Redfish event ingestion secret is not configured")
    if expected_secret and (
        not x_redfish_event_secret or not hmac.compare_digest(x_redfish_event_secret, expected_secret)
    ):
        raise HTTPException(status_code=403, detail="invalid Redfish event secret")
    if await session.get(Tenant, tenant_id) is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    payload = await request.json()
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Redfish event payload must be a JSON object")
    event_payload = _redfish_event_payload(payload)
    event_type = _bounded_event_field(event_payload.get("EventType"), "redfish.event", max_length=160)
    severity = _bounded_optional_event_field(event_payload.get("Severity"), max_length=40)
    event = EventLog(
        tenant_id=tenant_id,
        event_type=event_type,
        severity=severity,
        endpoint_id=await _event_endpoint_id(session, tenant_id, event_payload),
        payload=event_payload,
    )
    session.add(event)
    await session.flush()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=None,
        action="event.redfish.receive",
        resource_type="event",
        resource_id=str(event.id),
        sensitivity="event",
        after={"event_type": event_type, "severity": severity},
    )
    await session.commit()
    return {"accepted": True, "event_id": event.id}


@router.get("/events", response_model=list[EventLogRead])
async def list_events(
    _permission: None = Depends(require_permission("events:read")),
    auth_context: AuthContext = Depends(auth_context_dep),
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[EventLogRead]:
    result = await session.scalars(
        _event_list_query(
            tenant_id=tenant_id,
            endpoint_group_ids=auth_context.endpoint_group_ids,
        )
        .order_by(EventLog.created_at.desc(), EventLog.id.desc())
        .limit(limit)
    )
    return [_event_response(event) for event in result]


@router.websocket("/ws/{tenant_id}")
async def websocket_updates(
    websocket: WebSocket,
    tenant_id: uuid.UUID,
    session: AsyncSession = Depends(session_dep),
) -> None:
    auth_context = await _authorize_event_websocket(websocket, tenant_id, session)
    if auth_context is None:
        return
    await websocket.accept()
    await websocket.send_json({"type": "connection.ready", "tenant_id": str(tenant_id)})
    await websocket.send_json(
        {
            "type": "events.snapshot",
            "events": [
                item.model_dump(mode="json")
                for item in await _recent_event_responses(
                    session,
                    tenant_id,
                    endpoint_group_ids=auth_context.endpoint_group_ids,
                    limit=25,
                )
            ],
        }
    )
    try:
        while True:
            message = await websocket.receive_text()
            if _is_websocket_ping(message):
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        return


async def _authorize_event_websocket(
    websocket: WebSocket,
    tenant_id: uuid.UUID,
    session: AsyncSession,
) -> AuthContext | None:
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008)
        return None
    try:
        token_tenant_id, actor_user_id = _websocket_claim_ids(token)
        if token_tenant_id != tenant_id:
            await websocket.close(code=1008)
            return None
        context = await auth_context_dep(
            authorization=f"Bearer {token}",
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            session=session,
        )
    except HTTPException:
        await websocket.close(code=1008)
        return None
    if context.tenant_id != tenant_id or not has_permission(context.permissions, "events:read"):
        await websocket.close(code=1008)
        return None
    return context


async def _recent_event_responses(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    endpoint_group_ids: frozenset[uuid.UUID] | None,
    limit: int,
) -> list[EventLogRead]:
    result = await session.scalars(
        _event_list_query(
            tenant_id=tenant_id,
            endpoint_group_ids=endpoint_group_ids,
        )
        .order_by(EventLog.created_at.desc(), EventLog.id.desc())
        .limit(limit)
    )
    return [_event_response(event) for event in result]


def _event_list_query(
    *,
    tenant_id: uuid.UUID,
    endpoint_group_ids: frozenset[uuid.UUID] | None,
):
    return apply_endpoint_group_scope(
        select(EventLog).where(EventLog.tenant_id == tenant_id),
        tenant_id=tenant_id,
        endpoint_id_column=EventLog.endpoint_id,
        endpoint_group_ids=endpoint_group_ids,
    )


def _websocket_claim_ids(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    claims = _decode_bearer_claims(f"Bearer {token}")
    try:
        return uuid.UUID(str(claims["tenant_id"])), uuid.UUID(str(claims["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="invalid websocket token claims") from exc


def _is_websocket_ping(message: str) -> bool:
    if message == "ping":
        return True
    try:
        payload = json.loads(message)
    except json.JSONDecodeError:
        return False
    return isinstance(payload, dict) and payload.get("type") == "ping"


def _event_response(event: EventLog) -> EventLogRead:
    return EventLogRead(
        id=event.id,
        endpoint_id=event.endpoint_id,
        event_type=event.event_type,
        severity=event.severity,
        message=_event_message(event.payload),
        origin=_event_origin(event.payload),
        created_at=event.created_at,
    )


def _redfish_event_payload(payload: dict) -> dict:
    events = payload.get("Events")
    if isinstance(events, list):
        for event in events:
            if isinstance(event, dict):
                return event
    return payload


async def _event_endpoint_id(session: AsyncSession, tenant_id: uuid.UUID, payload: dict) -> uuid.UUID | None:
    raw_endpoint_id = payload.get("EndpointId") or payload.get("endpoint_id")
    if not raw_endpoint_id:
        return None
    try:
        endpoint_id = uuid.UUID(str(raw_endpoint_id))
    except ValueError:
        return None
    endpoint = await session.scalar(
        select(Endpoint).where(Endpoint.tenant_id == tenant_id, Endpoint.id == endpoint_id)
    )
    return endpoint.id if endpoint else None


def _event_message(payload: dict) -> str:
    message = payload.get("Message") or payload.get("message") or payload.get("EventType") or "Redfish event"
    return str(message)[:500]


def _event_origin(payload: dict) -> str | None:
    origin = payload.get("OriginOfCondition") or payload.get("origin") or payload.get("Origin")
    if origin is None:
        return None
    return str(origin)[:500]


def _bounded_event_field(value: object, default: str, *, max_length: int) -> str:
    if value is None:
        return default
    text = str(value).strip()
    return (text or default)[:max_length]


def _bounded_optional_event_field(value: object, *, max_length: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:max_length] if text else None
