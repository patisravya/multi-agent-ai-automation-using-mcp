"""Phase 4 tests: workflow schema validation, cycle/code rejection, NL generation, and versioning."""

from fastapi.testclient import TestClient

from app.workflows.schema import normalize_definition, validate_workflow_dag


def test_dag_validation_all_9_node_types_and_code_injection_block() -> None:
    raw = {
        "nodes": [
            {"id": "n1", "node_type": "trigger", "label": "Trigger"},
            {"id": "n2", "node_type": "input", "label": "Input"},
            {"id": "n3", "node_type": "parallel", "label": "Parallel Fanout"},
            {"id": "n4", "node_type": "agent", "label": "Research Agent"},
            {"id": "n5", "node_type": "mcp_tool", "label": "GitHub List"},
            {"id": "n6", "node_type": "conditional", "label": "Check Flag"},
            {"id": "n7", "node_type": "approval", "label": "Human Approval"},
            {"id": "n8", "node_type": "delay", "label": "Wait 5s"},
            {"id": "n9", "node_type": "output", "label": "Output"},
        ],
        "edges": [
            {"id": "e1", "source": "n1", "target": "n2"},
            {"id": "e2", "source": "n2", "target": "n3"},
            {"id": "e3", "source": "n3", "target": "n4"},
            {"id": "e4", "source": "n3", "target": "n5"},
            {"id": "e5", "source": "n4", "target": "n6"},
            {"id": "e6", "source": "n5", "target": "n6"},
            {"id": "e7", "source": "n6", "target": "n7"},
            {"id": "e8", "source": "n7", "target": "n8"},
            {"id": "e9", "source": "n8", "target": "n9"},
        ],
    }
    res = validate_workflow_dag(normalize_definition(raw))
    assert res.valid is True
    assert res.execution_order[0] == "n1"
    assert res.execution_order[-1] == "n9"
    assert ["n4", "n5"] in res.parallel_levels

    # Cycle detection
    cyclic = {
        "nodes": [
            {"id": "a", "node_type": "trigger", "label": "A"},
            {"id": "b", "node_type": "agent", "label": "B"},
        ],
        "edges": [
            {"id": "e1", "source": "a", "target": "b"},
            {"id": "e2", "source": "b", "target": "a"},
        ],
    }
    cyc_res = validate_workflow_dag(normalize_definition(cyclic))
    assert cyc_res.valid is False
    assert any("cycle" in e.lower() for e in cyc_res.errors)

    # Arbitrary code injection blocked
    injected = {
        "nodes": [
            {
                "id": "bad",
                "node_type": "agent",
                "label": "Bad",
                "config": {"expr": "__import__('os').system('whoami')"},
            }
        ],
        "edges": [],
    }
    inj_res = validate_workflow_dag(normalize_definition(injected))
    assert inj_res.valid is False
    assert any("Disallowed code-like expression" in e for e in inj_res.errors)


def test_nl_workflow_generation_and_versioning_api(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "wf@agentflow.dev",
            "password": "Password!234",
            "full_name": "WF Builder",
            "workspace_name": "WF Workspace",
        },
    ).json()
    headers = {
        "Authorization": f"Bearer {reg['access_token']}",
        "X-Workspace-ID": reg["workspaces"][0]["id"],
    }

    # Connect GitHub MCP so NL generator discovers create_issue & list_repositories
    conn = client.post(
        "/api/v1/mcp/servers/connect-preset",
        headers=headers,
        json={"preset_id": "github-mcp", "auto_discover": True},
    )
    assert conn.status_code == 201

    gen = client.post(
        "/api/v1/workflows/generate",
        headers=headers,
        json={
            "prompt": "Inspect GitHub repositories and create an issue for critical bugs",
            "name": "GitHub Triage Pipeline",
            "save": True,
            "force_mock": True,
        },
    )
    assert gen.status_code == 200, gen.text
    body = gen.json()
    assert body["validation"]["valid"] is True
    node_types = [n["node_type"] for n in body["definition"]["nodes"]]
    assert "trigger" in node_types
    assert "approval" in node_types  # Automatic approval gate before create_issue
    assert "mcp_tool" in node_types
    assert body["workflow"]["version"] == 1

    wf_id = body["workflow"]["id"]

    # Update workflow definition -> bumps version to 2
    updated_def = body["definition"]
    updated_def["nodes"][0]["label"] = "Updated Trigger"
    upd = client.put(
        f"/api/v1/workflows/{wf_id}",
        headers=headers,
        json={"definition": updated_def, "status": "active"},
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["version"] == 2
    assert upd.json()["status"] == "active"
