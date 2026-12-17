"""Phase 2 tests: genuine MCP STDIO & Streamable HTTP protocol, custom AgentFlow MCP, GitHub MCP, and API integration."""

import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.models import MCPServer, User, Workspace
from app.mcp_core.client_manager import MCPClientManager, MCPServerSpec
from app.mcp_core.security import classify_tool_risk, validate_mcp_transport_target

REPO_ROOT = Path(__file__).resolve().parents[3]
AGENTFLOW_MCP_SCRIPT = str((REPO_ROOT / "mcp_servers" / "agentflow_mcp_server.py").resolve())
GITHUB_MCP_SCRIPT = str((REPO_ROOT / "mcp_servers" / "github_mcp_server.py").resolve())


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_mcp_transport_security_and_risk_classification() -> None:
    validate_mcp_transport_target("stdio", sys.executable, [AGENTFLOW_MCP_SCRIPT])
    validate_mcp_transport_target("streamable_http", "http://127.0.0.1:8101/mcp")

    with pytest.raises(ValueError):
        validate_mcp_transport_target("stdio", "bash", ["-c", "echo hi"])
    with pytest.raises(ValueError):
        validate_mcp_transport_target("stdio", sys.executable, ["script.py;rm -rf /"])
    with pytest.raises(ValueError):
        validate_mcp_transport_target("streamable_http", "http://169.254.169.254/latest/meta-data")
    with pytest.raises(ValueError):
        validate_mcp_transport_target("streamable_http", "file:///etc/passwd")

    assert classify_tool_risk("list_repositories") == "READ_ONLY"
    assert classify_tool_risk("get_execution_status") == "READ_ONLY"
    assert classify_tool_risk("create_issue") == "CONTROLLED_WRITE"
    assert classify_tool_risk("drop_database") == "RESTRICTED"


@pytest.mark.asyncio
async def test_agentflow_mcp_stdio_protocol_and_all_6_tools(tmp_path: Path) -> None:
    db_file = tmp_path / "mcp_stdio.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    with SessionLocal() as db:
        user = User(email="mcp@agentflow.dev", full_name="MCP Tester", auth_provider="local")
        db.add(user)
        db.flush()
        ws = Workspace(name="MCP WS", slug=f"mcp-ws-{uuid.uuid4().hex[:6]}", owner_id=user.id)
        db.add(ws)
        db.commit()
        ws_id = str(ws.id)
    engine.dispose()

    manager = MCPClientManager()
    spec = MCPServerSpec(
        transport="stdio",
        endpoint_or_command=sys.executable,
        args=[AGENTFLOW_MCP_SCRIPT, "--transport", "stdio"],
        env_vars={"AGENTFLOW_DATABASE_URL": db_url, "AGENTFLOW_WORKSPACE_ID": ws_id},
        timeout_seconds=20.0,
    )

    discovery = await manager.discover(spec)
    assert discovery.protocol_version
    tool_names = {t.name for t in discovery.tools}
    assert tool_names == {
        "create_workflow",
        "list_workflows",
        "execute_workflow",
        "get_execution_status",
        "pause_execution",
        "get_execution_report",
    }
    assert len(discovery.resources) >= 1
    assert len(discovery.prompts) >= 1

    health = await manager.health_check(spec)
    assert health.healthy is True

    # Schema validation failure check (missing required 'name')
    create_schema = next(t.input_schema for t in discovery.tools if t.name == "create_workflow")
    with pytest.raises(ValueError, match="schema validation"):
        await manager.call_tool(spec, "create_workflow", arguments={}, input_schema=create_schema)

    # 1. create_workflow
    created = await manager.call_tool(
        spec,
        "create_workflow",
        arguments={"name": "MCP Created Flow", "description": "Created over STDIO MCP"},
        input_schema=create_schema,
    )
    assert created.success is True
    wf_id = created.structured_output["id"]

    # 2. list_workflows
    listed = await manager.call_tool(spec, "list_workflows", arguments={})
    assert listed.success is True
    assert listed.structured_output["count"] == 1
    assert listed.structured_output["workflows"][0]["id"] == wf_id

    # 3. execute_workflow
    exec_res = await manager.call_tool(spec, "execute_workflow", arguments={"workflow_id": wf_id})
    assert exec_res.success is True
    ex_id = exec_res.structured_output["execution_id"]

    # 4. get_execution_status
    status_res = await manager.call_tool(spec, "get_execution_status", arguments={"execution_id": ex_id})
    assert status_res.success is True
    assert status_res.structured_output["status"] == "queued"

    # 5. pause_execution
    pause_res = await manager.call_tool(
        spec, "pause_execution", arguments={"execution_id": ex_id, "reason": "Operator pause"}
    )
    assert pause_res.success is True
    assert pause_res.structured_output["status"] == "paused"

    # 6. get_execution_report
    report_res = await manager.call_tool(spec, "get_execution_report", arguments={"execution_id": ex_id})
    assert report_res.success is True
    assert report_res.structured_output["status"] == "paused"
    assert len(report_res.structured_output["tasks"]) == 1


