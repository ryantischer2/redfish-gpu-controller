import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy.dialects import postgresql
from starlette.websockets import WebSocketDisconnect

from app.api.deps import session_dep
from app.api.routes.events import (
    _event_endpoint_id,
    _event_list_query,
    _event_response,
    _redfish_event_payload,
    router as events_router,
)
from app.core.config import get_settings
from app.models import Endpoint, EventLog, Tenant, TenantMembership, User
from app.models.domain import TenantStatus


def test_event_response_summarizes_payload_without_dumping_raw_json() -> None:
    endpoint_id = uuid.uuid4()
    event = EventLog(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        event_type="ResourceUpdated",
        severity="Warning",
        payload={
            "EventType": "ResourceUpdated",
            "Severity": "Warning",
            "Message": "GPU tray firmware inventory changed",
            "OriginOfCondition": "/redfish/v1/Systems/system/Processors/GPU0",
            "SecretDiagnosticBlob": "do-not-return",
        },
        created_at=datetime(2026, 6, 23, tzinfo=UTC),
    )

    response = _event_response(event).model_dump()

    assert response["endpoint_id"] == endpoint_id
    assert response["event_type"] == "ResourceUpdated"
    assert response["severity"] == "Warning"
    assert response["message"] == "GPU tray firmware inventory changed"
    assert response["origin"] == "/redfish/v1/Systems/system/Processors/GPU0"
    assert "SecretDiagnosticBlob" not in response
    assert "do-not-return" not in str(response)


def test_wrapped_redfish_event_payload_uses_first_event_entry() -> None:
    endpoint_id = uuid.uuid4()
    payload = {
        "Name": "Event Destination",
        "Events": [
            {
                "EventType": "StatusChange",
                "Severity": "Critical",
                "Message": "GPU tray overheated",
                "OriginOfCondition": "/redfish/v1/Systems/system/Processors/GPU0",
                "EndpointId": str(endpoint_id),
            }
        ],
    }

    event_payload = _redfish_event_payload(payload)

    assert event_payload["EventType"] == "StatusChange"
    assert event_payload["Message"] == "GPU tray overheated"
    assert event_payload["EndpointId"] == str(endpoint_id)


def test_event_list_query_scopes_endpoint_bound_events_and_hides_unassigned_events() -> None:
    tenant_id = uuid.uuid4()
    group_id = uuid.uuid4()

    statement = _event_list_query(
        tenant_id=tenant_id,
        endpoint_group_ids=frozenset({group_id}),
    )
    rendered = str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )

    assert "event_logs.endpoint_id IS NULL" not in rendered
    assert "EXISTS" in rendered
    assert "endpoint_group_memberships" in rendered
    assert str(group_id) in rendered


def test_event_endpoint_id_requires_same_tenant_endpoint() -> None:
    tenant_id = uuid.uuid4()
    endpoint = Endpoint(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        hostname="bmc-01",
        address="10.0.0.1",
    )

    class FakeSession:
        def __init__(self, resolved_endpoint: Endpoint | None) -> None:
            self.resolved_endpoint = resolved_endpoint

        async def scalar(self, _query):
            return self.resolved_endpoint

    assert (
        asyncio.run(_event_endpoint_id(FakeSession(endpoint), tenant_id, {"EndpointId": str(endpoint.id)}))
        == endpoint.id
    )
    assert asyncio.run(_event_endpoint_id(FakeSession(None), tenant_id, {"EndpointId": str(uuid.uuid4())})) is None


def test_event_route_validates_limit_and_returns_tenant_events(monkeypatch) -> None:
    monkeypatch.setenv("DEV_HEADER_AUTH_ENABLED", "true")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    event = EventLog(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        event_type="StatusChange",
        severity="OK",
        payload={"EventType": "StatusChange", "Message": "Simulator event received"},
        created_at=datetime(2026, 6, 23, tzinfo=UTC),
    )
    app = FastAPI()
    app.include_router(events_router, prefix="/api/v1")

    class FakeSession:
        async def scalars(self, _query):
            return [event]

    async def fake_session_dep():
        yield FakeSession()

    app.dependency_overrides[session_dep] = fake_session_dep
    client = TestClient(app)
    headers = {
        "X-Tenant-ID": str(tenant_id),
        "X-Permissions": "events:read",
    }

    ok_response = client.get("/api/v1/events?limit=1", headers=headers)

    assert ok_response.status_code == 200
    assert ok_response.json()[0]["message"] == "Simulator event received"
    for invalid_limit in ("0", "-1", "501"):
        response = client.get(f"/api/v1/events?limit={invalid_limit}", headers=headers)
        assert response.status_code == 422
    get_settings.cache_clear()


