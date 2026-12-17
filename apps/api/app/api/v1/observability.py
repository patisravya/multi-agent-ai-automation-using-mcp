"""Observability Center endpoints for OpenTelemetry traces, token telemetry, and execution metrics."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_workspace_context
from app.core.security import redact_secrets
from app.db.models import Execution, Trace
from app.db.session import get_db
from app.schemas.common import TraceOut

router = APIRouter(prefix="/observability", tags=["Observability"])


@router.get("/traces", response_model=list[TraceOut])
def list_traces(
    execution_id: uuid.UUID | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[TraceOut]:
    query = db.query(Trace).filter(Trace.workspace_id == ctx.workspace.id)
    if execution_id is not None:
        query = query.filter(Trace.execution_id == execution_id)
    rows = query.order_by(Trace.created_at.desc()).limit(100).all()
    results: list[TraceOut] = []
    for t in rows:
        out = TraceOut.model_validate(t)
        out.attributes = redact_secrets(out.attributes)
        results.append(out)
    return results


@router.get("/metrics")
def get_observability_metrics(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wid = ctx.workspace.id
    trace_count = db.query(func.count(Trace.id)).filter(Trace.workspace_id == wid).scalar() or 0
    avg_latency = db.query(func.coalesce(func.avg(Trace.duration_ms), 0)).filter(Trace.workspace_id == wid).scalar() or 0
    total_tokens = db.query(func.coalesce(func.sum(Trace.token_count), 0)).filter(Trace.workspace_id == wid).scalar() or 0
    error_traces = (
        db.query(func.count(Trace.id)).filter(Trace.workspace_id == wid, Trace.status == "error").scalar() or 0
    )

    provider_rows = (
        db.query(Trace.model_provider, func.count(Trace.id), func.coalesce(func.sum(Trace.token_count), 0))
        .filter(Trace.workspace_id == wid)
        .group_by(Trace.model_provider)
        .all()
    )
    by_provider = [
        {"provider": p or "orchestrator", "spans": int(cnt), "tokens": int(tok)}
        for p, cnt, tok in provider_rows
    ]

    exec_rows = (
        db.query(Execution.status, func.count(Execution.id))
        .filter(Execution.workspace_id == wid)
        .group_by(Execution.status)
        .all()
    )
    executions_by_status = [{"status": s, "count": int(cnt)} for s, cnt in exec_rows]

    return {
        "trace_count": int(trace_count),
        "avg_latency_ms": round(float(avg_latency), 2),
        "total_tokens": int(total_tokens),
        "error_traces": int(error_traces),
        "by_provider": by_provider,
        "executions_by_status": executions_by_status,
    }
