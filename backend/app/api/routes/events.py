import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import session_dep
from app.core.config import get_settings
from app.models import EventLog
from app.services.audit import record_audit

router = APIRouter()


@router.post("/events/redfish/{tenant_id}")
async def receive_redfish_event(
    tenant_id: uuid.UUID,
    request: Request,
    x_redfish_event_secret: str | None = Header(default=None),
    session: AsyncSession = Depends(session_dep),
) -> dict:
    expected_secret = get_settings().event_ingest_secret
    if expected_secret and x_redfish_event_secret != expected_secret:
        raise HTTPException(status_code=403, detail="invalid Redfish event secret")
    payload = await request.json()
    event = EventLog(
        tenant_id=tenant_id,
        event_type=payload.get("EventType", "redfish.event"),
        severity=payload.get("Severity"),
        payload=payload,
    )
    session.add(event)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=None,
        action="event.redfish.receive",
        resource_type="event",
        resource_id=str(event.id),
        sensitivity="event",
        after={"event_type": event.event_type, "severity": event.severity},
    )
    await session.commit()
    return {"accepted": True}


@router.websocket("/ws/{tenant_id}")
async def websocket_updates(websocket: WebSocket, tenant_id: uuid.UUID) -> None:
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
