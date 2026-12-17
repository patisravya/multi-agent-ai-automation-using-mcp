"""Phase 7 tests: security headers, rate limiting, repeated destructive action blocking, and cross-workspace isolation."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.services.policy_engine import PolicyEngine


def test_security_headers_present(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_rate_limit_middleware_returns_429() -> None:
    mini = FastAPI()
    mini.add_middleware(SecurityHeadersMiddleware)
    mini.add_middleware(RateLimitMiddleware, max_requests=3, window_seconds=60)

    @mini.post("/api/v1/auth/login")
    def _login() -> dict:
        return {"ok": True}

    with TestClient(mini) as c:
        for _ in range(3):
            assert c.post("/api/v1/auth/login").status_code == 200
        assert c.post("/api/v1/auth/login").status_code == 429


def test_repeated_destructive_action_guard() -> None:
    policy = PolicyEngine()
    decision = policy.evaluate_tool_action(
        tool_name="create_issue",
        risk_level="CONTROLLED_WRITE",
        pre_approved=True,
        recent_write_count=10,
        max_writes_per_execution=10,
    )
    assert decision.blocked is True
    assert decision.allowed is False
    assert "limit" in decision.reason.lower()


def test_cross_workspace_database_isolation_all_resources(client: TestClient) -> None:
    a = client.post(
        "/api/v1/auth/register",
        json={"email": "iso_a@agentflow.dev", "password": "Password!234", "full_name": "Iso A", "workspace_name": "WS A"},
    ).json()
    b = client.post(
        "/api/v1/auth/register",
        json={"email": "iso_b@agentflow.dev", "password": "Password!234", "full_name": "Iso B", "workspace_name": "WS B"},
    ).json()

    headers_a = {"Authorization": f"Bearer {a['access_token']}", "X-Workspace-ID": a["workspaces"][0]["id"]}
    headers_b_own = {"Authorization": f"Bearer {b['access_token']}", "X-Workspace-ID": b["workspaces"][0]["id"]}
    headers_b_targeting_a = {"Authorization": f"Bearer {b['access_token']}", "X-Workspace-ID": a["workspaces"][0]["id"]}

    wf_a = client.post(
        "/api/v1/workflows",
        headers=headers_a,
        json={"name": "Secret Workflow A"},
    ).json()

    # User B cannot access Workspace A with X-Workspace-ID
    for path in ("/workflows", "/executions", "/approvals", "/schedules", "/memories", "/observability/traces", "/audit-logs"):
        assert client.get(f"/api/v1{path}", headers=headers_b_targeting_a).status_code == 403

    # User B querying their own workspace cannot access Workspace A's workflow ID
    assert client.get(f"/api/v1/workflows/{wf_a['id']}", headers=headers_b_own).status_code == 404
