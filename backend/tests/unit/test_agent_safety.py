import pytest

from app.agent.planner import plan_user_message
from app.agent.tool_registry import AgentTool, ToolRegistry, UnsafeToolError, default_tool_registry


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

