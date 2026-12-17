"""Independent non-LLM authorization policy engine enforcing READ_ONLY, CONTROLLED_WRITE, and RESTRICTED."""

from dataclasses import dataclass
from typing import Any

from app.mcp_core.security import classify_tool_risk


@dataclass
class PolicyDecision:
    classification: str  # READ_ONLY | CONTROLLED_WRITE | RESTRICTED
    allowed: bool
    requires_approval: bool
    blocked: bool
    reason: str


class PolicyEngine:
    """Deterministic authorization policy evaluator. Never relies on LLM assertions."""

    def evaluate_tool_action(
        self,
        *,
        tool_name: str,
        risk_level: str | None = None,
        workspace_settings: dict[str, Any] | None = None,
        pre_approved: bool = False,
        llm_claimed_authorized: bool = False,  # Explicitly ignored for security
        recent_write_count: int = 0,
        max_writes_per_execution: int = 10,
    ) -> PolicyDecision:
        _ = llm_claimed_authorized  # Never trust an LLM statement as proof of authorization
        classification = (risk_level or classify_tool_risk(tool_name)).upper()
        settings = workspace_settings or {}

        if classification in ("CONTROLLED_WRITE", "RESTRICTED") and recent_write_count >= max_writes_per_execution:
            return PolicyDecision(
                classification=classification,
                allowed=False,
                requires_approval=False,
                blocked=True,
                reason=f"Blocked repeated destructive/write action '{tool_name}': limit ({max_writes_per_execution}) reached.",
            )

        if classification == "READ_ONLY":
            return PolicyDecision(
                classification="READ_ONLY",
                allowed=True,
                requires_approval=False,
                blocked=False,
                reason="READ_ONLY action permitted automatically.",
            )

        if classification == "CONTROLLED_WRITE":
            if pre_approved:
                return PolicyDecision(
                    classification="CONTROLLED_WRITE",
                    allowed=True,
                    requires_approval=False,
                    blocked=False,
                    reason="CONTROLLED_WRITE action authorized by explicit human approval.",
                )
            return PolicyDecision(
                classification="CONTROLLED_WRITE",
                allowed=False,
                requires_approval=True,
                blocked=False,
                reason=f"Tool '{tool_name}' is classified as CONTROLLED_WRITE and requires explicit human approval.",
            )

        # RESTRICTED
        allow_restricted = bool(settings.get("allow_restricted_tools", False))
        if allow_restricted and pre_approved:
            return PolicyDecision(
                classification="RESTRICTED",
                allowed=True,
                requires_approval=False,
                blocked=False,
                reason="RESTRICTED action permitted by administrative policy and explicit approval.",
            )
        return PolicyDecision(
            classification="RESTRICTED",
            allowed=False,
            requires_approval=False,
            blocked=True,
            reason=f"Tool '{tool_name}' is RESTRICTED and blocked by workspace security policy.",
        )
