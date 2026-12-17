"""Integration tests for Phase 1 auth, workspaces, RBAC, isolation, and dashboard endpoints."""

from fastapi.testclient import TestClient


def _register_user(client: TestClient, email: str, full_name: str, workspace_name: str | None = None) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password!234",
            "full_name": full_name,
            "workspace_name": workspace_name,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "AgentFlow AI"


def test_register_login_and_seeded_agents(client: TestClient) -> None:
    reg = _register_user(client, "alice@agentflow.dev", "Alice Vance", "Alpha Ops")
    token = reg["access_token"]
    ws_id = reg["workspaces"][0]["id"]
    assert reg["workspaces"][0]["role"] == "owner"

    headers = {"Authorization": f"Bearer {token}", "X-Workspace-ID": ws_id}

    # Verify 6 specialized agents are seeded automatically
    agents_resp = client.get("/api/v1/agents", headers=headers)
    assert agents_resp.status_code == 200
    agents = agents_resp.json()
    assert len(agents) == 6
    assert {a["agent_type"] for a in agents} == {
        "supervisor",
        "planner",
        "research",
        "execution",
        "verification",
        "recovery",
    }

    # Verify login works
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@agentflow.dev", "password": "Password!234"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["email"] == "alice@agentflow.dev"

    # Verify dashboard overview reflects seeded state
    overview_resp = client.get("/api/v1/dashboard/overview", headers=headers)
    assert overview_resp.status_code == 200
    overview = overview_resp.json()
    assert overview["total_agents"] == 6
    assert overview["enabled_agents"] == 6
    assert overview["total_executions"] == 0
    assert len(overview["recent_audit_logs"]) >= 1


def test_workspace_isolation_and_rbac(client: TestClient) -> None:
    alice = _register_user(client, "owner@agentflow.dev", "Owner User", "Workspace A")
    bob = _register_user(client, "bob@agentflow.dev", "Bob Viewer", "Workspace B")

    ws_a = alice["workspaces"][0]["id"]
    alice_headers = {"Authorization": f"Bearer {alice['access_token']}", "X-Workspace-ID": ws_a}
    bob_headers_targeting_a = {"Authorization": f"Bearer {bob['access_token']}", "X-Workspace-ID": ws_a}

    # Bob cannot access Workspace A before being invited
    assert client.get("/api/v1/agents", headers=bob_headers_targeting_a).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=bob_headers_targeting_a).status_code == 403

    # Owner invites Bob as viewer
    invite = client.post(
        "/api/v1/workspaces/current/members",
        headers=alice_headers,
        json={"email": "bob@agentflow.dev", "role": "viewer"},
    )
    assert invite.status_code == 201

    # Bob can now read Workspace A agents, but cannot create or mutate resources
    assert client.get("/api/v1/agents", headers=bob_headers_targeting_a).status_code == 200
    create_wf = client.post(
        "/api/v1/workflows",
        headers=bob_headers_targeting_a,
        json={"name": "Unauthorized WF"},
    )
    assert create_wf.status_code == 403

    # Owner can create workflow and update agent config
    owner_wf = client.post(
        "/api/v1/workflows",
        headers=alice_headers,
        json={"name": "Daily Triage", "description": "Phase 1 test workflow"},
    )
    assert owner_wf.status_code == 201
    assert owner_wf.json()["name"] == "Daily Triage"

    agents = client.get("/api/v1/agents", headers=alice_headers).json()
    first_agent_id = agents[0]["id"]
    patch_resp = client.patch(
        f"/api/v1/agents/{first_agent_id}",
        headers=alice_headers,
        json={"temperature": 0.35},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["temperature"] == 0.35
