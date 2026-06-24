import asyncio
import json
import uuid
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.agent.planner import plan_user_message
from app.agent.tool_schemas import AgentMessageRequest
from app.agent.tool_registry import AgentTool, ToolRegistry, UnsafeToolError, default_tool_registry
from app.api.deps import AuthContext
from app.api.routes.agent import _agent_plan_response, _reject_agent_context_mismatch, create_agent_plan, list_agent_plans
from app.models import AgentPlan, AuditLog


class FakeScalarResult:
    def __init__(self, values: list) -> None:
        self._values = values

    def __iter__(self):
        return iter(self._values)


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


class FakeAgentPlanListSession:
    def __init__(self, values: list[AgentPlan]) -> None:
        self.values = values
        self.rendered_statement = ""

    async def scalars(self, statement):
        self.rendered_statement = str(
            statement.compile(
                dialect=postgresql.dialect(),
                compile_kwargs={"literal_binds": True},
            )
        )
        return FakeScalarResult(self.values)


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


def test_agent_plan_response_summarizes_history_without_raw_prompt_or_arguments() -> None:
    plan = AgentPlan(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        actor_user_id=uuid.uuid4(),
        message="Create a dashboard for secret rack token raw-token",
        intent="dashboard_or_report",
        safe_to_execute=True,
        requires_approval=False,
        response="I can draft a constrained dashboard/report definition for validation.",
        tool_calls=[
            {
                "tool_name": "create_dashboard_draft",
                "arguments": {"user_request": "secret rack token raw-token"},
                "risk": "dashboard",
            }
        ],
        policy=None,
        created_at=datetime.now(UTC),
    )

    response = _agent_plan_response(plan)
    rendered = json.dumps(response.model_dump(mode="json"))

    assert response.id == plan.id
    assert response.actor_user_id == plan.actor_user_id
    assert response.message == f"dashboard or report request ({len(plan.message)} characters)"
    assert response.intent == "dashboard_or_report"
    assert response.safe_to_execute is True
    assert response.requires_approval is False
    assert response.tool_calls == [{"tool_name": "create_dashboard_draft", "risk": "dashboard"}]
    assert "raw-token" not in rendered
    assert "user_request" not in rendered


def test_group_scoped_agent_plan_list_filters_to_actor() -> None:
    tenant_id = uuid.uuid4()
    actor_user_id = uuid.uuid4()
    session = FakeAgentPlanListSession([])
    auth_context = AuthContext(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        permissions=frozenset({"agent:plan:read"}),
        endpoint_group_ids=frozenset({uuid.uuid4()}),
    )

    response = asyncio.run(
        list_agent_plans(
            _permission=None,
            auth_context=auth_context,
            tenant_id=tenant_id,
            session=session,  # type: ignore[arg-type]
            limit=25,
        )
    )

    assert response == []
    assert "agent_plans.actor_user_id" in session.rendered_statement
    assert str(actor_user_id) in session.rendered_statement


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
