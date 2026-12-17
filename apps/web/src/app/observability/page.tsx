"use client";

import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, TraceOut } from "@/lib/api";
import { formatDateTime, formatDuration } from "@/lib/utils";

interface ObservabilityMetrics {
  trace_count: number;
  avg_latency_ms: number;
  total_tokens: number;
  error_traces: number;
  by_provider: Array<{ provider: string; spans: number; tokens: number }>;
  executions_by_status: Array<{ status: string; count: number }>;
}

export default function ObservabilityCenterPage() {
  const { activeWorkspace } = useAuth();

  const metricsQuery = useQuery({
    queryKey: ["obs-metrics", activeWorkspace?.id],
    queryFn: () => apiFetch<ObservabilityMetrics>("/observability/metrics"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const tracesQuery = useQuery({
    queryKey: ["obs-traces", activeWorkspace?.id],
    queryFn: () => apiFetch<TraceOut[]>("/observability/traces"),
    enabled: Boolean(activeWorkspace?.id),
  });

  return (
    <AppShell
      title="Observability Center"
      subtitle="Distributed OpenTelemetry traces, model provider token telemetry, and execution latency timelines."
    >
      {metricsQuery.isLoading || tracesQuery.isLoading ? <LoadingState /> : null}
      {metricsQuery.error ? (
        <ErrorState message={metricsQuery.error.message} onRetry={() => void metricsQuery.refetch()} />
      ) : null}

      {metricsQuery.data ? (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-slate-400">Trace Spans</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-semibold text-white">
                {metricsQuery.data.trace_count}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-slate-400">Avg Span Latency</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-semibold text-white">
                {metricsQuery.data.avg_latency_ms} ms
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-slate-400">Total Tokens</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-semibold text-white">
                {metricsQuery.data.total_tokens.toLocaleString()}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-slate-400">Error Spans</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-semibold text-white">
                {metricsQuery.data.error_traces}
              </CardContent>
            </Card>
          </div>

          {metricsQuery.data.by_provider.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Token Consumption by Provider</CardTitle>
                <CardDescription>Aggregated from persisted OpenTelemetry trace spans.</CardDescription>
              </CardHeader>
              <CardContent className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={metricsQuery.data.by_provider}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                    <XAxis dataKey="provider" stroke="#94A3B8" fontSize={12} />
                    <YAxis stroke="#94A3B8" fontSize={12} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#090D18",
                        borderColor: "#1E293B",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="tokens" fill="#8B5CF6" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          ) : null}
        </>
      ) : null}

      {tracesQuery.data && tracesQuery.data.length === 0 ? (
        <EmptyState
          title="No trace spans recorded"
          description="Agent reasoning and MCP tool spans are captured here during workflow execution."
        />
      ) : null}

      {tracesQuery.data && tracesQuery.data.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Execution Trace Timeline</CardTitle>
            <CardDescription>Secrets and PII are automatically redacted before persistence.</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#1E293B] text-slate-400">
                <tr>
                  <th className="py-2 pr-4 font-medium">Span</th>
                  <th className="py-2 pr-4 font-medium">Agent</th>
                  <th className="py-2 pr-4 font-medium">Provider</th>
                  <th className="py-2 pr-4 font-medium">Tokens</th>
                  <th className="py-2 pr-4 font-medium">Duration</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="py-2 font-medium">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E293B]">
                {tracesQuery.data.map((tr) => (
                  <tr key={tr.id}>
                    <td className="py-2 pr-4 font-medium text-slate-200">{tr.span_name}</td>
                    <td className="py-2 pr-4 text-slate-300">{tr.agent_name ?? "—"}</td>
                    <td className="py-2 pr-4 text-slate-400">{tr.model_provider ?? "—"}</td>
                    <td className="py-2 pr-4 text-slate-300">{tr.token_count}</td>
                    <td className="py-2 pr-4 text-slate-400">{formatDuration(tr.duration_ms)}</td>
                    <td className="py-2 pr-4">
                      <Badge variant={tr.status === "error" ? "red" : "green"}>{tr.status}</Badge>
                    </td>
                    <td className="py-2 text-slate-400">{formatDateTime(tr.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      ) : null}
    </AppShell>
  );
}
