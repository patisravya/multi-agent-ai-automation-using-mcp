"""Validated JSON schema and topological DAG validator for AgentFlow workflows."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Any, Literal

from pydantic import BaseModel, Field

NodeType = Literal[
    "trigger",
    "input",
    "agent",
    "mcp_tool",
    "conditional",
    "parallel",
    "approval",
    "delay",
    "output",
]

FORBIDDEN_CODE_PATTERN = re.compile(
    r"(__import__|eval\s*\(|exec\s*\(|subprocess|os\.system|popen\s*\(|compile\s*\()",
    re.IGNORECASE,
)


class RetryConfig(BaseModel):
    max_retries: int = Field(default=2, ge=0, le=10)
    backoff_seconds: float = Field(default=1.0, ge=0.0, le=300.0)
    timeout_seconds: int = Field(default=30, ge=1, le=3600)


class Position(BaseModel):
    x: float = 0.0
    y: float = 0.0


class WorkflowNodeSpec(BaseModel):
    id: str = Field(min_length=1, max_length=120)
    node_type: NodeType
    label: str = Field(min_length=1, max_length=160)
    position: Position = Field(default_factory=Position)
    config: dict[str, Any] = Field(default_factory=dict)
    retry_config: RetryConfig = Field(default_factory=RetryConfig)


class WorkflowEdgeSpec(BaseModel):
    id: str = Field(min_length=1, max_length=120)
    source: str = Field(min_length=1, max_length=120)
    target: str = Field(min_length=1, max_length=120)
    condition: str | None = Field(default=None, max_length=240)
    label: str | None = Field(default=None, max_length=120)


class WorkflowDefinition(BaseModel):
    schema_version: str = "1.0"
    nodes: list[WorkflowNodeSpec] = Field(default_factory=list)
    edges: list[WorkflowEdgeSpec] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorkflowValidationResult(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    execution_order: list[str] = Field(default_factory=list)
    parallel_levels: list[list[str]] = Field(default_factory=list)


def _scan_for_arbitrary_code(value: Any, path: str, errors: list[str]) -> None:
    if isinstance(value, str):
        if FORBIDDEN_CODE_PATTERN.search(value):
            errors.append(f"Disallowed code-like expression detected at {path}")
        return
    if isinstance(value, dict):
        for k, v in value.items():
            _scan_for_arbitrary_code(v, f"{path}.{k}", errors)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _scan_for_arbitrary_code(item, f"{path}[{idx}]", errors)


def normalize_definition(raw: dict[str, Any]) -> WorkflowDefinition:
    """Normalize XYFlow-shaped or canonical WorkflowDefinition dicts into validated schema."""
    raw_nodes = raw.get("nodes") or []
    raw_edges = raw.get("edges") or []

    norm_nodes: list[dict[str, Any]] = []
    for n in raw_nodes:
        if "node_type" in n and "label" in n:
            norm_nodes.append(n)
        else:
            data = n.get("data") or {}
            node_type = data.get("nodeType") or n.get("type") or "agent"
            if node_type not in (
                "trigger",
                "input",
                "agent",
                "mcp_tool",
                "conditional",
                "parallel",
                "approval",
                "delay",
                "output",
            ):
                node_type = "agent"
            norm_nodes.append(
                {
                    "id": str(n["id"]),
                    "node_type": node_type,
                    "label": str(data.get("label") or n.get("label") or n["id"]),
                    "position": n.get("position") or {"x": 0, "y": 0},
                    "config": data.get("config") or n.get("config") or {},
                    "retry_config": data.get("retry_config") or n.get("retry_config") or {},
                }
            )

    norm_edges: list[dict[str, Any]] = []
    for idx, e in enumerate(raw_edges):
        norm_edges.append(
            {
                "id": str(e.get("id") or f"edge-{idx + 1}"),
                "source": str(e["source"]),
                "target": str(e["target"]),
                "condition": e.get("condition"),
                "label": e.get("label"),
            }
        )

    return WorkflowDefinition.model_validate(
        {
            "schema_version": raw.get("schema_version", "1.0"),
            "nodes": norm_nodes,
            "edges": norm_edges,
            "metadata": raw.get("metadata") or {},
        }
    )


def validate_workflow_dag(definition: WorkflowDefinition) -> WorkflowValidationResult:
    """Validate workflow structure, reject code injection, detect cycles, and resolve DAG order."""
    errors: list[str] = []
    warnings: list[str] = []

    if not definition.nodes:
        errors.append("Workflow must contain at least one node.")
        return WorkflowValidationResult(valid=False, errors=errors)

    node_ids: set[str] = set()
    for node in definition.nodes:
        if node.id in node_ids:
            errors.append(f"Duplicate node id '{node.id}'.")
        node_ids.add(node.id)
        _scan_for_arbitrary_code(node.config, f"nodes.{node.id}.config", errors)

    adj: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = {nid: 0 for nid in node_ids}

    for edge in definition.edges:
        if edge.condition:
            _scan_for_arbitrary_code(edge.condition, f"edges.{edge.id}.condition", errors)
        if edge.source not in node_ids:
            errors.append(f"Edge '{edge.id}' references unknown source node '{edge.source}'.")
            continue
        if edge.target not in node_ids:
            errors.append(f"Edge '{edge.id}' references unknown target node '{edge.target}'.")
            continue
        if edge.source == edge.target:
            errors.append(f"Self-loop detected on node '{edge.source}'.")
            continue
        adj[edge.source].append(edge.target)
        indegree[edge.target] += 1

    # Kahn's topological sort by levels (supports parallel wave resolution)
    queue: deque[str] = deque(sorted(nid for nid, deg in indegree.items() if deg == 0))
    execution_order: list[str] = []
    parallel_levels: list[list[str]] = []

    while queue:
        level_size = len(queue)
        current_level: list[str] = []
        for _ in range(level_size):
            nid = queue.popleft()
            execution_order.append(nid)
            current_level.append(nid)
            for nxt in adj[nid]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)
        parallel_levels.append(current_level)

    if len(execution_order) != len(node_ids):
        errors.append("Workflow contains a cycle; cyclic graphs are not allowed.")

    if len(definition.nodes) > 1:
        connected = {e.source for e in definition.edges} | {e.target for e in definition.edges}
        orphans = sorted(node_ids - connected)
        if orphans:
            warnings.append(f"Disconnected node(s): {', '.join(orphans)}")

    if not any(n.node_type == "trigger" for n in definition.nodes):
        warnings.append("Workflow has no explicit 'trigger' node; manual execution will start from root nodes.")

    return WorkflowValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        execution_order=execution_order if len(errors) == 0 else [],
        parallel_levels=parallel_levels if len(errors) == 0 else [],
    )