def test_event_websocket_requires_events_read_and_sends_snapshot(monkeypatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "unit-test-secret")
    get_settings.cache_clear()
    tenant_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="viewer@example.com",
        display_name="Viewer",
        is_active=True,
    )
    membership = TenantMembership(
        tenant_id=tenant_id,
        user_id=user.id,
        roles=["viewer"],
        group_permissions={},
    )
    tenant = Tenant(id=tenant_id, name="Production", slug="prod", status=TenantStatus.active)
    event = EventLog(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        event_type="StatusChange",
        severity="OK",
        payload={"EventType": "StatusChange", "Message": "Snapshot event"},
        created_at=datetime(2026, 6, 23, tzinfo=UTC),
    )

    class FakeSession:
        async def get(self, model, key):
            if model is User and key == user.id:
                return user
            if model is Tenant and key == tenant_id:
                return tenant
            return None

        async def scalar(self, _query):
            return membership

        async def scalars(self, _query):
            return [event]

    async def fake_session_dep():
        yield FakeSession()

    app = FastAPI()
    app.include_router(events_router, prefix="/api/v1")
    app.dependency_overrides[session_dep] = fake_session_dep
    token = _signed_event_token(tenant_id=tenant_id, user_id=user.id)

    with TestClient(app).websocket_connect(f"/api/v1/ws/{tenant_id}?token={token}") as websocket:
        ready = websocket.receive_json()
        snapshot = websocket.receive_json()
        websocket.send_text("ping")
        text_pong = websocket.receive_json()
        websocket.send_text('{"type":"ping"}')
        json_pong = websocket.receive_json()

    assert ready == {"type": "connection.ready", "tenant_id": str(tenant_id)}
    assert snapshot["type"] == "events.snapshot"
    assert snapshot["events"][0]["message"] == "Snapshot event"
    assert text_pong == {"type": "pong"}
    assert json_pong == {"type": "pong"}
    get_settings.cache_clear()


def test_event_websocket_rejects_wrong_tenant_token(monkeypatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "unit-test-secret")
    get_settings.cache_clear()
    path_tenant_id = uuid.uuid4()
    token_tenant_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="viewer@example.com",
        display_name="Viewer",
        is_active=True,
    )
    membership = TenantMembership(
        tenant_id=token_tenant_id,
        user_id=user.id,
        roles=["viewer"],
        group_permissions={},
    )
    token_tenant = Tenant(id=token_tenant_id, name="Token Tenant", slug="token", status=TenantStatus.active)

    class FakeSession:
        async def get(self, model, key):
            if model is User and key == user.id:
                return user
            if model is Tenant and key == token_tenant_id:
                return token_tenant
            return None

        async def scalar(self, _query):
            return membership

    async def fake_session_dep():
        yield FakeSession()

    app = FastAPI()
    app.include_router(events_router, prefix="/api/v1")
    app.dependency_overrides[session_dep] = fake_session_dep
    token = _signed_event_token(tenant_id=token_tenant_id, user_id=user.id)

    try:
        with TestClient(app).websocket_connect(f"/api/v1/ws/{path_tenant_id}?token={token}"):
            raise AssertionError("websocket should have been rejected")
    except WebSocketDisconnect as exc:
        assert exc.code == 1008
    get_settings.cache_clear()


def _signed_event_token(*, tenant_id: uuid.UUID, user_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "tenant_id": str(tenant_id),
        "iss": "redfish-controller",
        "aud": "redfish-controller-api",
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
        "token_use": "access",
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, "unit-test-secret", algorithm="HS256")
