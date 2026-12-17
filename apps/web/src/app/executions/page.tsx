"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { StopCircle } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, ExecutionOut } from "@/lib/api";
import { formatDateTime, formatDuration } from "@/lib/utils";

export default function ExecutionMonitoringPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["executions", activeWorkspace?.id],
    queryFn: () => apiFetch<ExecutionOut[]>("/executions"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const cancelMutation = useMutation({
    mutationFn: (id: string) => apiFetch(`/executions/${id}/cancel`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["executions", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
  });

  const detailQuery = useQuery({
    queryKey: ["execution-detail", activeWorkspace?.id, selectedId],
    queryFn: () => apiFetch<Record<string, unknown>>(`/executions/${selectedId}`),
    enabled: Boolean(activeWorkspace?.id && selectedId),
  });

  return (
    <AppShell
      title="Execution Monitoring"
      subtitle="Live and historical workflow execution state, agent tasks, MCP tool calls, and traces."
    >
      {isLoading ? <LoadingState /> : null}
      {error ? <ErrorState message={error.message} onRetry={() => void refetch()} /> : null}

      {data && data.length === 0 ? (
        <EmptyState
          title="No executions recorded yet"
          description="Run an orchestration in AI Playground or invoke an MCP tool to see persisted executions."
        />
      ) : null}

      {data && data.length > 0 ? (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Execution History</CardTitle>
              <CardDescription>Click a row to inspect tasks, MCP tool calls, approvals, and trace spans.</CardDescription>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#1E293B] text-slate-400">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Execution ID</th>
                    <th className="py-2 pr-4 font-medium">Trigger</th>
                    <th className="py-2 pr-4 font-medium">Status</th>
                    <th className="py-2 pr-4 font-medium">Current Step</th>
                    <th className="py-2 pr-4 font-medium">Tokens</th>
                    <th className="py-2 pr-4 font-medium">Duration</th>
                    <th className="py-2 pr-4 font-medium">Started</th>
                    <th className="py-2 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1E293B]">
                  {data.map((ex) => (
                    <tr
                      key={ex.id}
                      onClick={() => setSelectedId(ex.id)}
                      className={`cursor-pointer transition-colors hover:bg-[#090D18]/70 ${
                        selectedId === ex.id ? "bg-[#3B82F6]/10" : ""
                      }`}
                    >
                      <td className="py-2.5 pr-4 font-mono text-slate-300">{ex.id.slice(0, 8)}</td>
                      <td className="py-2.5 pr-4 text-slate-400">{ex.trigger_type}</td>
                      <td className="py-2.5 pr-4">
                        <Badge
                          variant={
                            ex.status === "completed"
                              ? "green"
                              : ex.status === "awaiting_approval"
                                ? "amber"
                                : ex.status === "failed" || ex.status === "blocked" || ex.status === "cancelled"
                                  ? "red"
                                  : "blue"
                          }
                        >
                          {ex.status}
                        </Badge>
                      </td>
                      <td className="py-2.5 pr-4 text-slate-300">{ex.current_step ?? "—"}</td>
                      <td className="py-2.5 pr-4 text-slate-300">{ex.total_tokens}</td>
                      <td className="py-2.5 pr-4 text-slate-400">{formatDuration(ex.duration_ms)}</td>
                      <td className="py-2.5 pr-4 text-slate-400">{formatDateTime(ex.started_at ?? ex.created_at)}</td>
                      <td className="py-2.5">
                        {["pending", "running", "queued", "awaiting_approval", "paused"].includes(ex.status) ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={(e) => {
                              e.stopPropagation();
                              cancelMutation.mutate(ex.id);
                            }}
                          >
                            <StopCircle className="h-3.5 w-3.5 text-red-400" />
                            Cancel
                          </Button>
                        ) : (
                          <span className="text-slate-500">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>

          {selectedId && detailQuery.data ? (
            <Card>
              <CardHeader>
                <CardTitle>Execution Inspector ({selectedId.slice(0, 8)})</CardTitle>
              </CardHeader>
              <CardContent>
                <pre className="max-h-96 overflow-auto rounded-lg border border-[#1E293B] bg-[#090D18] p-3 text-[11px] text-slate-300">
                  {JSON.stringify(detailQuery.data, null, 2)}
                </pre>
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}
    </AppShell>
  );
}
