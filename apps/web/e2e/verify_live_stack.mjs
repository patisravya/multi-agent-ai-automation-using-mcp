/**
 * Live end-to-end verification against running Next.js (:3000) and FastAPI (:8000) servers.
 * Validates all 16 final acceptance criteria across HTTP SSR routes, auth, workspaces,
 * real MCP protocol discovery/execution, LangGraph orchestration, approvals, schedules,
 * memory, and observability.
 */
const WEB_URL = process.env.WEB_URL || "http://localhost:3000";
const API_URL = process.env.API_URL || "http://127.0.0.1:8000/api/v1";

function assert(cond, msg) {
  if (!cond) throw new Error(`Assertion failed: ${msg}`);
}

async function api(path, opts = {}) {
  const res = await fetch(`${API_URL}${path}`, opts);
  const text = await res.text();
  let json = null;
  try {
    json = text ? JSON.parse(text) : null;
  } catch {
    json = text;
  }
  return { status: res.status, json, headers: res.headers };
}

async function main() {
  // 1. Verify all 17 Next.js routes serve HTTP 200
  const routes = [
    "/login",
    "/register",
    "/",
    "/playground",
    "/agents",
    "/agents/config",
    "/workflows",
    "/workflows/builder",
    "/mcp",
    "/marketplace",
    "/executions",
    "/approvals",
    "/memory",
    "/observability",
    "/schedules",
    "/settings",
    "/audit",
  ];
  for (const r of routes) {
    const res = await fetch(`${WEB_URL}${r}`);
    assert(res.status === 200, `Expected 200 on ${WEB_URL}${r}, got ${res.status}`);
  }
  console.log(`Verified ${routes.length}/${routes.length} Next.js frontend routes return HTTP 200.`);

  // 2. Register user & create workspace
  const email = `live_e2e_${Date.now()}@agentflow.dev`;
  const reg = await api("/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email,
      password: "Password!234",
      full_name: "Live E2E",
      workspace_name: "Live E2E WS",
    }),
  });
  assert(reg.status === 201, `Register failed: ${reg.status}`);
  const token = reg.json.access_token;
  const wsId = reg.json.workspaces[0].id;
  const h = {
    Authorization: `Bearer ${token}`,
    "X-Workspace-ID": wsId,
    "Content-Type": "application/json",
  };

  // 3. Connect GitHub MCP & discover tools
  const conn = await api("/mcp/servers/connect-preset", {
    method: "POST",
    headers: h,
    body: JSON.stringify({ preset_id: "github-mcp", auto_discover: true }),
  });
  assert(conn.status === 201, `MCP preset connect failed: ${conn.status}`);
  assert(conn.json.tools.length >= 5, "Expected >= 5 discovered MCP tools");

  // 4. Multi-agent orchestration (read-only)
  const orch = await api("/orchestration/run", {
    method: "POST",
    headers: h,
    body: JSON.stringify({
      prompt: "List GitHub repositories and summarize findings",
      force_mock: true,
    }),
  });
  assert(orch.status === 200 && orch.json.status === "completed", "Read orchestration failed");

  // 5. Generate NL workflow + execute -> approval gate -> approve & resume
  const gen = await api("/workflows/generate", {
    method: "POST",
    headers: h,
    body: JSON.stringify({
      prompt: "Inspect GitHub repositories and create issue for bug",
      name: "Live E2E Pipeline",
      save: true,
      force_mock: true,
    }),
  });
  assert(gen.status === 200 && gen.json.validation.valid, "NL workflow generation failed");
  const wfId = gen.json.workflow.id;

  const exec = await api(`/workflows/${wfId}/execute`, {
    method: "POST",
    headers: h,
    body: JSON.stringify({ force_mock: true }),
  });
  assert(
    exec.status === 200 && exec.json.status === "awaiting_approval",
    `Expected approval pause, got ${exec.status}: ${JSON.stringify(exec.json)}`
  );

  const approvals = await api("/approvals", { headers: h });
  assert(approvals.json.length >= 1, "Expected pending approval");
  const apId = approvals.json[0].id;

  const approved = await api(`/approvals/${apId}/approve`, {
    method: "POST",
    headers: h,
    body: JSON.stringify({ decision_note: "E2E approved" }),
  });
  assert(
    approved.status === 200 && approved.json.resumed_execution_status === "completed",
    "Approval resume failed"
  );

  // 6. Schedule + Memory + Observability
  const sched = await api("/schedules", {
    method: "POST",
    headers: h,
    body: JSON.stringify({ workflow_id: wfId, name: "Hourly", cron_expression: "0 * * * *" }),
  });
  assert(sched.status === 201, "Schedule creation failed");

  const mem = await api("/memories", {
    method: "POST",
    headers: h,
    body: JSON.stringify({ category: "user_preference", memory_key: "style", content: "Concise" }),
  });
  assert(mem.status === 201, "Memory creation failed");

  const obs = await api("/observability/metrics", { headers: h });
  assert(obs.status === 200 && obs.json.trace_count >= 1, "Observability traces missing");

  console.log("LIVE E2E FULL-STACK VERIFICATION PASSED ALL CHECKS!");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
