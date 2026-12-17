"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, UserPlus } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, MemberOut, WorkspaceOut } from "@/lib/api";

export default function WorkspaceSettingsPage() {
  const { activeWorkspace, authMode, refreshSession } = useAuth();
  const queryClient = useQueryClient();

  const [wsName, setWsName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("operator");
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (activeWorkspace) {
      setWsName(activeWorkspace.name);
    }
  }, [activeWorkspace]);

  const membersQuery = useQuery({
    queryKey: ["workspace-members", activeWorkspace?.id],
    queryFn: () => apiFetch<MemberOut[]>("/workspaces/current/members"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const renameMutation = useMutation({
    mutationFn: () =>
      apiFetch<WorkspaceOut>("/workspaces/current", {
        method: "PATCH",
        body: JSON.stringify({ name: wsName }),
      }),
    onSuccess: async () => {
      setActionError(null);
      setNotice("Workspace settings updated.");
      await refreshSession();
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Update failed"),
  });

  const inviteMutation = useMutation({
    mutationFn: () =>
      apiFetch<MemberOut>("/workspaces/current/members", {
        method: "POST",
        body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      }),
    onSuccess: () => {
      setActionError(null);
      setNotice("Member added to workspace.");
      setInviteEmail("");
      void queryClient.invalidateQueries({ queryKey: ["workspace-members", activeWorkspace?.id] });
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Invite failed"),
  });

  return (
    <AppShell
      title="Workspace Settings"
      subtitle="Manage workspace identity, RBAC members, and security isolation defaults."
    >
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>General & Isolation Settings</CardTitle>
            <CardDescription>
              Auth Mode: <Badge variant="blue">{authMode}</Badge> · Slug:{" "}
              <span className="font-mono text-slate-300">{activeWorkspace?.slug}</span>
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Workspace Name</label>
              <Input value={wsName} onChange={(e) => setWsName(e.target.value)} />
            </div>
            {notice ? <p className="text-xs text-emerald-400">{notice}</p> : null}
            {actionError ? <p className="text-xs text-red-400">{actionError}</p> : null}
            <Button size="sm" onClick={() => renameMutation.mutate()} disabled={renameMutation.isPending}>
              <Save className="h-3.5 w-3.5" />
              Save Workspace
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Team Members & RBAC</CardTitle>
            <CardDescription>Add registered users with admin, operator, or viewer roles.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                inviteMutation.mutate();
              }}
              className="flex flex-wrap gap-2"
            >
              <Input
                type="email"
                required
                placeholder="colleague@company.com"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                className="flex-1 min-w-[180px]"
              />
              <select
                value={inviteRole}
                onChange={(e) => setInviteRole(e.target.value)}
                className="h-9 rounded-lg border border-[#1E293B] bg-[#090D18] px-3 text-xs text-slate-100"
              >
                <option value="admin">admin</option>
                <option value="operator">operator</option>
                <option value="viewer">viewer</option>
              </select>
              <Button type="submit" size="sm" disabled={inviteMutation.isPending}>
                <UserPlus className="h-3.5 w-3.5" />
                Add
              </Button>
            </form>

            {membersQuery.isLoading ? <LoadingState label="Loading members..." /> : null}
            {membersQuery.error ? (
              <ErrorState
                message={membersQuery.error.message}
                onRetry={() => void membersQuery.refetch()}
              />
            ) : null}

            {membersQuery.data ? (
              <div className="space-y-2">
                {membersQuery.data.map((m) => (
                  <div
                    key={m.id}
                    className="flex items-center justify-between rounded-lg border border-[#1E293B] bg-[#090D18] px-3 py-2 text-xs"
                  >
                    <div>
                      <div className="font-medium text-slate-200">{m.user_full_name ?? m.user_id}</div>
                      <div className="text-[11px] text-slate-400">{m.user_email}</div>
                    </div>
                    <Badge variant={m.role === "owner" ? "purple" : "default"}>{m.role}</Badge>
                  </div>
                ))}
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
