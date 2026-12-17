"use client";

import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, AuditLogOut } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";

export default function SecurityAndAuditLogsPage() {
  const { activeWorkspace } = useAuth();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["audit-logs", activeWorkspace?.id],
    queryFn: () => apiFetch<AuditLogOut[]>("/audit-logs"),
    enabled: Boolean(activeWorkspace?.id),
  });

  return (
    <AppShell
      title="Security & Audit Logs"
      subtitle="Immutable, workspace-scoped audit history with automatic credential redaction."
    >
      {isLoading ? <LoadingState /> : null}
      {error ? <ErrorState message={error.message} onRetry={() => void refetch()} /> : null}

      {data && data.length === 0 ? (
        <EmptyState
          title="No audit events found"
          description="Authentication, workspace, agent, approval, and MCP actions are recorded here."
        />
      ) : null}

      {data && data.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Audit Stream</CardTitle>
            <CardDescription>Showing latest 100 security & operational events.</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#1E293B] text-slate-400">
                <tr>
                  <th className="py-2 pr-4 font-medium">Action</th>
                  <th className="py-2 pr-4 font-medium">Resource</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="py-2 pr-4 font-medium">Details</th>
                  <th className="py-2 font-medium">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E293B]">
                {data.map((log) => (
                  <tr key={log.id}>
                    <td className="py-2.5 pr-4 font-medium text-slate-200">{log.action}</td>
                    <td className="py-2.5 pr-4 text-slate-300">
                      {log.resource_type}
                      {log.resource_id ? ` (${log.resource_id.slice(0, 8)})` : ""}
                    </td>
                    <td className="py-2.5 pr-4">
                      <Badge variant={log.status === "success" ? "green" : "red"}>{log.status}</Badge>
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-[11px] text-slate-400 max-w-xs truncate">
                      {JSON.stringify(log.details)}
                    </td>
                    <td className="py-2.5 text-slate-400">{formatDateTime(log.created_at)}</td>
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
