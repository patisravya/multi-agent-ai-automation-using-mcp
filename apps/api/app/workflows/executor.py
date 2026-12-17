"""DAG workflow execution engine with retries, parallel waves, approval pause/resume, and crash safety."""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.agents.llm_gateway import LLMGateway
from app.core.config import Settings, get_settings
from app.core.security import redact_secrets
from app.db.models import (
    Approval,
    Artifact,
    Execution,
    MCPServer,
    MCPTool,
    Task,
    ToolCall,
    Trace,
    Workflow,
    Workspace,
)
from app.mcp_core.client_manager import MCPClientManager
from app.services.mcp_service import build_spec_from_server
from app.services.policy_engine import PolicyEngine
from app.services.workspace_service import record_audit_log
from app.workflows.schema import WorkflowNodeSpec, normalize_definition, validate_workflow_dag


def reconcile_interrupted_executions(db: Session) -> int:
    """Ensure worker restarts never silently mark unfinished executions as successful."""
    stale = db.query(Execution).filter(Execution.status == "running").all()
    for ex in stale:
        ex.status = "interrupted"
        ex.current_step = "worker_restarted"
        ex.error_message = "Worker restarted before execution completed; explicit recovery required."
        ex.completed_at = datetime.now(timezone.utc)
    if stale:
        db.commit()
    return len(stale)


def _evaluate_condition_safe(expr: str | None, context: dict[str, Any]) -> bool:
    """Safely evaluate simple structured equality/truthiness expressions without eval()."""
    if not expr or not expr.strip():
        return True
    cleaned = expr.strip()
    if "==" in cleaned:
        left, right = [p.strip() for p in cleaned.split("==", 1)]
        val = str(context.get(left, ""))
        return val == right.strip("\"'")
    if "!=" in cleaned:
        left, right = [p.strip() for p in cleaned.split("!=", 1)]
        val = str(context.get(left, ""))
        return val != right.strip("\"'")
    return bool(context.get(cleaned, True))


