from app.agent.tool_schemas import AgentPlanResponse, PlannedToolCall, PolicyDecision


PRODUCTION_TERMS = {"production", "prod"}
FIRMWARE_TERMS = {"upgrade", "update", "firmware", "baseline", "flash"}
NVIDIA_TERMS = {"nvidia", "dgx", "hgx", "gb200", "gb300", "b200", "h100", "h200", "igx", "gpu"}


def plan_user_message(message: str) -> AgentPlanResponse:
    text = message.lower()

    if any(term in text for term in FIRMWARE_TERMS):
        ambiguous_production = "server" in text and not any(
            selector in text for selector in ["lab", "site", "rack", "tag", "device", "non-compliant"]
        )
        if any(term in text for term in PRODUCTION_TERMS) and ambiguous_production:
            return AgentPlanResponse(
                intent="firmware_update_ambiguous",
                safe_to_execute=False,
                requires_approval=True,
                response=(
                    "I need a more specific target before creating a production firmware plan. "
                    "Choose an environment, site, rack, tag, or device list."
                ),
                tool_calls=[
                    PlannedToolCall(
                        tool_name="search_inventory",
                        arguments={"platform_class": "nvidia_gpu"},
                    )
                ],
                policy=PolicyDecision(
                    allowed=False,
                    requires_approval=True,
                    severity="blocker",
                    reasons=["production firmware request is ambiguous"],
                    required_actions=["select explicit target devices or scoped filters"],
                ),
            )

        return AgentPlanResponse(
            intent="firmware_plan",
            safe_to_execute=False,
            requires_approval=True,
            response="I can draft a firmware update plan, but execution requires policy checks and approval.",
            tool_calls=[
                PlannedToolCall(
                    tool_name="create_firmware_update_plan",
                    arguments={
                        "target_device_ids": [],
                        "component_class": _component_class_from_text(text),
                        "target_version": "unresolved",
                        "firmware_image_id": "unresolved",
                        "apply_time": "maintenance_window",
                    },
                    risk="firmware",
                )
            ],
            policy=PolicyDecision(
                allowed=False,
                requires_approval=True,
                severity="warning",
                reasons=["firmware image, target version, and exact devices must be resolved"],
                required_actions=["resolve baseline/image", "run readiness checks", "request approval"],
            ),
        )

    if "dashboard" in text or "report" in text:
        return AgentPlanResponse(
            intent="dashboard_or_report",
            safe_to_execute=True,
            requires_approval=False,
            response="I can draft a constrained dashboard/report definition for validation.",
            tool_calls=[
                PlannedToolCall(
                    tool_name="create_dashboard_draft",
                    arguments={"user_request": message, "owner": "current_user"},
                    risk="dashboard",
                )
            ],
        )

    if any(term in text for term in NVIDIA_TERMS):
        return AgentPlanResponse(
            intent="inventory_search",
            safe_to_execute=True,
            requires_approval=False,
            response="I will search stored inventory for NVIDIA GPU systems.",
            tool_calls=[
                PlannedToolCall(
                    tool_name="search_inventory",
                    arguments={"platform_class": "nvidia_gpu"},
                )
            ],
        )

    return AgentPlanResponse(
        intent="inventory_search",
        safe_to_execute=True,
        requires_approval=False,
        response="I will answer from stored Redfish inventory and capability snapshots.",
        tool_calls=[PlannedToolCall(tool_name="search_inventory", arguments={})],
    )


def _component_class_from_text(text: str) -> str:
    if "bmc" in text:
        return "bmc"
    if "bios" in text:
        return "bios"
    if "erot" in text:
        return "erot"
    if "nvswitch" in text or "nvlink" in text:
        return "nvlink_switch"
    if "gpu" in text or "hgx" in text:
        return "gpu_tray"
    return "unknown"

