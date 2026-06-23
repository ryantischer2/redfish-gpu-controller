import uuid
import hmac
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission, session_dep, tenant_id_dep
from app.core.config import get_settings
from app.models import Endpoint, EventLog, Tenant
from app.services.audit import record_audit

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
    tenant_id: uuid.UUID = Depends(tenant_id_dep),
    session: AsyncSession = Depends(session_dep),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[EventLogRead]:
    result = await session.scalars(
        select(EventLog)
        .where(EventLog.tenant_id == tenant_id)
        .order_by(EventLog.created_at.desc(), EventLog.id.desc())
        .limit(limit)
    )
    return [_event_response(event) for event in result]


@router.websocket("/ws/{tenant_id}")
async def websocket_updates(websocket: WebSocket, tenant_id: uuid.UUID) -> None:
    settings = get_settings()
    token = websocket.query_params.get("token")
    if settings.event_ingest_secret:
        if not token or not hmac.compare_digest(token, settings.event_ingest_secret):
            await websocket.close(code=1008)
            return
    elif settings.environment == "production":
        await websocket.close(code=1008)
        return
    await websocket.accept()
    await websocket.send_json(
        {
            "type": "connection.ready",
            "tenant_id": str(tenant_id),
            "message": "WebSocket channel ready; Redis fanout wiring is a worker milestone.",
        }
    )
    try:
        while True:
            message = await websocket.receive_text()
            await websocket.send_json({"type": "echo", "payload": message})
    except WebSocketDisconnect:
        return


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
