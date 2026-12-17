"""Custom AgentFlow MCP Server exposing workflow and execution tools over genuine MCP."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure apps/api is importable when launched as a subprocess
API_ROOT = Path(__file__).resolve().parent.parent / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from mcp.server import MCPServer  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app.db.models import Execution, Task, Workflow, Workspace  # noqa: E402


def _get_session_factory() -> sessionmaker:
    db_url = os.environ.get("AGENTFLOW_DATABASE_URL") or os.environ.get(
        "DATABASE_URL", f"sqlite:///{(API_ROOT / 'agentflow_dev.db').as_posix()}"
    )
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args, future=True)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def _resolve_workspace_id(db: Session, workspace_id: str | None) -> uuid.UUID:
    raw = workspace_id or os.environ.get("AGENTFLOW_WORKSPACE_ID")
    if raw:
        return uuid.UUID(raw)
    ws = db.query(Workspace).order_by(Workspace.created_at.asc()).first()
    if ws is None:
        raise ValueError("No workspace found. Provide workspace_id or AGENTFLOW_WORKSPACE_ID.")
    return ws.id


mcp_server = MCPServer(
    name="agentflow-mcp",
    title="AgentFlow Built-in MCP Server",
    description="Genuine MCP server exposing AgentFlow AI workflow and execution control tools.",
    version="0.1.0",
)


@mcp_server.tool(
    name="create_workflow",
    description="Create a new workflow definition in the active AgentFlow workspace.",
)
def create_workflow(
    name: str,
    description: str = "",
    source_prompt: str | None = None,
    definition: dict[str, Any] | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    SessionFactory = _get_session_factory()
    with SessionFactory() as db:
        wid = _resolve_workspace_id(db, workspace_id)
        wf = Workflow(
            workspace_id=wid,
            name=name.strip(),
            description=description,
            source_prompt=source_prompt,
            definition=definition or {"nodes": [], "edges": []},
            status="draft",
            version=1,
        )
        db.add(wf)
        db.commit()
        db.refresh(wf)
        return {
            "id": str(wf.id),
            "workspace_id": str(wf.workspace_id),
            "name": wf.name,
            "status": wf.status,
            "version": wf.version,
        }


@mcp_server.tool(
    name="list_workflows",
    description="List workflows in the active AgentFlow workspace.",
)
def list_workflows(
    workspace_id: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    SessionFactory = _get_session_factory()
    with SessionFactory() as db:
        wid = _resolve_workspace_id(db, workspace_id)
        query = db.query(Workflow).filter(Workflow.workspace_id == wid)
        if status:
            query = query.filter(Workflow.status == status)
        rows = query.order_by(Workflow.updated_at.desc()).limit(50).all()
        return {
            "workspace_id": str(wid),
            "count": len(rows),
            "workflows": [
                {
                    "id": str(w.id),
                    "name": w.name,
                    "status": w.status,
                    "version": w.version,
                    "description": w.description,
                }
                for w in rows
            ],
        }


@mcp_server.tool(
    name="execute_workflow",
    description="Create and enqueue an execution record for a workflow.",
)
def execute_workflow(
    workflow_id: str,
    input_payload: dict[str, Any] | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    SessionFactory = _get_session_factory()
    with SessionFactory() as db:
        wid = _resolve_workspace_id(db, workspace_id)
        wf_uuid = uuid.UUID(workflow_id)
        wf = db.query(Workflow).filter(Workflow.id == wf_uuid, Workflow.workspace_id == wid).first()
        if wf is None:
            raise ValueError(f"Workflow {workflow_id} not found in workspace {wid}")

        now = datetime.now(timezone.utc)
        execution = Execution(
            workspace_id=wid,
            workflow_id=wf.id,
            status="queued",
            trigger_type="mcp",
            input_payload=input_payload or {},
            current_step="queued_via_mcp",
            started_at=now,
        )
        db.add(execution)
        db.flush()

        task = Task(
            workspace_id=wid,
            execution_id=execution.id,
            title=f"Initialize {wf.name}",
            status="pending",
            input_data=input_payload or {},
        )
        db.add(task)
        db.commit()
        db.refresh(execution)
        return {
            "execution_id": str(execution.id),
            "workflow_id": str(wf.id),
            "status": execution.status,
            "current_step": execution.current_step,
        }


@mcp_server.tool(
    name="get_execution_status",
    description="Retrieve the current status and step progress of a workflow execution.",
)
def get_execution_status(
    execution_id: str,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    SessionFactory = _get_session_factory()
    with SessionFactory() as db:
        wid = _resolve_workspace_id(db, workspace_id)
        ex_uuid = uuid.UUID(execution_id)
        ex = db.query(Execution).filter(Execution.id == ex_uuid, Execution.workspace_id == wid).first()
        if ex is None:
            raise ValueError(f"Execution {execution_id} not found in workspace {wid}")
        return {
            "execution_id": str(ex.id),
            "workflow_id": str(ex.workflow_id) if ex.workflow_id else None,
            "status": ex.status,
            "current_step": ex.current_step,
            "total_tokens": ex.total_tokens,
            "duration_ms": ex.duration_ms,
            "error_message": ex.error_message,
        }


@mcp_server.tool(
    name="pause_execution",
    description="Pause an active or queued workflow execution.",
)
def pause_execution(
    execution_id: str,
    reason: str = "Paused via MCP control plane",
    workspace_id: str | None = None,
) -> dict[str, Any]:
    SessionFactory = _get_session_factory()
    with SessionFactory() as db:
        wid = _resolve_workspace_id(db, workspace_id)
        ex_uuid = uuid.UUID(execution_id)
        ex = db.query(Execution).filter(Execution.id == ex_uuid, Execution.workspace_id == wid).first()
        if ex is None:
            raise ValueError(f"Execution {execution_id} not found in workspace {wid}")
        if ex.status in ("completed", "failed", "cancelled"):
            return {
                "execution_id": str(ex.id),
                "status": ex.status,
                "paused": False,
                "message": f"Cannot pause execution already in terminal state '{ex.status}'.",
            }
        ex.status = "paused"
        ex.current_step = reason[:160]
        db.commit()
        return {
            "execution_id": str(ex.id),
            "status": ex.status,
            "paused": True,
            "reason": reason,
        }


@mcp_server.tool(
    name="get_execution_report",
    description="Generate a structured summary report for a workflow execution including task states.",
)
def get_execution_report(
    execution_id: str,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    SessionFactory = _get_session_factory()
    with SessionFactory() as db:
        wid = _resolve_workspace_id(db, workspace_id)
        ex_uuid = uuid.UUID(execution_id)
        ex = db.query(Execution).filter(Execution.id == ex_uuid, Execution.workspace_id == wid).first()
        if ex is None:
            raise ValueError(f"Execution {execution_id} not found in workspace {wid}")
        tasks = db.query(Task).filter(Task.execution_id == ex.id).order_by(Task.created_at.asc()).all()
        return {
            "execution_id": str(ex.id),
            "workspace_id": str(ex.workspace_id),
            "workflow_id": str(ex.workflow_id) if ex.workflow_id else None,
            "status": ex.status,
            "trigger_type": ex.trigger_type,
            "current_step": ex.current_step,
            "total_tokens": ex.total_tokens,
            "duration_ms": ex.duration_ms,
            "output_payload": ex.output_payload,
            "tasks": [
                {
                    "id": str(t.id),
                    "title": t.title,
                    "status": t.status,
                    "retry_count": t.retry_count,
                }
                for t in tasks
            ],
        }


@mcp_server.resource("agentflow://server/capabilities")
def server_capabilities_resource() -> str:
    return json.dumps(
        {
            "server": "agentflow-mcp",
            "version": "0.1.0",
            "tools": [
                "create_workflow",
                "list_workflows",
                "execute_workflow",
                "get_execution_status",
                "pause_execution",
                "get_execution_report",
            ],
        }
    )


@mcp_server.prompt(name="automation_planning_prompt")
def automation_planning_prompt(goal: str) -> str:
    return (
        f"Plan an AgentFlow AI workflow for the following goal using available MCP tools: {goal}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run AgentFlow MCP Server")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8101)
    args = parser.parse_args()

    if args.transport == "streamable-http":
        import uvicorn

        app = mcp_server.streamable_http_app()
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    else:
        mcp_server.run(transport="stdio")


if __name__ == "__main__":
    main()
