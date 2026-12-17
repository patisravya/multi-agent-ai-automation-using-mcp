"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitBranch, Play, Plus, Sparkles, Trash2, Workflow } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, WorkflowOut } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";

export default function WorkflowManagementPage() {
  const router = useRouter();
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [showGenerate, setShowGenerate] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [wfName, setWfName] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["workflows", activeWorkspace?.id],
    queryFn: () => apiFetch<WorkflowOut[]>("/workflows"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const executeMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/workflows/${id}/execute`, {
        method: "POST",
        body: JSON.stringify({ input_payload: {} }),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["executions", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["approvals", activeWorkspace?.id] });
      router.push("/executions");
    },
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ workflow: WorkflowOut | null }>("/workflows/generate", {
        method: "POST",
        body: JSON.stringify({ prompt, name: wfName || undefined, save: true }),
      }),
    onSuccess: () => {
      setPrompt("");
      setWfName("");
      setShowGenerate(false);
      void queryClient.invalidateQueries({ queryKey: ["workflows", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/workflows/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["workflows", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
  });

  return (
    <AppShell
      title="Workflow Management"
      subtitle="Versioned, DAG-validated automation graphs created via natural language or visual builder."
      actions={
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => setShowGenerate((v) => !v)}>
            <Sparkles className="h-3.5 w-3.5 text-[#3B82F6]" />
            Generate from NL
          </Button>
          <Link href="/workflows/builder">
            <Button size="sm">
              <Plus className="h-3.5 w-3.5" />
              Visual Builder
            </Button>
          </Link>
        </div>
      }
    >
      {showGenerate ? (
        <Card>
          <CardHeader>
            <CardTitle>Generate Workflow from Natural Language</CardTitle>
            <CardDescription>
              Planner compiles a validated DAG with automatic approval gates for CONTROLLED_WRITE MCP tools.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                generateMutation.mutate();
              }}
              className="space-y-3"
            >
              <Input
                placeholder="Optional workflow name"
                value={wfName}
                onChange={(e) => setWfName(e.target.value)}
              />
              <Input
                required
                placeholder="Describe automation (e.g. List GitHub repositories and create an issue for open blockers)"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
              />
              <div className="flex gap-2">
                <Button type="submit" size="sm" disabled={generateMutation.isPending}>
                  {generateMutation.isPending ? "Generating..." : "Generate & Save"}
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={() => setShowGenerate(false)}>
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
          title="No workflows yet"
          description="Generate a workflow from natural language or design one visually in the Workflow Builder."
          action={
            <Link href="/workflows/builder">
              <Button size="sm">Open Visual Workflow Builder</Button>
            </Link>
          }
        />
      ) : null}

      {data && data.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((wf) => (
            <Card key={wf.id} className="flex flex-col justify-between">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <Workflow className="h-4 w-4 shrink-0 text-[#8B5CF6]" />
                    <CardTitle className="truncate">{wf.name}</CardTitle>
                  </div>
                  <Badge variant="purple">v{wf.version}</Badge>
                </div>
                <CardDescription className="line-clamp-2">
                  {wf.description || wf.source_prompt || "No description"}
                </CardDescription>
              </CardHeader>
              <CardContent className="flex items-center justify-between text-xs text-slate-400">
                <div className="flex items-center gap-2">
                  <Badge variant={wf.status === "active" ? "green" : "default"}>{wf.status}</Badge>
                  <span>{formatDateTime(wf.updated_at)}</span>
                </div>
                <div className="flex items-center gap-1">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => executeMutation.mutate(wf.id)}
                    disabled={executeMutation.isPending}
                  >
                    <Play className="h-3.5 w-3.5 text-[#3B82F6]" />
                    Run
                  </Button>
                  <Link href={`/workflows/builder?id=${wf.id}`}>
                    <Button size="sm" variant="ghost">
                      <GitBranch className="h-3.5 w-3.5" />
                      Edit
                    </Button>
                  </Link>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => deleteMutation.mutate(wf.id)}
                    disabled={deleteMutation.isPending}
                  >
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
