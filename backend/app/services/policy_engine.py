from app.agent.tool_schemas import PolicyDecision


def evaluate_firmware_plan_policy(plan: dict, *, environment: str = "unknown") -> PolicyDecision:
    reasons: list[str] = []
    required_actions: list[str] = []

    if not plan.get("target_device_ids"):
        reasons.append("no target devices resolved")
        required_actions.append("select explicit devices or a scoped selector")
    if plan.get("component_class") in {None, "unknown"}:
        reasons.append("firmware component class is unresolved")
        required_actions.append("map request to a known component class")
    if not plan.get("firmware_image_id") or plan.get("firmware_image_id") == "unresolved":
        reasons.append("firmware image is unresolved")
        required_actions.append("select approved firmware image")
    if not plan.get("target_version") or plan.get("target_version") == "unresolved":
        reasons.append("target firmware version is unresolved")
        required_actions.append("select baseline or target version")
    if environment == "production" and not plan.get("maintenance_window_id"):
        reasons.append("production firmware updates require a maintenance window")
        required_actions.append("choose a maintenance window")

    if reasons:
        return PolicyDecision(
            allowed=False,
            requires_approval=True,
            severity="blocker",
            reasons=reasons,
            required_actions=required_actions,
        )

    return PolicyDecision(
        allowed=True,
        requires_approval=True,
        severity="warning",
        reasons=["firmware updates require explicit approval before execution"],
        required_actions=["approve plan"],
    )