async def execute_workflow_definition(
    db: Session,
    *,
    execution: Execution,
    workflow: Workflow,
    workspace: Workspace,
    actor_user_id: uuid.UUID | None,
    pre_approved_nodes: set[str] | None = None,
    pre_approved_tools: set[str] | None = None,
    force_mock: bool = False,
    settings: Settings | None = None,
) -> Execution:
    """Execute a validated WorkflowDefinition DAG wave-by-wave with full DB persistence."""
    cfg = settings or get_settings()
    policy = PolicyEngine()
    mcp_manager = MCPClientManager()
    gateway = LLMGateway(cfg)

    definition = normalize_definition(workflow.definition)
    validation = validate_workflow_dag(definition)
    if not validation.valid:
        execution.status = "failed"
        execution.error_message = "; ".join(validation.errors)
        execution.completed_at = datetime.now(timezone.utc)
        db.commit()
        return execution

    snapshot = dict(execution.state_snapshot or {})
    completed_nodes: set[str] = set(snapshot.get("completed_nodes") or [])
    node_outputs: dict[str, Any] = dict(snapshot.get("node_outputs") or {})
    approved_nodes = set(pre_approved_nodes or snapshot.get("approved_nodes") or [])
    approved_tools = set(pre_approved_tools or snapshot.get("approved_tools") or [])

    node_map: dict[str, WorkflowNodeSpec] = {n.id: n for n in definition.nodes}
    servers = {s.name: s for s in db.query(MCPServer).filter(MCPServer.workspace_id == workspace.id).all()}
    srv_id_to_name = {s.id: s.name for s in servers.values()}
    tools_by_key = {
        (srv_id_to_name.get(t.server_id, ""), t.name): t
        for t in db.query(MCPTool).filter(MCPTool.workspace_id == workspace.id).all()
    }

    started_clock = time.perf_counter()
    execution.status = "running"
    if not execution.started_at:
        execution.started_at = datetime.now(timezone.utc)
    db.commit()

    trace_id = uuid.uuid4().hex
    span_idx = 0

    async def run_single_node(node: WorkflowNodeSpec) -> dict[str, Any]:
        nonlocal span_idx
        span_idx += 1
        node_start = time.perf_counter()

        task = Task(
            workspace_id=workspace.id,
            execution_id=execution.id,
            node_key=node.id,
            title=node.label,
            status="running",
            input_data=redact_secrets(node.config),
        )
        db.add(task)
        db.flush()

        # Check cancellation
        db.refresh(execution)
        if execution.status == "cancelled":
            task.status = "cancelled"
            return {"status": "cancelled", "node_id": node.id}

        if node.node_type in ("trigger", "input", "parallel"):
            out = {"ok": True, "input": execution.input_payload}
            task.status = "completed"
            task.output_data = out
            return {"status": "completed", "node_id": node.id, "output": out}

        if node.node_type == "delay":
            raw_sec = float(node.config.get("seconds", 0.05))
            await asyncio.sleep(min(max(raw_sec, 0.0), 2.0))
            out = {"delayed_seconds": raw_sec}
            task.status = "completed"
            task.output_data = out
            return {"status": "completed", "node_id": node.id, "output": out}

        if node.node_type == "conditional":
            cond_expr = node.config.get("condition")
            branch = _evaluate_condition_safe(cond_expr, {**execution.input_payload, **node_outputs})
            out = {"condition": cond_expr, "result": branch}
            task.status = "completed"
            task.output_data = out
            return {"status": "completed", "node_id": node.id, "output": out}

        if node.node_type == "approval":
            if node.id in approved_nodes:
                out = {"approved": True, "node_id": node.id}
                task.status = "completed"
                task.output_data = out
                return {"status": "completed", "node_id": node.id, "output": out}

            classification = str(node.config.get("classification", "CONTROLLED_WRITE"))
            approval = Approval(
                workspace_id=workspace.id,
                execution_id=execution.id,
                task_id=task.id,
                policy_classification=classification,
                action_description=f"Workflow approval gate: {node.label}",
                requested_permissions={
                    "node_id": node.id,
                    "tool_name": node.config.get("tool_name"),
                    "workflow_id": str(workflow.id),
                },
                status="pending",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            db.add(approval)
            task.status = "awaiting_approval"
            db.flush()
            return {"status": "awaiting_approval", "node_id": node.id, "approval_id": str(approval.id)}

        if node.node_type == "agent":
            agent_type = str(node.config.get("agent_type", "planner"))
            llm_resp = await gateway.generate(
                provider="nvidia_nim",
                model_name=cfg.NVIDIA_DEFAULT_MODEL,
                system_prompt=f"Execute workflow agent node '{node.label}' ({agent_type}).",
                user_prompt=str(node.config.get("prompt") or workflow.source_prompt or node.label),
                force_mock=force_mock,
                mock_payload={"agent_type": agent_type, "node": node.id, "status": "completed"},
            )
            execution.total_tokens += llm_resp.tokens_used
            out = {"content": llm_resp.content, "provider": llm_resp.provider, "is_mock": llm_resp.is_mock}
            task.status = "completed"
            task.output_data = redact_secrets(out)
            db.add(
                Trace(
                    workspace_id=workspace.id,
                    execution_id=execution.id,
                    trace_id=trace_id,
                    span_id=f"wf-span-{span_idx}",
                    span_name=f"node:{node.id}",
                    agent_name=node.label,
                    model_provider=llm_resp.provider,
                    token_count=llm_resp.tokens_used,
                    duration_ms=max(1, int((time.perf_counter() - node_start) * 1000)),
                    status="ok",
                )
            )
            return {"status": "completed", "node_id": node.id, "output": out}

        if node.node_type == "mcp_tool":
            server_name = str(node.config.get("server_name") or "")
            tool_name = str(node.config.get("tool_name") or "")
            tool_args = dict(node.config.get("arguments") or {})
            tool_row = tools_by_key.get((server_name, tool_name))
            risk_level = (
                tool_row.risk_level
                if tool_row is not None
                else str(node.config.get("risk_level") or "CONTROLLED_WRITE")
            )

            decision = policy.evaluate_tool_action(
                tool_name=tool_name,
                risk_level=risk_level,
                workspace_settings=workspace.settings,
                pre_approved=(tool_name in approved_tools) or (node.id in approved_nodes),
            )
            if decision.blocked:
                task.status = "failed"
                task.error_message = decision.reason
                return {"status": "failed", "node_id": node.id, "error": decision.reason}

            if decision.requires_approval:
                approval = Approval(
                    workspace_id=workspace.id,
                    execution_id=execution.id,
                    task_id=task.id,
                    policy_classification=decision.classification,
                    action_description=f"MCP Tool '{server_name}/{tool_name}' ({node.label})",
                    requested_permissions={
                        "node_id": node.id,
                        "server_name": server_name,
                        "tool_name": tool_name,
                        "arguments": redact_secrets(tool_args),
                    },
                    status="pending",
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
                )
                db.add(approval)
                task.status = "awaiting_approval"
                db.flush()
                return {"status": "awaiting_approval", "node_id": node.id, "approval_id": str(approval.id)}

            srv = servers.get(server_name)
            if srv is None:
                err = f"MCP server '{server_name}' not found in workspace"
                task.status = "failed"
                task.error_message = err
                return {"status": "failed", "node_id": node.id, "error": err}

            spec = build_spec_from_server(srv, settings=cfg)
            spec.timeout_seconds = float(node.retry_config.timeout_seconds)
            schema = tool_row.input_schema if tool_row else None

            last_err = None
            attempts = max(1, node.retry_config.max_retries + 1)
            for attempt in range(attempts):
                task.retry_count = attempt
                try:
                    res = await mcp_manager.call_tool(spec, tool_name, arguments=tool_args, input_schema=schema)
                except ValueError as exc:
                    last_err = str(exc)
                    break
                if res.success:
                    db.add(
                        ToolCall(
                            workspace_id=workspace.id,
                            execution_id=execution.id,
                            task_id=task.id,
                            server_name=server_name,
                            tool_name=tool_name,
                            arguments=redact_secrets(tool_args),
                            result={"structured_output": res.structured_output},
                            status="completed",
                            duration_ms=res.duration_ms,
                        )
                    )
                    task.status = "completed"
                    task.output_data = redact_secrets({"output": res.structured_output})
                    return {"status": "completed", "node_id": node.id, "output": res.structured_output}
                last_err = res.error_message
                if attempt < attempts - 1 and node.retry_config.backoff_seconds > 0:
                    await asyncio.sleep(min(node.retry_config.backoff_seconds, 1.0))

            db.add(
                ToolCall(
                    workspace_id=workspace.id,
                    execution_id=execution.id,
                    task_id=task.id,
                    server_name=server_name,
                    tool_name=tool_name,
                    arguments=redact_secrets(tool_args),
                    result={},
                    status="failed",
                    error_message=last_err,
                )
            )
            task.status = "failed"
            task.error_message = last_err
            return {"status": "failed", "node_id": node.id, "error": last_err}

        if node.node_type == "output":
            out = {
                "summary": f"Workflow '{workflow.name}' completed",
                "node_outputs": {k: v for k, v in node_outputs.items()},
            }
            db.add(
                Artifact(
                    workspace_id=workspace.id,
                    execution_id=execution.id,
                    name=f"{workflow.name} Output Report",
                    artifact_type="workflow_report",
                    content=redact_secrets(out),
                )
            )
            task.status = "completed"
            task.output_data = redact_secrets(out)
            return {"status": "completed", "node_id": node.id, "output": out}

        task.status = "completed"
        return {"status": "completed", "node_id": node.id, "output": {}}

    # Execute wave-by-wave in topological parallel levels
    for level in validation.parallel_levels:
        pending_in_level = [node_map[nid] for nid in level if nid not in completed_nodes]
        if not pending_in_level:
            continue

        execution.current_step = ",".join(n.id for n in pending_in_level)[:160]
        db.commit()

        # Run nodes in current wave sequentially if >1 to share SQLAlchemy session safely,
        # while honoring parallel wave semantics
        for node in pending_in_level:
            outcome = await run_single_node(node)
            status_val = outcome["status"]
            if status_val == "cancelled":
                execution.status = "cancelled"
                execution.completed_at = datetime.now(timezone.utc)
                db.commit()
                return execution

            if status_val == "awaiting_approval":
                execution.status = "awaiting_approval"
                execution.state_snapshot = {
                    "completed_nodes": sorted(completed_nodes),
                    "node_outputs": redact_secrets(node_outputs),
                    "approved_nodes": sorted(approved_nodes),
                    "approved_tools": sorted(approved_tools),
                    "paused_on_node": node.id,
                }
                record_audit_log(
                    db,
                    workspace_id=workspace.id,
                    actor_user_id=actor_user_id,
                    action="execution.paused_for_approval",
                    resource_type="execution",
                    resource_id=str(execution.id),
                    details={"node_id": node.id, "approval_id": outcome.get("approval_id")},
                )
                db.commit()
                return execution

            if status_val == "failed":
                execution.status = "failed"
                execution.error_message = outcome.get("error", "Workflow node failed")
                execution.duration_ms = int((time.perf_counter() - started_clock) * 1000)
                execution.completed_at = datetime.now(timezone.utc)
                execution.state_snapshot = {
                    "completed_nodes": sorted(completed_nodes),
                    "node_outputs": redact_secrets(node_outputs),
                }
                db.commit()
                return execution

            completed_nodes.add(node.id)
            node_outputs[node.id] = outcome.get("output")

    execution.status = "completed"
    execution.current_step = "completed"
    execution.duration_ms = int((time.perf_counter() - started_clock) * 1000)
    execution.completed_at = datetime.now(timezone.utc)
    execution.output_payload = redact_secrets({"node_outputs": node_outputs})
    execution.state_snapshot = {
        "completed_nodes": sorted(completed_nodes),
        "node_outputs": redact_secrets(node_outputs),
    }
    record_audit_log(
        db,
        workspace_id=workspace.id,
        actor_user_id=actor_user_id,
        action="workflow.execution_completed",
        resource_type="execution",
        resource_id=str(execution.id),
        details={"workflow_id": str(workflow.id), "duration_ms": execution.duration_ms},
    )
    db.commit()
    db.refresh(execution)
    return execution
