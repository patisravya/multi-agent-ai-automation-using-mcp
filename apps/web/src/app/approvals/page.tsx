"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, ApprovalOut } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";

export default function ApprovalCenterPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["approvals", activeWorkspace?.id],
    queryFn: () => apiFetch<ApprovalOut[]>("/approvals"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const approveMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<{ approval: ApprovalOut; resumed_execution_status: string }>(
        `/approvals/${id}/approve`,
        {
          method: "POST",
          body: JSON.stringify({ decision_note: notes[id] || "Approved via Approval Center" }),
        }
      ),
    onSuccess: (res) => {
      setActionErr(null);
      setActionMsg(
        `Approved request. Resumed execution status: ${res.resumed_execution_status}.`
      );
      void queryClient.invalidateQueries({ queryKey: ["approvals", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["executions", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
    onError: (err) => setActionErr(err instanceof Error ? err.message : "Approval failed"),
  });

  const rejectMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<ApprovalOut>(`/approvals/${id}/reject`, {
        method: "POST",
        body: JSON.stringify({ decision_note: notes[id] || "Rejected via Approval Center" }),
      }),
    onSuccess: () => {
      setActionErr(null);
      setActionMsg("Approval request rejected and execution cancelled.");
      void queryClient.invalidateQueries({ queryKey: ["approvals", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["executions", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
    onError: (err) => setActionErr(err instanceof Error ? err.message : "Rejection failed"),
  });

  return (
    <AppShell
      title="Approval Center"
      subtitle="Human-in-the-loop authorization queue for CONTROLLED_WRITE and RESTRICTED MCP operations."
    >
      {actionMsg ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/20 px-3 py-2 text-xs text-emerald-200">
          {actionMsg}
        </div>
      ) : null}
      {actionErr ? (
        <div className="rounded-lg border border-red-500/30 bg-red-950/20 px-3 py-2 text-xs text-red-300">
          {actionErr}
        </div>
      ) : null}

      {isLoading ? <LoadingState /> : null}
      {error ? <ErrorState message={error.message} onRetry={() => void refetch()} /> : null}

      {data && data.length === 0 ? (
        <EmptyState
          title="No approval requests pending"
          description="Sensitive MCP actions requiring explicit human sign-off pause execution and appear here."
        />
      ) : null}

      {data && data.length > 0 ? (
        <div className="space-y-3">
          {data.map((ap) => (
            <Card key={ap.id}>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle>{ap.action_description}</CardTitle>
                  <div className="flex items-center gap-2">
                    <Badge variant="amber">{ap.policy_classification}</Badge>
                    <Badge
                      variant={
                        ap.status === "approved"
                          ? "green"
                          : ap.status === "rejected" || ap.status === "expired"
                            ? "red"
                            : "blue"
                      }
                    >
                      {ap.status}
                    </Badge>
                  </div>
                </div>
                <CardDescription>
                  Created {formatDateTime(ap.created_at)}
                  {ap.expires_at ? ` · Expires ${formatDateTime(ap.expires_at)}` : ""}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="rounded-lg border border-[#1E293B] bg-[#090D18] p-2.5 font-mono text-[11px] text-slate-300">
                  {JSON.stringify(ap.requested_permissions)}
                </div>

                {ap.status === "pending" ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <Input
                      className="flex-1 min-w-[200px] h-8 text-xs"
                      placeholder="Optional decision note"
                      value={notes[ap.id] ?? ""}
                      onChange={(e) => setNotes((prev) => ({ ...prev, [ap.id]: e.target.value }))}
                    />
                    <Button
                      size="sm"
                      onClick={() => approveMutation.mutate(ap.id)}
                      disabled={approveMutation.isPending || rejectMutation.isPending}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approve & Resume
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => rejectMutation.mutate(ap.id)}
                      disabled={approveMutation.isPending || rejectMutation.isPending}
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Reject
                    </Button>
                  </div>
                ) : ap.decision_note ? (
                  <div className="text-slate-400">Decision note: {ap.decision_note}</div>
                ) : null}
              </CardContent>
            </Card>
          ))}
        </div>
      ) : null}
    </AppShell>
  );
}
