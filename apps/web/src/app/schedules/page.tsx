"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Play, Plus, Trash2 } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, ScheduleOut, WorkflowOut } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";

export default function AutomationSchedulerPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [workflowId, setWorkflowId] = useState("");
  const [cron, setCron] = useState("0 9 * * 1-5");
  const [tz, setTz] = useState("UTC");
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const schedulesQuery = useQuery({
    queryKey: ["schedules", activeWorkspace?.id],
    queryFn: () => apiFetch<ScheduleOut[]>("/schedules"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const workflowsQuery = useQuery({
    queryKey: ["workflows", activeWorkspace?.id],
    queryFn: () => apiFetch<WorkflowOut[]>("/workflows"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiFetch<ScheduleOut>("/schedules", {
        method: "POST",
        body: JSON.stringify({
          name,
          workflow_id: workflowId || workflowsQuery.data?.[0]?.id,
          cron_expression: cron,
          timezone: tz,
        }),
      }),
    onSuccess: () => {
      setErrMsg(null);
      setName("");
      setShowCreate(false);
      void queryClient.invalidateQueries({ queryKey: ["schedules", activeWorkspace?.id] });
    },
    onError: (err) => setErrMsg(err instanceof Error ? err.message : "Failed to create schedule"),
  });

  const toggleMutation = useMutation({
    mutationFn: (s: ScheduleOut) =>
      apiFetch<ScheduleOut>(`/schedules/${s.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_enabled: !s.is_enabled }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["schedules", activeWorkspace?.id] }),
  });

  const triggerMutation = useMutation({
    mutationFn: (id: string) => apiFetch(`/schedules/${id}/trigger`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["schedules", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["executions", activeWorkspace?.id] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/schedules/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["schedules", activeWorkspace?.id] }),
  });

  return (
    <AppShell
      title="Automation Scheduler"
      subtitle="Recurring Celery Beat cron schedules and timezone-aware workflow triggers."
      actions={
        <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-3.5 w-3.5" />
          New Schedule
        </Button>
      }
    >
      {showCreate ? (
        <Card>
          <CardHeader>
            <CardTitle>Create Recurring Schedule</CardTitle>
            <CardDescription>Attach a 5-field cron expression to a workspace workflow.</CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createMutation.mutate();
              }}
              className="grid grid-cols-1 gap-3 md:grid-cols-2"
            >
              <Input
                required
                placeholder="Schedule name (e.g. Weekday Morning Triage)"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <select
                value={workflowId || workflowsQuery.data?.[0]?.id || ""}
                onChange={(e) => setWorkflowId(e.target.value)}
                className="h-9 rounded-lg border border-[#1E293B] bg-[#090D18] px-3 text-xs text-slate-100"
              >
                {(workflowsQuery.data ?? []).map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} (v{w.version})
                  </option>
                ))}
              </select>
              <Input
                required
                placeholder="Cron expression (e.g. */15 * * * *)"
                value={cron}
                onChange={(e) => setCron(e.target.value)}
              />
              <Input placeholder="Timezone (e.g. UTC)" value={tz} onChange={(e) => setTz(e.target.value)} />
              {errMsg ? <div className="md:col-span-2 text-xs text-red-400">{errMsg}</div> : null}
              <div className="md:col-span-2 flex gap-2">
                <Button type="submit" size="sm" disabled={createMutation.isPending}>
                  Create Schedule
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={() => setShowCreate(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      {schedulesQuery.isLoading ? <LoadingState /> : null}
      {schedulesQuery.error ? (
        <ErrorState message={schedulesQuery.error.message} onRetry={() => void schedulesQuery.refetch()} />
      ) : null}

      {schedulesQuery.data && schedulesQuery.data.length === 0 ? (
        <EmptyState
          title="No scheduled workflows configured"
          description="Create a recurring cron schedule for any validated workflow."
        />
      ) : null}

      {schedulesQuery.data && schedulesQuery.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {schedulesQuery.data.map((s) => (
            <Card key={s.id}>
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <CalendarClock className="h-4 w-4 text-[#3B82F6]" />
                    <CardTitle>{s.name}</CardTitle>
                  </div>
                  <Badge variant={s.is_enabled ? "green" : "default"}>
                    {s.is_enabled ? "Active" : "Paused"}
                  </Badge>
                </div>
                <CardDescription>
                  Cron: <code className="text-slate-200">{s.cron_expression}</code> ({s.timezone})
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs text-slate-400">
                <div>
                  Last run: {formatDateTime(s.last_run_at)} · Next run: {formatDateTime(s.next_run_at)}
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => triggerMutation.mutate(s.id)}
                    disabled={triggerMutation.isPending}
                  >
                    <Play className="h-3.5 w-3.5 text-[#3B82F6]" />
                    Trigger Now
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => toggleMutation.mutate(s)}>
                    {s.is_enabled ? "Pause" : "Resume"}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => deleteMutation.mutate(s.id)}>
                    <Trash2 className="h-3.5 w-3.5 text-red-400" />
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : null}
    </AppShell>
  );
}