@pytest.mark.asyncio
async def test_streamable_http_mcp_protocol(tmp_path: Path) -> None:
    db_file = tmp_path / "mcp_http.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    with SessionLocal() as db:
        user = User(email="http@agentflow.dev", full_name="HTTP Tester", auth_provider="local")
        db.add(user)
        db.flush()
        ws = Workspace(name="HTTP WS", slug=f"http-ws-{uuid.uuid4().hex[:6]}", owner_id=user.id)
        db.add(ws)
        db.commit()
        ws_id = str(ws.id)
    engine.dispose()

    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, AGENTFLOW_MCP_SCRIPT, "--transport", "streamable-http", "--host", "127.0.0.1", "--port", str(port)],
        env={**dict(__import__("os").environ), "AGENTFLOW_DATABASE_URL": db_url, "AGENTFLOW_WORKSPACE_ID": ws_id},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        # Wait until local TCP port opens
        deadline = time.time() + 10.0
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.2)

        manager = MCPClientManager()
        spec = MCPServerSpec(
            transport="streamable_http",
            endpoint_or_command=f"http://127.0.0.1:{port}/mcp",
            timeout_seconds=15.0,
        )
        discovery = await manager.discover(spec)
        assert discovery.protocol_version
        assert "list_workflows" in {t.name for t in discovery.tools}

        res = await manager.call_tool(spec, "list_workflows", arguments={})
        assert res.success is True
        assert res.structured_output["count"] == 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.mark.asyncio
async def test_github_mcp_mock_mode_over_stdio() -> None:
    manager = MCPClientManager()
    spec = MCPServerSpec(
        transport="stdio",
        endpoint_or_command=sys.executable,
        args=[GITHUB_MCP_SCRIPT, "--transport", "stdio"],
        env_vars={"AGENTFLOW_FORCE_MOCK": "true"},
        timeout_seconds=15.0,
    )
    discovery = await manager.discover(spec)
    assert "list_repositories" in {t.name for t in discovery.tools}
    assert "create_issue" in {t.name for t in discovery.tools}

    repos = await manager.call_tool(spec, "list_repositories", arguments={"owner": "acme"})
    assert repos.success is True
    assert repos.structured_output["is_mock"] is True
    assert repos.structured_output["mode"] == "development_mock"


def test_mcp_hub_api_endpoints_and_credential_encryption(client: TestClient, db_session) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "hub@agentflow.dev",
            "password": "Password!234",
            "full_name": "Hub User",
            "workspace_name": "Hub Workspace",
        },
    ).json()
    headers = {
        "Authorization": f"Bearer {reg['access_token']}",
        "X-Workspace-ID": reg["workspaces"][0]["id"],
    }

    # Connect GitHub preset with a secret token -> verify encrypted at rest and never leaked in API
    gh_resp = client.post(
        "/api/v1/mcp/servers/connect-preset",
        headers=headers,
        json={
            "preset_id": "github-mcp",
            "credentials": {"GITHUB_TOKEN": "ghp_superSecretTokenValue12345"},
            "auto_discover": True,
        },
    )
    assert gh_resp.status_code == 201, gh_resp.text
    gh_body = gh_resp.json()
    assert gh_body["server"]["status"] == "connected"
    assert gh_body["server"]["has_credentials"] is True
    assert gh_body["server"]["is_mock"] is False
    assert "ghp_superSecretTokenValue12345" not in gh_resp.text
    assert len(gh_body["tools"]) >= 5

    # Verify DB encrypted_credentials does not store plaintext token
    srv_row = db_session.query(MCPServer).filter(MCPServer.id == uuid.UUID(gh_body["server"]["id"])).first()
    assert srv_row is not None
    assert srv_row.encrypted_credentials is not None
    assert "ghp_superSecretTokenValue12345" not in srv_row.encrypted_credentials

    # Connect mock GitHub preset without token -> clearly marked is_mock=True
    gh_mock_resp = client.post(
        "/api/v1/mcp/servers/connect-preset",
        headers=headers,
        json={"preset_id": "github-mcp", "name": "GitHub Mock Dev", "auto_discover": True},
    )
    assert gh_mock_resp.status_code == 201, gh_mock_resp.text
    mock_srv = gh_mock_resp.json()["server"]
    assert mock_srv["is_mock"] is True

    # Execute list_repositories on GitHub Mock Dev via API
    exec_resp = client.post(
        f"/api/v1/mcp/servers/{mock_srv['id']}/tools/list_repositories/execute",
        headers=headers,
        json={"arguments": {"owner": "demo-org", "limit": 2}},
    )
    assert exec_resp.status_code == 200, exec_resp.text
    exec_body = exec_resp.json()
    assert exec_body["success"] is True
    assert exec_body["structured_output"]["is_mock"] is True

    # Health check endpoint
    health_resp = client.post(f"/api/v1/mcp/servers/{mock_srv['id']}/health", headers=headers)
    assert health_resp.status_code == 200
    assert health_resp.json()["healthy"] is True

    # Workspace isolation: another user cannot access Hub Workspace servers
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "outsider@agentflow.dev", "password": "Password!234", "full_name": "Outsider"},
    ).json()
    outsider_headers = {
        "Authorization": f"Bearer {other['access_token']}",
        "X-Workspace-ID": other["workspaces"][0]["id"],
    }
    assert (
        client.get(f"/api/v1/mcp/servers/{mock_srv['id']}/tools", headers=outsider_headers).status_code == 404
    )
