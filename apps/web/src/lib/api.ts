export const DEFAULT_API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

const API_URL_KEY = "agentflow_api_url";

export function getApiBaseUrl(): string {
  if (typeof window === "undefined") return DEFAULT_API_BASE_URL;
  return localStorage.getItem(API_URL_KEY)?.replace(/\/$/, "") || DEFAULT_API_BASE_URL;
}

export function setApiBaseUrl(url: string | null): void {
  if (typeof window === "undefined") return;
  if (url && url.trim()) {
    localStorage.setItem(API_URL_KEY, url.trim().replace(/\/$/, ""));
  } else {
    localStorage.removeItem(API_URL_KEY);
  }
}

export const API_BASE_URL = DEFAULT_API_BASE_URL;

const TOKEN_KEY = "agentflow_token";
const WORKSPACE_KEY = "agentflow_workspace_id";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export function getStoredWorkspaceId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(WORKSPACE_KEY);
}

export function setStoredWorkspaceId(workspaceId: string | null): void {
  if (typeof window === "undefined") return;
  if (workspaceId) {
    localStorage.setItem(WORKSPACE_KEY, workspaceId);
  } else {
    localStorage.removeItem(WORKSPACE_KEY);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & { workspaceId?: string | null; skipAuth?: boolean } = {}
): Promise<T> {
  const { workspaceId, skipAuth, headers, ...rest } = options;
  const reqHeaders = new Headers(headers);
  if (!reqHeaders.has("Content-Type") && rest.body) {
    reqHeaders.set("Content-Type", "application/json");
  }

  if (!skipAuth) {
    const token = getStoredToken();
    if (token) {
      reqHeaders.set("Authorization", `Bearer ${token}`);
    }
    const activeWorkspace = workspaceId ?? getStoredWorkspaceId();
    if (activeWorkspace) {
      reqHeaders.set("X-Workspace-ID", activeWorkspace);
    }
  }

  const response = await fetch(`${getApiBaseUrl()}/api/v1${path}`, {
    ...rest,
    headers: reqHeaders,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const errBody = await response.json();
      if (typeof errBody?.detail === "string") {
        detail = errBody.detail;
      }
    } catch {
      // Ignore JSON parse failure
    }
    throw new ApiError(detail, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  auth_provider: string;
  is_active: boolean;
  preferences: Record<string, unknown>;
  created_at: string;
}

export interface WorkspaceOut {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  settings: Record<string, unknown>;
  created_at: string;
  role: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  auth_mode: string;
  user: UserOut;
  workspaces: WorkspaceOut[];
}

export interface AgentOut {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  agent_type: string;
  description: string;
  system_prompt: string;
  model_provider: string;
  model_name: string;
  temperature: number;
  max_steps: number;
  is_enabled: boolean;
  allowed_tools: string[];
  config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface WorkflowOut {
  id: string;
  workspace_id: string;
  name: string;
  description: string;
  source_prompt: string | null;
  version: number;
  status: string;
  definition: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MCPServerOut {
  id: string;
  workspace_id: string;
  name: string;
  provider: string;
  transport: string;
  endpoint_or_command: string;
  args: string[];
  status: string;
  protocol_version: string | null;
  capabilities: Record<string, unknown>;
  config: Record<string, unknown>;
  is_mock: boolean;
  has_credentials: boolean;
  last_health_check_at: string | null;
  last_error: string | null;
  tool_count: number;
  created_at: string;
}

export interface MCPToolOut {
  id: string;
  workspace_id: string;
  server_id: string;
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  risk_level: string;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface MCPDiscoveryResponse {
  server: MCPServerOut;
  tools: MCPToolOut[];
  resources: Array<Record<string, unknown>>;
  prompts: Array<Record<string, unknown>>;
}

export interface MCPHealthResponse {
  server_id: string;
  status: string;
  healthy: boolean;
  latency_ms: number;
  protocol_version: string | null;
  error: string | null;
}

export interface MCPToolExecuteResponse {
  tool_call_id: string;
  execution_id: string;
  server_name: string;
  tool_name: string;
  success: boolean;
  is_error: boolean;
  duration_ms: number;
  structured_output: unknown;
  content: Array<Record<string, unknown>>;
  error_message: string | null;
}

export interface MarketplaceEntry {
  id: string;
  name: string;
  provider: string;
  category: string;
  transport: string;
  description: string;
  auth_required: boolean;
  phase_status: string;
  tools_preview: string[];
}

export interface ExecutionOut {
  id: string;
  workspace_id: string;
  workflow_id: string | null;
  status: string;
  trigger_type: string;
  current_step: string | null;
  error_message: string | null;
  total_tokens: number;
  duration_ms: number | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ApprovalOut {
  id: string;
  workspace_id: string;
  execution_id: string;
  policy_classification: string;
  action_description: string;
  requested_permissions: Record<string, unknown>;
  status: string;
  decision_note: string | null;
  expires_at: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface MemoryOut {
  id: string;
  workspace_id: string;
  user_id: string | null;
  agent_id: string | null;
  category: string;
  memory_key: string;
  content: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface TraceOut {
  id: string;
  workspace_id: string;
  execution_id: string | null;
  trace_id: string;
  span_id: string;
  span_name: string;
  agent_name: string | null;
  model_provider: string | null;
  token_count: number;
  duration_ms: number;
  status: string;
  attributes: Record<string, unknown>;
  created_at: string;
}

export interface ScheduleOut {
  id: string;
  workspace_id: string;
  workflow_id: string;
  name: string;
  cron_expression: string;
  timezone: string;
  is_enabled: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  created_at: string;
}

export interface AuditLogOut {
  id: string;
  workspace_id: string | null;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  status: string;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface OverviewKPIs {
  total_agents: number;
  enabled_agents: number;
  total_workflows: number;
  connected_mcp_servers: number;
  total_executions: number;
  running_executions: number;
  pending_approvals: number;
  total_tokens_consumed: number;
  recent_executions: ExecutionOut[];
  recent_audit_logs: AuditLogOut[];
  daily_activity: Array<Record<string, unknown>>;
}

export interface MemberOut {
  id: string;
  workspace_id: string;
  user_id: string;
  role: string;
  user_email: string | null;
  user_full_name: string | null;
  created_at: string;
}
