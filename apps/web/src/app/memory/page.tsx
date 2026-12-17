"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search, Trash2 } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, MemoryOut } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";

export default function AgentMemoryPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [showAdd, setShowAdd] = useState(false);
  const [category, setCategory] = useState("user_preference");
  const [scope, setScope] = useState("user");
  const [memoryKey, setMemoryKey] = useState("");
  const [content, setContent] = useState("");
  const [memError, setMemError] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["memories", activeWorkspace?.id, search],
    queryFn: () =>
      apiFetch<MemoryOut[]>(`/memories${search.trim() ? `?q=${encodeURIComponent(search.trim())}` : ""}`),
    enabled: Boolean(activeWorkspace?.id),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiFetch<MemoryOut>("/memories", {
        method: "POST",
        body: JSON.stringify({ category, scope, memory_key: memoryKey, content }),
      }),
    onSuccess: () => {
      setMemError(null);
      setMemoryKey("");
      setContent("");
      setShowAdd(false);
      void queryClient.invalidateQueries({ queryKey: ["memories", activeWorkspace?.id] });
    },
    onError: (err) => setMemError(err instanceof Error ? err.message : "Failed to save memory"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/memories/${id}`, { method: "DELETE" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["memories", activeWorkspace?.id] }),
  });

  return (
    <AppShell
      title="Agent Memory"
      subtitle="Workspace- and user-scoped preferences, workflow summaries, and context memory with PII/secret blocking."
      actions={
        <Button size="sm" onClick={() => setShowAdd((v) => !v)}>
          <Plus className="h-3.5 w-3.5" />
          Add Memory
        </Button>
      }
    >
      <div className="flex items-center gap-2">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <Input
            className="pl-9"
            placeholder="Search scoped memory by key or content..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </div>

      {showAdd ? (
        <Card>
          <CardHeader>
            <CardTitle>Store Scoped Memory</CardTitle>
            <CardDescription>
              Secrets, tokens, passwords, and SSNs are automatically blocked from storage.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createMutation.mutate();
              }}
              className="space-y-3"
            >
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="h-9 rounded-lg border border-[#1E293B] bg-[#090D18] px-3 text-xs text-slate-100"
                >
                  <option value="user_preference">user_preference</option>
                  <option value="agent_memory">agent_memory</option>
                  <option value="workflow_history">workflow_history</option>
                  <option value="execution_summary">execution_summary</option>
                </select>
                <select
                  value={scope}
                  onChange={(e) => setScope(e.target.value)}
                  className="h-9 rounded-lg border border-[#1E293B] bg-[#090D18] px-3 text-xs text-slate-100"
                >
                  <option value="user">User-scoped</option>
                  <option value="workspace">Workspace-shared</option>
                </select>
                <Input
                  required
                  placeholder="Memory key (e.g. digest_format)"
                  value={memoryKey}
                  onChange={(e) => setMemoryKey(e.target.value)}
                />
              </div>
              <Textarea
                required
                rows={3}
                placeholder="Content (e.g. Prefer concise markdown bullet summaries for PR reviews)"
                value={content}
                onChange={(e) => setContent(e.target.value)}
              />
              {memError ? <p className="text-xs text-red-400">{memError}</p> : null}
              <div className="flex gap-2">
                <Button type="submit" size="sm" disabled={createMutation.isPending}>
                  Save Memory
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={() => setShowAdd(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      {isLoading ? <LoadingState /> : null}
      {error ? <ErrorState message={error.message} onRetry={() => void refetch()} /> : null}

      {data && data.length === 0 ? (
        <EmptyState
          title="No stored memories found"
          description="Add user preferences or agent context memories to personalize workspace runs."
        />
      ) : null}

      {data && data.length > 0 ? (
        <div className="space-y-3">
          {data.map((m) => (
            <Card key={m.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <CardTitle>{m.memory_key}</CardTitle>
                    <Badge variant="purple">{m.category}</Badge>
                    <Badge variant="default">{m.user_id ? "User Scoped" : "Workspace Scoped"}</Badge>
                  </div>
                  <CardDescription>Recorded {formatDateTime(m.created_at)}</CardDescription>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => deleteMutation.mutate(m.id)}
                  disabled={deleteMutation.isPending}
                >
                  <Trash2 className="h-4 w-4 text-red-400" />
                </Button>
              </CardHeader>
              <CardContent className="text-xs text-slate-300">{m.content}</CardContent>
            </Card>
          ))}
        </div>
      ) : null}
    </AppShell>
  );
}
