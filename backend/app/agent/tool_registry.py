from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


class UnsafeToolError(ValueError):
    pass


@dataclass(frozen=True)
class AgentTool:
    name: str
    description: str
    risk: str
    handler: Callable[..., Any] | None = None


class ToolRegistry:
    """Registry for deterministic tools exposed to the agent.

    The agent can request these named tools only. It never receives an arbitrary
    HTTP client or direct SQL execution surface.
    """

    def __init__(self) -> None:
        self._tools: dict[str, AgentTool] = {}

    def register(self, tool: AgentTool) -> None:
        if tool.name in self._tools:
            raise UnsafeToolError(f"tool already registered: {tool.name}")
        if "http" in tool.name.lower() or "sql" in tool.name.lower():
            raise UnsafeToolError("arbitrary HTTP/SQL tools are not allowed")
        self._tools[tool.name] = tool

    def get(self, name: str) -> AgentTool:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise UnsafeToolError(f"unknown deterministic tool: {name}") from exc

    def list(self) -> list[AgentTool]:
        return list(self._tools.values())


def default_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in [
        AgentTool("search_inventory", "Search stored device inventory", "read"),
        AgentTool("search_firmware", "Search stored firmware inventory", "read"),
        AgentTool("explore_device", "Queue read-only Redfish exploration", "read"),
        AgentTool("compare_capabilities", "Compare stored capability snapshots", "read"),
        AgentTool("create_firmware_update_plan", "Create a draft firmware plan", "firmware"),
        AgentTool("approve_firmware_update_plan", "Approve an existing firmware plan", "firmware"),
        AgentTool("start_firmware_update_plan", "Start an approved firmware plan", "firmware"),
        AgentTool("get_firmware_update_status", "Read firmware plan status", "read"),
        AgentTool("create_dashboard_draft", "Create dashboard DSL draft", "dashboard"),
        AgentTool("save_dashboard", "Save validated dashboard", "dashboard"),
        AgentTool("run_report", "Run a constrained report", "read"),
    ]:
        registry.register(tool)
    return registry

