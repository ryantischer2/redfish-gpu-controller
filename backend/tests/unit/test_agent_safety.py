import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.agent.planner import plan_user_message
from app.agent.tool_schemas import AgentMessageRequest
from app.agent.tool_registry import AgentTool, ToolRegistry, UnsafeToolError, default_tool_registry
from app.api.routes.agent import _agent_plan_response, _reject_agent_context_mismatch, create_agent_plan
from app.models import AgentPlan, AuditLog


class FakeAgentSession:
    def __init__(self) -> None:
        self.added = []
        self.flushed = False
        self.committed = False

    def add(self, value):
        self.added.append(value)

    async def flush(self):
        for item in self.added:
            if isinstance(item, AgentPlan) and item.id is None:
                item.id = uuid.uuid4()
        self.flushed = True

    async def commit(self):
        self.committed = True


def test_default_registry_exposes_no_arbitrary_http_or_sql_tools() -> None:
    names = [tool.name for tool in default_tool_registry().list()]

    assert "raw_http" not in names
    assert "execute_sql" not in names
    assert "create_firmware_update_plan" in names


def test_registry_rejects_arbitrary_http_tool_name() -> None:
    registry = ToolRegistry()

    with pytest.raises(UnsafeToolError):
        registry.register(AgentTool("raw_http_request", "unsafe", "write"))


def test_ambiguous_production_firmware_request_fails_closed() -> None:
    plan = plan_user_message("Upgrade the production NVIDIA servers")

    assert plan.safe_to_execute is False
    assert plan.requires_approval is True
    assert plan.policy is not None
    assert plan.policy.allowed is False
    assert plan.policy.severity == "blocker"


def test_agent_plan_response_exposes_persisted_plan_metadata() -> None:
    plan = AgentPlan(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        actor_user_id=uuid.uuid4(),
        message="Find NVIDIA GPU systems",
        intent="inventory_search",
        safe_to_execute=True,
        requires_approval=False,
        response="I will search stored inventory for NVIDIA GPU systems.",
        tool_calls=[{"tool_name": "search_inventory", "arguments": {"platform_class": "nvidia_gpu"}}],
        policy=None,
        created_at=datetime.now(UTC),
    )

    response = _agent_plan_response(plan)

    assert response.id == plan.id
    assert response.actor_user_id == plan.actor_user_id
    assert response.message == "Find NVIDIA GPU systems"
    assert response.intent == "inventory_search"
    assert response.safe_to_execute is True
    assert response.requires_approval is False
    assert response.tool_calls[0]["tool_name"] == "search_inventory"


def test_create_agent_plan_persists_plan_and_sanitized_audit() -> None:
    tenant_id = uuid.uuid4()
    actor_user_id = uuid.uuid4()
    session = FakeAgentSession()

    response = asyncio.run(
        create_agent_plan(
            AgentMessageRequest(message="Find NVIDIA GPU systems"),
            _permission=None,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            session=session,
        )
    )

    plans = [item for item in session.added if isinstance(item, AgentPlan)]
    audits = [item for item in session.added if isinstance(item, AuditLog)]
    assert response.intent == "inventory_search"
    assert len(plans) == 1
    assert plans[0].tenant_id == tenant_id
    assert plans[0].actor_user_id == actor_user_id
    assert plans[0].tool_calls[0]["tool_name"] == "search_inventory"
    assert len(audits) == 1
    assert audits[0].resource_id == str(plans[0].id)
    assert audits[0].after is not None
    assert audits[0].after["message_length"] == len("Find NVIDIA GPU systems")
    assert "message" not in audits[0].after
    assert "tool_calls" not in audits[0].after
    assert session.flushed is True
    assert session.committed is True


def test_agent_request_rejects_context_spoofing() -> None:
    tenant_id = uuid.uuid4()
    actor_user_id = uuid.uuid4()

    with pytest.raises(HTTPException) as exc:
        _reject_agent_context_mismatch(
            AgentMessageRequest(message="inventory", tenant_id=str(uuid.uuid4())),
            tenant_id,
            actor_user_id,
        )

    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        _reject_agent_context_mismatch(
            AgentMessageRequest(message="inventory", tenant_id=str(tenant_id), user_id=str(uuid.uuid4())),
            tenant_id,
            actor_user_id,
        )

    assert exc.value.status_code == 403

    _reject_agent_context_mismatch(
        AgentMessageRequest(message="inventory", tenant_id=str(tenant_id), user_id=str(actor_user_id)),
        tenant_id,
        actor_user_id,
    )
