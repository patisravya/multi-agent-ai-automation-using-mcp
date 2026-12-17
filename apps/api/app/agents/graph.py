"""LangGraph StateGraph orchestrator and database persistence layer."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.agents.llm_gateway import LLMGateway
from app.agents.specialists import (
    ExecutionAgent,
    PlannerAgent,
    RecoveryAgent,
    ResearchAgent,
    SupervisorAgent,
    VerificationAgent,
)
from app.agents.state import OrchestrationState
from app.core.config import Settings, get_settings
from app.core.security import redact_secrets
from app.db.models import (
    Agent,
    Approval,
    Execution,
    MCPServer,
    MCPTool,
    Task,
    ToolCall,
    Trace,
    User,
    Workspace,
)
from app.mcp_core.client_manager import MCPClientManager
from app.services.mcp_service import build_spec_from_server
from app.services.workspace_service import record_audit_log


def build_orchestration_graph(
    *,
    llm: LLMGateway | None = None,
    tool_invoker=None,
):
    """Build and compile the multi-agent LangGraph StateGraph."""
    gateway = llm or LLMGateway()
    supervisor = SupervisorAgent()
    planner = PlannerAgent(llm=gateway)
    research = ResearchAgent()
    execution = ExecutionAgent()
    recovery = RecoveryAgent()
    verification = VerificationAgent(llm=gateway)

    async def supervisor_node(state: OrchestrationState) -> dict[str, Any]:
        return await supervisor.run(state)

    async def planner_node(state: OrchestrationState) -> dict[str, Any]:
        return await planner.run(state)

    async def research_node(state: OrchestrationState) -> dict[str, Any]:
        return await research.run(state, tool_invoker=tool_invoker)

    async def execution_node(state: OrchestrationState) -> dict[str, Any]:
        return await execution.run(state, tool_invoker=tool_invoker)

    async def recovery_node(state: OrchestrationState) -> dict[str, Any]:
        return await recovery.run(state, tool_invoker=tool_invoker)

    async def verification_node(state: OrchestrationState) -> dict[str, Any]:
        return await verification.run(state)

    def route_after_supervisor(state: OrchestrationState) -> str:
        if state.get("guardrail_blocked"):
            return "end"
        return "planner"

    def route_after_execution(state: OrchestrationState) -> str:
        nxt = state.get("next_stage", "verification")
        if nxt == "awaiting_approval":
            return "end"
        if nxt == "recovery":
            return "recovery"
        return "verification"

    graph = StateGraph(OrchestrationState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("planner", planner_node)
    graph.add_node("research", research_node)
    graph.add_node("execution", execution_node)
    graph.add_node("recovery", recovery_node)
    graph.add_node("verification", verification_node)

    graph.set_entry_point("supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {"planner": "planner", "end": END},
    )
    graph.add_edge("planner", "research")
    graph.add_edge("research", "execution")
    graph.add_conditional_edges(
        "execution",
        route_after_execution,
        {"recovery": "recovery", "verification": "verification", "end": END},
    )
    graph.add_edge("recovery", "verification")
    graph.add_edge("verification", END)

    return graph.compile()


async def run_multi_agent_orchestration(
    db: Session,
    *,
    workspace: Workspace,
    user: User,
    prompt: str,
    pre_approved_tools: list[str] | None = None,
    force_mock: bool = False,
    ip_address: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute a full LangGraph multi-agent run and persist Execution, Tasks, Approvals, Traces, and AuditLog."""
    cfg = settings or get_settings()
    started = time.perf_counter()
    now = datetime.now(timezone.utc)

    # Create persisted Execution record first
    execution = Execution(
        workspace_id=workspace.id,
        triggered_by=user.id,
        status="running",
        trigger_type="playground",
        input_payload=redact_secrets({"prompt": prompt}),
        current_step="supervisor",
        started_at=now,
    )
    db.add(execution)
    db.flush()

    # Load workspace agents & discovered MCP tools
    agent_rows = (
        db.query(Agent)
        .filter(Agent.workspace_id == workspace.id, Agent.is_enabled.is_(True))
        .all()
    )
    agent_configs = {
        a.agent_type: {
            "name": a.name,
            "system_prompt": a.system_prompt,
            "model_provider": a.model_provider,
            "model_name": a.model_name,
            "temperature": a.temperature,
            "max_steps": a.max_steps,
        }
        for a in agent_rows
    }

    servers = (
        db.query(MCPServer)
        .filter(MCPServer.workspace_id == workspace.id)
        .all()
    )
    server_by_name = {s.name: s for s in servers}
    tools_rows = (
        db.query(MCPTool)
        .filter(MCPTool.workspace_id == workspace.id, MCPTool.is_enabled.is_(True))
        .all()
    )
    server_id_to_name = {s.id: s.name for s in servers}
    available_tools = [
        {
            "id": str(t.id),
            "server_id": str(t.server_id),
            "server_name": server_id_to_name.get(t.server_id, "unknown"),
            "name": t.name,
            "description": t.description,
            "input_schema": t.input_schema,
            "risk_level": t.risk_level,
        }
        for t in tools_rows
    ]
    tool_schema_map = {(server_id_to_name.get(t.server_id, ""), t.name): t.input_schema for t in tools_rows}

    mcp_manager = MCPClientManager()

    async def invoke_workspace_mcp_tool(server_name: str, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        srv = server_by_name.get(server_name)
        if srv is None:
            return {"success": False, "error_message": f"MCP server '{server_name}' not found"}
        spec = build_spec_from_server(srv, settings=cfg)
        schema = tool_schema_map.get((server_name, tool_name))
        res = await mcp_manager.call_tool(spec, tool_name, arguments=arguments, input_schema=schema)

        tc = ToolCall(
            workspace_id=workspace.id,
            execution_id=execution.id,
            server_name=server_name,
            tool_name=tool_name,
            arguments=redact_secrets(arguments),
            result={"structured_output": res.structured_output, "content": res.content},
            status="completed" if res.success else "failed",
            duration_ms=res.duration_ms,
            error_message=res.error_message,
        )
        db.add(tc)
        return {
            "success": res.success,
            "structured_output": res.structured_output,
            "error_message": res.error_message,
            "duration_ms": res.duration_ms,
        }

    compiled = build_orchestration_graph(
        llm=LLMGateway(cfg),
        tool_invoker=invoke_workspace_mcp_tool,
    )

    initial_state: OrchestrationState = {
        "workspace_id": str(workspace.id),
        "user_id": str(user.id),
        "execution_id": str(execution.id),
        "user_request": prompt,
        "available_tools": available_tools,
        "workspace_settings": workspace.settings or {},
        "pre_approved_tools": pre_approved_tools or [],
        "agent_configs": agent_configs,
        "force_mock": force_mock,
        "retry_count": 0,
        "total_tokens": 0,
        "is_mock": False,
        "events": [],
    }

    final_state = await compiled.ainvoke(initial_state)
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    # Persist Tasks, Approvals, and Trace spans
    trace_id = uuid.uuid4().hex
    for idx, ev in enumerate(final_state.get("events", [])):
        task = Task(
            workspace_id=workspace.id,
            execution_id=execution.id,
            title=f"{ev['agent']}: {ev['action']}",
            status="completed" if ev["status"] in ("ok", "verifying", "completed") else ev["status"],
            output_data=redact_secrets(ev.get("details", {})),
        )
        db.add(task)
        span = Trace(
            workspace_id=workspace.id,
            execution_id=execution.id,
            trace_id=trace_id,
            span_id=f"span-{idx + 1}",
            span_name=ev["action"],
            agent_name=ev["agent"],
            model_provider=ev.get("model_provider"),
            token_count=int(ev.get("tokens_used", 0)),
            duration_ms=max(1, elapsed_ms // max(1, len(final_state.get("events", [])))),
            status="error" if ev["status"] in ("blocked", "failed") else "ok",
            attributes=redact_secrets(ev.get("details", {})),
        )
        db.add(span)

    created_approvals: list[dict[str, Any]] = []
    for ap in final_state.get("pending_approvals", []):
        approval = Approval(
            workspace_id=workspace.id,
            execution_id=execution.id,
            policy_classification=ap["classification"],
            action_description=ap["description"],
            requested_permissions={
                "server_name": ap["server_name"],
                "tool_name": ap["tool_name"],
                "arguments": ap["arguments"],
            },
            status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
        db.add(approval)
        db.flush()
        created_approvals.append(
            {
                "id": str(approval.id),
                "classification": approval.policy_classification,
                "description": approval.action_description,
                "status": approval.status,
            }
        )

    final_status = final_state.get("status", "completed")
    execution.status = final_status
    execution.total_tokens = int(final_state.get("total_tokens", 0))
    execution.duration_ms = elapsed_ms
    execution.current_step = final_status
    execution.state_snapshot = redact_secrets(
        {
            "plan": final_state.get("plan"),
            "events": final_state.get("events"),
        }
    )
    execution.output_payload = redact_secrets(
        final_state.get("final_output")
        or {
            "status": final_status,
            "pending_approvals": created_approvals,
            "research_findings": final_state.get("research_findings", []),
        }
    )
    if final_status in ("completed", "failed", "blocked"):
        execution.completed_at = datetime.now(timezone.utc)

    record_audit_log(
        db,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action="orchestration.executed",
        resource_type="execution",
        resource_id=str(execution.id),
        status="error" if final_status in ("blocked", "failed") else "success",
        details={
            "status": final_status,
            "tokens": execution.total_tokens,
            "is_mock": bool(final_state.get("is_mock", False)),
            "approvals_created": len(created_approvals),
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(execution)

    return {
        "execution_id": str(execution.id),
        "status": execution.status,
        "verified": bool(final_state.get("verified", False)),
        "is_mock": bool(final_state.get("is_mock", False)),
        "total_tokens": execution.total_tokens,
        "duration_ms": execution.duration_ms,
        "guardrail_blocked": bool(final_state.get("guardrail_blocked", False)),
        "guardrail_reason": final_state.get("guardrail_reason"),
        "plan": final_state.get("plan"),
        "research_findings": final_state.get("research_findings", []),
        "tool_results": final_state.get("tool_results", []),
        "pending_approvals": created_approvals,
        "verification_summary": final_state.get("verification_summary", ""),
        "events": final_state.get("events", []),
    }
