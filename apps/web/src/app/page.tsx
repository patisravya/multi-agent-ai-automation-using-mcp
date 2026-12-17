"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Activity, Bot, CheckCircle2, Network, Play, Sparkles, Workflow } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, OverviewKPIs } from "@/lib/api";
import { formatDateTime, formatDuration } from "@/lib/utils";

export default function OverviewDashboardPage() {
  const { activeWorkspace } = useAuth();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["overview", activeWorkspace?.id],
    queryFn: () => apiFetch<OverviewKPIs>("/dashboard/overview"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const kpis = data
    ? [
        {
          label: "Active Agents",
          value: `${data.enabled_agents} / ${data.total_agents}`,
          icon: Bot,
          accent: "text-[#3B82F6]",
        },
        {
          label: "Workflows",
          value: String(data.total_workflows),
          icon: Workflow,
          accent: "text-[#8B5CF6]",
        },
        {
          label: "MCP Connections",
          value: String(data.connected_mcp_servers),
          icon: Network,
          accent: "text-emerald-400",
        },
        {
          label: "Pending Approvals",
          value: String(data.pending_approvals),
          icon: CheckCircle2,
          accent: "text-amber-400",
        },
      ]
    : [];

  const statusChartData = data
    ? [
        { name: "Agents", count: data.total_agents },
        { name: "Workflows", count: data.total_workflows },
        { name: "MCP Servers", count: data.connected_mcp_servers },
        { name: "Executions", count: data.total_executions },
        { name: "Approvals", count: data.pending_approvals },
      ]
    : [];

  return (
    <AppShell
      title="Overview Dashboard"
      subtitle={
        activeWorkspace
          ? `Workspace: ${activeWorkspace.name} · Role: ${activeWorkspace.role}`
          : "Real-time orchestration telemetry"
      }
      actions={
        <Link href="/playground">
          <Button size="sm">
            <Sparkles className="h-3.5 w-3.5" />
            Launch AI Playground
          </Button>
        </Link>
      }
    >
      {isLoading ? <LoadingState /> : null}
      {error ? <ErrorState message={error.message} onRetry={() => void refetch()} /> : null}

      {data ? (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {kpis.map((item) => {
              const Icon = item.icon;
              return (
                <Card key={item.label}>
                  <CardHeader className="flex flex-row items-center justify-between pb-2">
                    <CardTitle className="text-xs font-medium text-slate-400">{item.label}</CardTitle>
                    <Icon className={`h-4 w-4 ${item.accent}`} />
                  </CardHeader>
                  <CardContent>
                    <div className="text-2xl font-semibold text-white">{item.value}</div>
                  </CardContent>
                </Card>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle>Workspace Resource Distribution</CardTitle>
                <CardDescription>
                  Live PostgreSQL counts across agents, workflows, MCP connections, and runs.
                </CardDescription>
              </CardHeader>
              <CardContent className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={statusChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis dataKey="name" stroke="#94A3B8" fontSize={12} />
                    <YAxis stroke="#94A3B8" fontSize={12} allowDecimals={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#090D18",
                        borderColor: "#1E293B",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="count" fill="#3B82F6" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-[#8B5CF6]" />
                  Recent Audit Activity
                </CardTitle>
                <CardDescription>Immutable security & workspace events.</CardDescription>
              </CardHeader>
              <CardContent>
                {data.recent_audit_logs.length === 0 ? (
                  <EmptyState
                    title="No audit activity yet"
                    description="Actions taken in this workspace appear here."
                  />
                ) : (
                  <div className="space-y-2.5">
                    {data.recent_audit_logs.slice(0, 6).map((log) => (
                      <div
                        key={log.id}
                        className="flex items-center justify-between rounded-lg border border-[#1E293B] bg-[#090D18] px-3 py-2"
                      >
                        <div className="min-w-0">
                          <div className="truncate text-xs font-medium text-slate-200">{log.action}</div>
                          <div className="text-[11px] text-slate-400">{log.resource_type}</div>
                        </div>
                        <span className="shrink-0 text-[11px] text-slate-500">
                          {formatDateTime(log.created_at)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle>Recent Executions</CardTitle>
                <CardDescription>
                  Total tokens consumed: {data.total_tokens_consumed.toLocaleString()}
                </CardDescription>
              </div>
              <Link href="/executions">
                <Button variant="outline" size="sm">
                  <Play className="h-3.5 w-3.5" />
                  View All
                </Button>
              </Link>
            </CardHeader>
            <CardContent>
              {data.recent_executions.length === 0 ? (
                <EmptyState
                  title="No workflow executions recorded"
                  description="Create a workflow or launch an automation from AI Playground once orchestration is triggered."
                  action={
                    <Link href="/workflows/builder">
                      <Button size="sm" variant="outline">
                        Open Visual Workflow Builder
                      </Button>
                    </Link>
                  }
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#1E293B] text-slate-400">
                      <tr>
                        <th className="py-2 pr-4 font-medium">Execution ID</th>
                        <th className="py-2 pr-4 font-medium">Status</th>
                        <th className="py-2 pr-4 font-medium">Step</th>
                        <th className="py-2 pr-4 font-medium">Duration</th>
                        <th className="py-2 font-medium">Created</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1E293B]">
                      {data.recent_executions.map((ex) => (
                        <tr key={ex.id}>
                          <td className="py-2.5 pr-4 font-mono text-slate-300">{ex.id.slice(0, 8)}</td>
                          <td className="py-2.5 pr-4">
                            <Badge variant="blue">{ex.status}</Badge>
                          </td>
                          <td className="py-2.5 pr-4 text-slate-300">{ex.current_step ?? "—"}</td>
                          <td className="py-2.5 pr-4 text-slate-400">{formatDuration(ex.duration_ms)}</td>
                          <td className="py-2.5 text-slate-400">{formatDateTime(ex.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      ) : null}
    </AppShell>
  );
}
