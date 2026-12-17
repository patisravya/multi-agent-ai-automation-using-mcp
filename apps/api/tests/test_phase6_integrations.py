"""Phase 6 tests: Gmail & Calendar MCP, scoped memory, scheduler, and OpenTelemetry observability."""

from fastapi.testclient import TestClient

from app.core.telemetry import log_structured, setup_opentelemetry


def test_gmail_and_gcalendar_mcp_presets_and_tools(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "p6mcp@agentflow.dev",
            "password": "Password!234",
            "full_name": "P6 User",
            "workspace_name": "P6 WS",
        },
    ).json()
    headers = {
        "Authorization": f"Bearer {reg['access_token']}",
        "X-Workspace-ID": reg["workspaces"][0]["id"],
    }

    gmail = client.post(
        "/api/v1/mcp/servers/connect-preset",
        headers=headers,
        json={"preset_id": "gmail-mcp", "auto_discover": True},
    )
    assert gmail.status_code == 201, gmail.text
    gmail_srv = gmail.json()["server"]
    assert gmail_srv["is_mock"] is True
    assert "search_messages" in {t["name"] for t in gmail.json()["tools"]}

    msg_res = client.post(
        f"/api/v1/mcp/servers/{gmail_srv['id']}/tools/search_messages/execute",
        headers=headers,
        json={"arguments": {"query": "in:inbox", "max_results": 2}},
    )
    assert msg_res.status_code == 200
    assert msg_res.json()["structured_output"]["is_mock"] is True

    gcal = client.post(
        "/api/v1/mcp/servers/connect-preset",
        headers=headers,
        json={"preset_id": "gcalendar-mcp", "auto_discover": True},
    )
    assert gcal.status_code == 201, gcal.text
    gcal_srv = gcal.json()["server"]
    assert "list_events" in {t["name"] for t in gcal.json()["tools"]}

    evt_res = client.post(
        f"/api/v1/mcp/servers/{gcal_srv['id']}/tools/list_events/execute",
        headers=headers,
        json={"arguments": {"max_results": 3}},
    )
    assert evt_res.status_code == 200
    assert evt_res.json()["structured_output"]["is_mock"] is True


def test_scoped_memory_pii_guard_and_user_isolation(client: TestClient) -> None:
    alice = client.post(
        "/api/v1/auth/register",
        json={"email": "mem_a@agentflow.dev", "password": "Password!234", "full_name": "Alice", "workspace_name": "Shared WS"},
    ).json()
    bob = client.post(
        "/api/v1/auth/register",
        json={"email": "mem_b@agentflow.dev", "password": "Password!234", "full_name": "Bob"},
    ).json()

    ws_id = alice["workspaces"][0]["id"]
    alice_headers = {"Authorization": f"Bearer {alice['access_token']}", "X-Workspace-ID": ws_id}
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}", "X-Workspace-ID": ws_id}

    # Invite Bob to Shared WS
    client.post(
        "/api/v1/workspaces/current/members",
        headers=alice_headers,
        json={"email": "mem_b@agentflow.dev", "role": "operator"},
    )

    # Sensitive token/SSN storage refused
    bad_mem = client.post(
        "/api/v1/memories",
        headers=alice_headers,
        json={"category": "user_preference", "memory_key": "api", "content": "my key is sk-secretToken1234567890"},
    )
    assert bad_mem.status_code == 400

    # User-scoped memory created by Alice is invisible to Bob
    user_mem = client.post(
        "/api/v1/memories",
        headers=alice_headers,
        json={"category": "user_preference", "scope": "user", "memory_key": "tone", "content": "Concise technical summaries"},
    )
    assert user_mem.status_code == 201

    # Workspace-shared memory is visible to both
    ws_mem = client.post(
        "/api/v1/memories",
        headers=alice_headers,
        json={"category": "agent_memory", "scope": "workspace", "memory_key": "repo_branch", "content": "Always target main"},
    )
    assert ws_mem.status_code == 201

    bob_mems = client.get("/api/v1/memories?q=Concise", headers=bob_headers).json()
    assert len(bob_mems) == 0

    bob_shared = client.get("/api/v1/memories?q=main", headers=bob_headers).json()
    assert len(bob_shared) == 1

    # Alice deletes her memory
    del_resp = client.delete(f"/api/v1/memories/{user_mem.json()['id']}", headers=alice_headers)
    assert del_resp.status_code == 204


def test_scheduler_and_observability_telemetry(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "sched@agentflow.dev", "password": "Password!234", "full_name": "Sched User", "workspace_name": "Sched WS"},
    ).json()
    headers = {
        "Authorization": f"Bearer {reg['access_token']}",
        "X-Workspace-ID": reg["workspaces"][0]["id"],
    }

    wf = client.post(
        "/api/v1/workflows",
        headers=headers,
        json={
            "name": "Scheduled Digest",
            "definition": {
                "nodes": [
                    {"id": "t1", "node_type": "trigger", "label": "Cron"},
                    {"id": "a1", "node_type": "agent", "label": "Synthesize"},
                    {"id": "o1", "node_type": "output", "label": "Done"},
                ],
                "edges": [
                    {"id": "e1", "source": "t1", "target": "a1"},
                    {"id": "e2", "source": "a1", "target": "o1"},
                ],
            },
        },
    ).json()

    # Invalid cron rejected
    bad_sched = client.post(
        "/api/v1/schedules",
        headers=headers,
        json={"workflow_id": wf["id"], "name": "Bad", "cron_expression": "invalid cron"},
    )
    assert bad_sched.status_code == 400

    sched = client.post(
        "/api/v1/schedules",
        headers=headers,
        json={"workflow_id": wf["id"], "name": "Every 15m", "cron_expression": "*/15 * * * *"},
    )
    assert sched.status_code == 201
    sched_id = sched.json()["id"]

    # Trigger scheduled execution now
    trig = client.post(f"/api/v1/schedules/{sched_id}/trigger", headers=headers)
    assert trig.status_code == 200
    assert trig.json()["status"] == "completed"
    assert trig.json()["trigger_type"] == "schedule"

    # Observability metrics & traces capture span
    obs = client.get("/api/v1/observability/metrics", headers=headers).json()
    assert obs["trace_count"] >= 1
    assert obs["total_tokens"] >= 1

    traces = client.get("/api/v1/observability/traces", headers=headers).json()
    assert len(traces) >= 1

    # OpenTelemetry tracer & structured redacted logger
    tracer = setup_opentelemetry()
    assert tracer is not None
    log_line = log_structured("test.event", api_key="nvapi-secret1234567890")
    assert "nvapi-secret1234567890" not in log_line
    assert "[REDACTED]" in log_line
