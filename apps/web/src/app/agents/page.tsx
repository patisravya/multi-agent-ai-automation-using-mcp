"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Plus, Sliders } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/state-views";
import { AgentOut, apiFetch } from "@/lib/api";

export default function AgentManagementPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [agentType, setAgentType] = useState("specialist");
  const [description, setDescription] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["agents", activeWorkspace?.id],
    queryFn: () => apiFetch<AgentOut[]>("/agents"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const toggleMutation = useMutation({
    mutationFn: (agent: AgentOut) =>
      apiFetch<AgentOut>(`/agents/${agent.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_enabled: !agent.is_enabled }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["agents", activeWorkspace?.id] }),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiFetch<AgentOut>("/agents", {
        method: "POST",
        body: JSON.stringify({ name, agent_type: agentType, description }),
      }),
    onSuccess: () => {
      setName("");
      setDescription("");
      setShowCreate(false);
      void queryClient.invalidateQueries({ queryKey: ["agents", activeWorkspace?.id] });
    },
  });

  return (
    <AppShell
      title="Agent Management"
      subtitle="Manage specialized orchestration agents and custom workspace agents."
      actions={
        <div className="flex gap-2">
          <Link href="/agents/config">
            <Button variant="outline" size="sm">
              <Sliders className="h-3.5 w-3.5" />
              Configure Models
            </Button>
          </Link>
          <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            New Agent
          </Button>
        </div>
      }
    >
      {showCreate ? (
        <Card>
          <CardHeader>
            <CardTitle>Create Custom Agent</CardTitle>
            <CardDescription>Register a specialized worker agent in {activeWorkspace?.name}.</CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createMutation.mutate();
              }}
              className="grid grid-cols-1 gap-3 md:grid-cols-3"
            >
              <Input
                required
                placeholder="Agent name (e.g. Security Reviewer)"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <Input
                required
                placeholder="Type (e.g. research, specialist)"
                value={agentType}
                onChange={(e) => setAgentType(e.target.value)}
              />
              <Input
                placeholder="Short description"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
              <div className="md:col-span-3 flex gap-2">
                <Button type="submit" size="sm" disabled={createMutation.isPending}>
                  Save Agent
                </Button>
                <Button type="button" variant="outline" size="sm" onClick={() => setShowCreate(false)}>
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
          title="No agents configured"
          description="Create an agent to begin orchestrating tasks."
        />
      ) : null}

      {data && data.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {data.map((agent) => (
            <Card key={agent.id} className="flex flex-col justify-between">
              <CardHeader>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <div className="rounded-lg bg-[#3B82F6]/15 p-2 text-[#3B82F6]">
                      <Bot className="h-4 w-4" />
                    </div>
                    <div>
                      <CardTitle>{agent.name}</CardTitle>
                      <span className="text-[11px] uppercase tracking-wider text-slate-400">
                        {agent.agent_type}
                      </span>
                    </div>
                  </div>
                  <Badge variant={agent.is_enabled ? "green" : "default"}>
                    {agent.is_enabled ? "Enabled" : "Disabled"}
                  </Badge>
                </div>
                <CardDescription className="pt-2">{agent.description || "No description"}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="rounded-lg border border-[#1E293B] bg-[#090D18] p-2.5 text-[11px] text-slate-300">
                  <div>Provider: {agent.model_provider}</div>
                  <div className="truncate text-slate-400">Model: {agent.model_name}</div>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => toggleMutation.mutate(agent)}
                    disabled={toggleMutation.isPending}
                  >
                    {agent.is_enabled ? "Disable" : "Enable"}
                  </Button>
                  <Link href={`/agents/config?id=${agent.id}`}>
                    <Button size="sm" variant="ghost">
                      Configure
                    </Button>
                  </Link>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : null}
    </AppShell>
  );
}
