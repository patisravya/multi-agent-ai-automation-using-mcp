"""Natural-language to validated WorkflowDefinition generator."""

from __future__ import annotations

import json
from typing import Any

from app.agents.guardrails import scan_for_prompt_injection
from app.agents.llm_gateway import LLMGateway
from app.core.config import Settings
from app.mcp_core.security import classify_tool_risk
from app.workflows.schema import (
    Position,
    WorkflowDefinition,
    WorkflowEdgeSpec,
    WorkflowNodeSpec,
    WorkflowValidationResult,
    validate_workflow_dag,
)


async def generate_workflow_from_prompt(
    *,
    prompt: str,
    available_tools: list[dict[str, Any]],
    force_mock: bool = False,
    settings: Settings | None = None,
) -> tuple[WorkflowDefinition, WorkflowValidationResult, bool]:
    """Convert natural language into a validated, safety-gated WorkflowDefinition."""
    guard = scan_for_prompt_injection(prompt)
    if not guard.safe:
        raise ValueError(guard.reason or "Prompt rejected by security guardrails")

    # Build a deterministic safety-checked graph first (used as mock & schema fallback)
    nodes: list[WorkflowNodeSpec] = [
        WorkflowNodeSpec(
            id="trigger-1",
            node_type="trigger",
            label="Trigger: Manual / Schedule",
            position=Position(x=60, y=140),
            config={"trigger_type": "manual"},
        ),
        WorkflowNodeSpec(
            id="agent-planner-1",
            node_type="agent",
            label="Planner & Research Agent",
            position=Position(x=300, y=140),
            config={"agent_type": "planner", "prompt": prompt},
        ),
    ]
    edges: list[WorkflowEdgeSpec] = [
        WorkflowEdgeSpec(id="e-trigger-planner", source="trigger-1", target="agent-planner-1")
    ]

    lower = prompt.lower()
    x_cursor = 550
    prev_id = "agent-planner-1"

    matched_tools: list[dict[str, Any]] = []
    for t in available_tools:
        t_name = t["name"].lower()
        if (
            ("github" in lower or "repo" in lower or "issue" in lower)
            and t_name in ("list_repositories", "create_issue", "list_pull_requests")
        ) or ("workflow" in lower and t_name in ("list_workflows", "create_workflow")):
            matched_tools.append(t)

    if not matched_tools and available_tools:
        ro = next((t for t in available_tools if t.get("risk_level") == "READ_ONLY"), None)
        if ro:
            matched_tools.append(ro)

    for idx, t in enumerate(matched_tools[:3]):
        risk = t.get("risk_level") or classify_tool_risk(t["name"])
        if risk in ("CONTROLLED_WRITE", "RESTRICTED"):
            ap_id = f"approval-{idx + 1}"
            nodes.append(
                WorkflowNodeSpec(
                    id=ap_id,
                    node_type="approval",
                    label=f"Approval Gate: {t['name']}",
                    position=Position(x=x_cursor, y=140),
                    config={"classification": risk, "tool_name": t["name"]},
                )
            )
            edges.append(WorkflowEdgeSpec(id=f"e-{prev_id}-{ap_id}", source=prev_id, target=ap_id))
            prev_id = ap_id
            x_cursor += 240

        tool_args: dict[str, Any] = {}
        if t["name"] == "list_repositories":
            tool_args = {"limit": 5}
        elif t["name"] == "list_pull_requests":
            tool_args = {"owner": "agentflow-demo", "repo": "automation-core", "state": "open"}
        elif t["name"] == "get_issue":
            tool_args = {"owner": "agentflow-demo", "repo": "automation-core", "issue_number": 1}
        elif t["name"] == "search_code":
            tool_args = {"query": "agentflow"}
        elif t["name"] == "create_issue":
            tool_args = {
                "owner": "agentflow-demo",
                "repo": "automation-core",
                "title": prompt[:80],
                "body": f"Generated from workflow prompt: {prompt}",
            }
        elif t["name"] == "create_workflow":
            tool_args = {
                "name": prompt[:60],
                "description": "Generated workflow step",
                "source_prompt": prompt,
            }

        tool_node_id = f"mcp-{idx + 1}"
        nodes.append(
            WorkflowNodeSpec(
                id=tool_node_id,
                node_type="mcp_tool",
                label=f"MCP: {t['name']}",
                position=Position(x=x_cursor, y=140),
                config={
                    "server_name": t["server_name"],
                    "tool_name": t["name"],
                    "arguments": tool_args,
                    "risk_level": risk,
                },
            )
        )
        edges.append(WorkflowEdgeSpec(id=f"e-{prev_id}-{tool_node_id}", source=prev_id, target=tool_node_id))
        prev_id = tool_node_id
        x_cursor += 240

    nodes.append(
        WorkflowNodeSpec(
            id="verify-1",
            node_type="agent",
            label="Verification Agent",
            position=Position(x=x_cursor, y=140),
            config={"agent_type": "verification"},
        )
    )
    edges.append(WorkflowEdgeSpec(id=f"e-{prev_id}-verify-1", source=prev_id, target="verify-1"))
    x_cursor += 240

    nodes.append(
        WorkflowNodeSpec(
            id="output-1",
            node_type="output",
            label="Execution Output",
            position=Position(x=x_cursor, y=140),
            config={"format": "json"},
        )
    )
    edges.append(WorkflowEdgeSpec(id="e-verify-output", source="verify-1", target="output-1"))

    fallback_def = WorkflowDefinition(
        nodes=nodes,
        edges=edges,
        metadata={"source_prompt": prompt, "generated_by": "planner"},
    )

    gateway = LLMGateway(settings)
    llm_resp = await gateway.generate(
        provider="nvidia_nim",
        model_name=settings.NVIDIA_DEFAULT_MODEL if settings else "nvidia/llama-3.1-nemotron-70b-instruct",
        system_prompt=(
            "Convert the user's automation goal into a JSON WorkflowDefinition with keys "
            "schema_version, nodes (id, node_type, label, position, config), edges (id, source, target). "
            "Allowed node_type: trigger, input, agent, mcp_tool, conditional, parallel, approval, delay, output. "
            "Never emit executable code."
        ),
        user_prompt=json.dumps({"prompt": prompt, "available_tools": available_tools}),
        temperature=0.1,
        json_mode=True,
        force_mock=force_mock,
        mock_payload=fallback_def.model_dump(),
    )

    chosen = fallback_def
    if not llm_resp.is_mock:
        try:
            parsed = WorkflowDefinition.model_validate(json.loads(llm_resp.content))
            if validate_workflow_dag(parsed).valid:
                chosen = parsed
        except Exception:
            chosen = fallback_def

    validation = validate_workflow_dag(chosen)
    return chosen, validation, llm_resp.is_mock
