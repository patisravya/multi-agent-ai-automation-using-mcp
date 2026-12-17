"""Phase 5 tests: workflow execution engine, approval pause/resume, expiration, cancellation, and worker restart safety."""

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db.models import Approval, Execution, Workspace
from app.workflows.executor import reconcile_interrupted_executions


def test_workflow_execution_approval_pause_and_resume(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "exec5@agentflow.dev",
            "password": "Password!234",
            "full_name": "Exec Owner",
            "workspace_name": "Phase5 WS",
        },
    ).json()
    headers = {
        "Authorization": f"Bearer {reg['access_token']}",
        "X-Workspace-ID": reg["workspaces"][0]["id"],
    }

    # Connect GitHub Mock MCP server
    conn = client.post(
        "/api/v1/mcp/servers/connect-preset",
        headers=headers,
        json={"preset_id": "github-mcp", "name": "GitHub MCP", "auto_discover": True},
    )
    assert conn.status_code == 201

    # Create workflow with READ_ONLY read + CONTROLLED_WRITE create_issue (gated) + output
    wf_resp = client.post(
        "/api/v1/workflows",
        headers=headers,
        json={
            "name": "Gated GitHub Issue Flow",
            "definition": {
                "nodes": [
                    {"id": "t1", "node_type": "trigger", "label": "Start"},
                    {
                        "id": "r1",
                        "node_type": "mcp_tool",
                        "label": "List Repos",
                        "config": {"server_name": "GitHub MCP", "tool_name": "list_repositories", "arguments": {"limit": 2}},
                    },
                    {
                        "id": "w1",
                        "node_type": "mcp_tool",
                        "label": "Create Issue",
                        "config": {
                            "server_name": "GitHub MCP",
                            "tool_name": "create_issue",
                            "arguments": {"owner": "acme", "repo": "core", "title": "Approved Bug"},
                        },
                    },
                    {"id": "out1", "node_type": "output", "label": "Report"},
                ],
                "edges": [
                    {"id": "e1", "source": "t1", "target": "r1"},
                    {"id": "e2", "source": "r1", "target": "w1"},
                    {"id": "e3", "source": "w1", "target": "out1"},
                ],
            },
        },
    )
    assert wf_resp.status_code == 201, wf_resp.text
    wf_id = wf_resp.json()["id"]

    # Execute -> runs t1 & r1, pauses at w1 requiring approval
    exec_resp = client.post(
        f"/api/v1/workflows/{wf_id}/execute",
        headers=headers,
        json={"input_payload": {"env": "staging"}, "force_mock": True},
    )
    assert exec_resp.status_code == 200, exec_resp.text
    ex_body = exec_resp.json()
    assert ex_body["status"] == "awaiting_approval"
    ex_id = ex_body["id"]

    approvals = client.get("/api/v1/approvals", headers=headers).json()
    assert len(approvals) == 1
    assert approvals[0]["status"] == "pending"
    assert approvals[0]["policy_classification"] == "CONTROLLED_WRITE"
    ap_id = approvals[0]["id"]

    # Approve -> resumes workflow from paused node, executes create_issue, completes!
    approve_resp = client.post(
        f"/api/v1/approvals/{ap_id}/approve",
        headers=headers,
        json={"decision_note": "Looks safe to create issue"},
    )
    assert approve_resp.status_code == 200, approve_resp.text
    assert approve_resp.json()["approval"]["status"] == "approved"
    assert approve_resp.json()["resumed_execution_status"] == "completed"

    detail = client.get(f"/api/v1/executions/{ex_id}", headers=headers).json()
    assert detail["execution"]["status"] == "completed"
    assert len(detail["tool_calls"]) == 2


def test_approval_rejection_expiration_and_worker_restart_safety(client: TestClient, db_session) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "safety@agentflow.dev",
            "password": "Password!234",
            "full_name": "Safety Officer",
            "workspace_name": "Safety WS",
        },
    ).json()
    ws_id = uuid.UUID(reg["workspaces"][0]["id"])
    headers = {
        "Authorization": f"Bearer {reg['access_token']}",
        "X-Workspace-ID": str(ws_id),
    }

    # Simulate an unfinished running execution left behind by a crashed worker
    crashed_exec = Execution(
        workspace_id=ws_id,
        status="running",
        trigger_type="workflow_manual",
        current_step="node-3",
    )
    db_session.add(crashed_exec)
    db_session.commit()

    count = reconcile_interrupted_executions(db_session)
    assert count == 1
    db_session.refresh(crashed_exec)
    assert crashed_exec.status == "interrupted"
    assert crashed_exec.status != "completed"

    # Test approval expiration
    ex2 = Execution(workspace_id=ws_id, status="awaiting_approval", trigger_type="workflow_manual")
    db_session.add(ex2)
    db_session.flush()
    expired_ap = Approval(
        workspace_id=ws_id,
        execution_id=ex2.id,
        policy_classification="CONTROLLED_WRITE",
        action_description="Expired action",
        status="pending",
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    reject_ap = Approval(
        workspace_id=ws_id,
        execution_id=ex2.id,
        policy_classification="CONTROLLED_WRITE",
        action_description="Rejectable action",
        status="pending",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    db_session.add_all([expired_ap, reject_ap])
    db_session.commit()

    exp_resp = client.post(
        f"/api/v1/approvals/{expired_ap.id}/approve",
        headers=headers,
        json={},
    )
    assert exp_resp.status_code == 410

    rej_resp = client.post(
        f"/api/v1/approvals/{reject_ap.id}/reject",
        headers=headers,
        json={"decision_note": "Denied by reviewer"},
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "rejected"

    cancel_resp = client.post(f"/api/v1/executions/{ex2.id}/cancel", headers=headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
