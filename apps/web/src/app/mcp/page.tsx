"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Network,
  Play,
  Plus,
  RefreshCw,
  Store,
  Trash2,
  Wrench,
} from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import {
  apiFetch,
  MCPDiscoveryResponse,
  MCPHealthResponse,
  MCPServerOut,
  MCPToolExecuteResponse,
  MCPToolOut,
} from "@/lib/api";
import { formatDateTime } from "@/lib/utils";

export default function MCPIntegrationHubPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();

  const [showRegister, setShowRegister] = useState(false);
  const [name, setName] = useState("");
  const [transport, setTransport] = useState<"stdio" | "streamable_http">("streamable_http");
  const [endpointOrCommand, setEndpointOrCommand] = useState("");
  const [argsText, setArgsText] = useState("");
  const [bearerToken, setBearerToken] = useState("");
  const [registerError, setRegisterError] = useState<string | null>(null);

  const [selectedServerId, setSelectedServerId] = useState<string | null>(null);
  const [selectedTool, setSelectedTool] = useState<MCPToolOut | null>(null);
  const [toolArgsJson, setToolArgsJson] = useState("{}");
  const [execResult, setExecResult] = useState<MCPToolExecuteResponse | null>(null);
  const [execError, setExecError] = useState<string | null>(null);
  const [healthNote, setHealthNote] = useState<string | null>(null);

  const serversQuery = useQuery({
    queryKey: ["mcp-servers", activeWorkspace?.id],
    queryFn: () => apiFetch<MCPServerOut[]>("/mcp/servers"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const activeServer =
    serversQuery.data?.find((s) => s.id === selectedServerId) ?? serversQuery.data?.[0] ?? null;

  const toolsQuery = useQuery({
    queryKey: ["mcp-tools", activeWorkspace?.id, activeServer?.id],
    queryFn: () => apiFetch<MCPToolOut[]>(`/mcp/servers/${activeServer?.id}/tools`),
    enabled: Boolean(activeWorkspace?.id && activeServer?.id),
  });

  const registerMutation = useMutation({
    mutationFn: () =>
      apiFetch<MCPDiscoveryResponse>("/mcp/servers", {
        method: "POST",
        body: JSON.stringify({
          name,
          provider: "custom",
          transport,
          endpoint_or_command: endpointOrCommand,
          args: argsText
            .split(" ")
            .map((x) => x.trim())
            .filter(Boolean),
          credentials: bearerToken ? { BEARER_TOKEN: bearerToken } : {},
          auto_discover: true,
        }),
      }),
    onSuccess: (res) => {
      setRegisterError(null);
      setShowRegister(false);
      setName("");
      setEndpointOrCommand("");
      setArgsText("");
      setBearerToken("");
      setSelectedServerId(res.server.id);
      void queryClient.invalidateQueries({ queryKey: ["mcp-servers", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
    onError: (err) => setRegisterError(err instanceof Error ? err.message : "Failed to register server"),
  });

  const discoverMutation = useMutation({
    mutationFn: (serverId: string) =>
      apiFetch<MCPDiscoveryResponse>(`/mcp/servers/${serverId}/discover`, { method: "POST" }),
    onSuccess: (res) => {
      setHealthNote(
        `Discovered ${res.tools.length} tools via MCP protocol ${res.server.protocol_version ?? ""}`
      );
      void queryClient.invalidateQueries({ queryKey: ["mcp-servers", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["mcp-tools", activeWorkspace?.id, res.server.id] });
    },
    onError: (err) => setHealthNote(err instanceof Error ? err.message : "Discovery failed"),
  });

  const healthMutation = useMutation({
    mutationFn: (serverId: string) =>
      apiFetch<MCPHealthResponse>(`/mcp/servers/${serverId}/health`, { method: "POST" }),
    onSuccess: (res) => {
      setHealthNote(
        res.healthy
          ? `Healthy (${res.latency_ms}ms · MCP ${res.protocol_version ?? ""})`
          : `Unhealthy: ${res.error ?? "unknown error"}`
      );
      void queryClient.invalidateQueries({ queryKey: ["mcp-servers", activeWorkspace?.id] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (serverId: string) =>
      apiFetch<void>(`/mcp/servers/${serverId}`, { method: "DELETE" }),
    onSuccess: () => {
      setSelectedServerId(null);
      setSelectedTool(null);
      void queryClient.invalidateQueries({ queryKey: ["mcp-servers", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
  });

  const executeMutation = useMutation({
    mutationFn: () => {
      if (!activeServer || !selectedTool) throw new Error("Select a tool first");
      const parsed = JSON.parse(toolArgsJson || "{}");
      return apiFetch<MCPToolExecuteResponse>(
        `/mcp/servers/${activeServer.id}/tools/${selectedTool.name}/execute`,
        {
          method: "POST",
          body: JSON.stringify({ arguments: parsed }),
        }
      );
    },
    onSuccess: (res) => {
      setExecError(null);
      setExecResult(res);
      void queryClient.invalidateQueries({ queryKey: ["executions", activeWorkspace?.id] });
    },
    onError: (err) => {
      setExecResult(null);
      setExecError(err instanceof Error ? err.message : "Tool execution failed");
    },
  });

  const riskBadgeVariant = (risk: string) => {
    if (risk === "READ_ONLY") return "green";
    if (risk === "RESTRICTED") return "red";
    return "amber";
  };

  return (
    <AppShell
      title="MCP Integration Hub"
      subtitle="Register STDIO or Streamable HTTP MCP servers, negotiate capabilities, inspect schemas, and execute tools."
      actions={
        <div className="flex gap-2">
          <Link href="/marketplace">
            <Button size="sm" variant="outline">
              <Store className="h-3.5 w-3.5" />
              Marketplace
            </Button>
          </Link>
          <Button size="sm" onClick={() => setShowRegister((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            Register MCP Server
          </Button>
        </div>
      }
    >
      {showRegister ? (
        <Card>
          <CardHeader>
            <CardTitle>Register Custom MCP Server</CardTitle>
            <CardDescription>
              Credentials are encrypted at rest with Fernet and never exposed back to the browser.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                registerMutation.mutate();
              }}
              className="grid grid-cols-1 gap-3 md:grid-cols-2"
            >
              <Input
                required
                placeholder="Server name (e.g. Internal Docs MCP)"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <select
                value={transport}
                onChange={(e) => setTransport(e.target.value as "stdio" | "streamable_http")}
                className="h-9 rounded-lg border border-[#1E293B] bg-[#090D18] px-3 text-sm text-slate-100"
              >
                <option value="streamable_http">Streamable HTTP</option>
                <option value="stdio">STDIO Subprocess</option>
              </select>
              <Input
                required
                placeholder={
                  transport === "streamable_http"
                    ? "http://127.0.0.1:8101/mcp"
                    : "python (allowlisted executable)"
                }
                value={endpointOrCommand}
                onChange={(e) => setEndpointOrCommand(e.target.value)}
              />
              <Input
                placeholder={
                  transport === "stdio"
                    ? "Space-separated args (e.g. server.py --transport stdio)"
                    : "Optional Bearer Token (encrypted)"
                }
                value={transport === "stdio" ? argsText : bearerToken}
                onChange={(e) =>
                  transport === "stdio"
                    ? setArgsText(e.target.value)
                    : setBearerToken(e.target.value)
                }
              />
              {registerError ? (
                <div className="md:col-span-2 text-xs text-red-400">{registerError}</div>
              ) : null}
              <div className="md:col-span-2 flex gap-2">
                <Button type="submit" size="sm" disabled={registerMutation.isPending}>
                  {registerMutation.isPending ? "Connecting & Discovering..." : "Register & Discover"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setShowRegister(false)}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      {serversQuery.isLoading ? <LoadingState /> : null}
      {serversQuery.error ? (
        <ErrorState message={serversQuery.error.message} onRetry={() => void serversQuery.refetch()} />
      ) : null}

      {serversQuery.data && serversQuery.data.length === 0 ? (
        <EmptyState
          title="No MCP servers connected yet"
          description="Connect the AgentFlow Built-in MCP Server or GitHub MCP from the Marketplace, or register a custom MCP endpoint."
          action={
            <Link href="/marketplace">
              <Button size="sm">Open Integration Marketplace</Button>
            </Link>
          }
        />
      ) : null}

      {serversQuery.data && serversQuery.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-3">
            {serversQuery.data.map((srv) => (
              <Card
                key={srv.id}
                className={`cursor-pointer transition-colors ${
                  activeServer?.id === srv.id ? "border-[#3B82F6]" : "hover:border-slate-700"
                }`}
                onClick={() => {
                  setSelectedServerId(srv.id);
                  setSelectedTool(null);
                  setExecResult(null);
                  setHealthNote(null);
                }}
              >
                <CardHeader className="pb-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <Network className="h-4 w-4 shrink-0 text-[#3B82F6]" />
                      <CardTitle className="truncate">{srv.name}</CardTitle>
                    </div>
                    <div className="flex items-center gap-1">
                      {srv.is_mock ? <Badge variant="amber">Mock Mode</Badge> : null}
                      <Badge variant={srv.status === "connected" ? "green" : "red"}>
                        {srv.status}
                      </Badge>
                    </div>
                  </div>
                  <CardDescription>
                    {srv.transport} · {srv.tool_count} tools · MCP {srv.protocol_version ?? "—"}
                  </CardDescription>
                </CardHeader>
                <CardContent className="text-[11px] text-slate-400 flex items-center justify-between">
                  <span className="truncate font-mono">{srv.endpoint_or_command}</span>
                  <span className="shrink-0">{formatDateTime(srv.last_health_check_at)}</span>
                </CardContent>
              </Card>
            ))}
          </div>

          {activeServer ? (
            <div className="lg:col-span-2 space-y-4">
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle>{activeServer.name}</CardTitle>
                      <CardDescription>
                        Provider: {activeServer.provider} · Protocol: {activeServer.protocol_version ?? "Pending"}
                        {activeServer.has_credentials ? " · Encrypted credentials stored" : ""}
                      </CardDescription>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => healthMutation.mutate(activeServer.id)}
                        disabled={healthMutation.isPending}
                      >
                        <Activity className="h-3.5 w-3.5" />
                        Health Check
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => discoverMutation.mutate(activeServer.id)}
                        disabled={discoverMutation.isPending}
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        Re-Discover
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => deleteMutation.mutate(activeServer.id)}
                        disabled={deleteMutation.isPending}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-red-400" />
                      </Button>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  {healthNote ? (
                    <div className="rounded-lg border border-[#1E293B] bg-[#090D18] px-3 py-2 text-xs text-slate-300">
                      {healthNote}
                    </div>
                  ) : null}
                  {activeServer.last_error ? (
                    <div className="rounded-lg border border-red-500/30 bg-red-950/20 px-3 py-2 text-xs text-red-300">
                      Last Error: {activeServer.last_error}
                    </div>
                  ) : null}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <Wrench className="h-4 w-4 text-[#8B5CF6]" />
                    Discovered MCP Tools
                  </CardTitle>
                  <CardDescription>Click a tool to inspect its JSON schema and run a live MCP invocation.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-2">
                  {toolsQuery.isLoading ? <LoadingState label="Loading tools..." /> : null}
                  {(toolsQuery.data ?? []).map((tool) => (
                    <div
                      key={tool.id}
                      onClick={() => {
                        setSelectedTool(tool);
                        setToolArgsJson("{}");
                        setExecResult(null);
                        setExecError(null);
                      }}
                      className={`cursor-pointer rounded-lg border p-3 transition-colors ${
                        selectedTool?.id === tool.id
                          ? "border-[#3B82F6] bg-[#3B82F6]/10"
                          : "border-[#1E293B] bg-[#090D18] hover:border-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-white">{tool.name}</span>
                        <Badge variant={riskBadgeVariant(tool.risk_level)}>{tool.risk_level}</Badge>
                      </div>
                      <p className="mt-1 text-xs text-slate-400">{tool.description || "No description"}</p>
                    </div>
                  ))}
                </CardContent>
              </Card>

              {selectedTool ? (
                <Card>
                  <CardHeader>
                    <CardTitle>Execute Tool: {selectedTool.name}</CardTitle>
                    <CardDescription>
                      Arguments are validated against the tool JSON Schema before MCP dispatch.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <div className="rounded-lg border border-[#1E293B] bg-[#090D18] p-2.5">
                      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                        Input Schema
                      </div>
                      <pre className="overflow-x-auto text-[11px] text-slate-300">
                        {JSON.stringify(selectedTool.input_schema, null, 2)}
                      </pre>
                    </div>

                    <div className="space-y-1.5">
                      <label className="text-xs font-medium text-slate-300">Arguments (JSON)</label>
                      <Textarea
                        rows={4}
                        className="font-mono text-xs"
                        value={toolArgsJson}
                        onChange={(e) => setToolArgsJson(e.target.value)}
                      />
                    </div>

                    <Button
                      size="sm"
                      onClick={() => executeMutation.mutate()}
                      disabled={executeMutation.isPending}
                    >
                      <Play className="h-3.5 w-3.5" />
                      {executeMutation.isPending ? "Executing MCP Call..." : "Execute MCP Tool"}
                    </Button>

                    {execError ? (
                      <div className="rounded-lg border border-red-500/30 bg-red-950/20 p-3 text-xs text-red-300">
                        {execError}
                      </div>
                    ) : null}

                    {execResult ? (
                      <div className="rounded-lg border border-[#1E293B] bg-[#090D18] p-3 space-y-2">
                        <div className="flex items-center justify-between text-xs">
                          <Badge variant={execResult.success ? "green" : "red"}>
                            {execResult.success ? "Success" : "Error"}
                          </Badge>
                          <span className="text-slate-400">{execResult.duration_ms}ms</span>
                        </div>
                        <pre className="overflow-x-auto text-[11px] text-slate-200">
                          {JSON.stringify(execResult.structured_output ?? execResult.content, null, 2)}
                        </pre>
                      </div>
                    ) : null}
                  </CardContent>
                </Card>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
    </AppShell>
  );
}
