"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Play, ShieldAlert, Sparkles, Workflow } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { AgentOut, apiFetch, WorkflowOut } from "@/lib/api";

interface OrchestrationEvent {
  agent: string;
  action: string;
  status: string;
  details: Record<string, unknown>;
  tokens_used: number;
  model_provider: string | null;
  is_mock: boolean;
}

interface OrchestrationResult {
  execution_id: string;
  status: string;
  verified: boolean;
  is_mock: boolean;
  total_tokens: number;
  duration_ms: number | null;
  guardrail_blocked: boolean;
  guardrail_reason: string | null;
  plan: {
    goal: string;
    summary: string;
    steps: Array<{
      step_id: string;
      title: string;
      agent_type: string;
      server_name: string | null;
      tool_name: string | null;
    }>;
  } | null;
  research_findings: Array<Record<string, unknown>>;
  tool_results: Array<Record<string, unknown>>;
  pending_approvals: Array<{
    id: string;
    classification: string;
    description: string;
    status: string;
  }>;
  verification_summary: string;
  events: OrchestrationEvent[];
}

export default function PlaygroundPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [prompt, setPrompt] = useState("");
  const [savedWorkflow, setSavedWorkflow] = useState<WorkflowOut | null>(null);
  const [runResult, setRunResult] = useState<OrchestrationResult | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: agents } = useQuery({
    queryKey: ["agents", activeWorkspace?.id],
    queryFn: () => apiFetch<AgentOut[]>("/agents"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const runMutation = useMutation({
    mutationFn: (text: string) =>
      apiFetch<OrchestrationResult>("/orchestration/run", {
        method: "POST",
        body: JSON.stringify({ prompt: text }),
      }),
    onSuccess: (res) => {
      setActionError(null);
      setRunResult(res);
      void queryClient.invalidateQueries({ queryKey: ["executions", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["approvals", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["obs-traces", activeWorkspace?.id] });
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Orchestration failed"),
  });

  const draftMutation = useMutation({
    mutationFn: (text: string) =>
      apiFetch<WorkflowOut>("/workflows", {
        method: "POST",
        body: JSON.stringify({
          name: text.slice(0, 48).trim() || "Natural Language Draft",
          description: "Saved from AI Playground.",
          source_prompt: text,
          definition: runResult?.plan ?? { nodes: [], edges: [] },
        }),
      }),
    onSuccess: (wf) => {
      setSavedWorkflow(wf);
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ["workflows", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
    },
    onError: (err) => setActionError(err instanceof Error ? err.message : "Failed to save workflow draft"),
  });

  return (
    <AppShell
      title="AI Playground"
      subtitle="Run multi-agent LangGraph orchestration (Supervisor, Planner, Research, Execution, Verification, Recovery) with live MCP tools."
    >
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-[#3B82F6]" />
              Natural-Language Automation Request
            </CardTitle>
            <CardDescription>
              Describe your objective. Supervisor & Planner compile a validated plan, Research runs authorized READ_ONLY MCP tools, Execution enforces Approval policies, and Verification checks outputs.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <Textarea
              rows={5}
              placeholder="Example: List my GitHub repositories and existing AgentFlow workflows, then summarize current automation readiness."
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
            />
            {actionError ? (
              <div className="rounded-lg border border-red-500/30 bg-red-950/30 px-3 py-2 text-xs text-red-300">
                {actionError}
              </div>
            ) : null}
            {savedWorkflow ? (
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/20 px-3 py-2 text-xs text-emerald-200">
                Saved workflow <span className="font-semibold">{savedWorkflow.name}</span> (v{savedWorkflow.version}).
              </div>
            ) : null}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Button
                variant="outline"
                size="sm"
                disabled={!prompt.trim() || draftMutation.isPending}
                onClick={() => draftMutation.mutate(prompt.trim())}
              >
                <Workflow className="h-3.5 w-3.5" />
                Save as Workflow Draft
              </Button>
              <Button
                disabled={!prompt.trim() || runMutation.isPending}
                onClick={() => runMutation.mutate(prompt.trim())}
              >
                <Play className="h-4 w-4" />
                {runMutation.isPending ? "Orchestrating Agents..." : "Run Multi-Agent Orchestration"}
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Orchestration Roster</CardTitle>
            <CardDescription>Configured models per specialist agent.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {(agents ?? []).map((agent) => (
              <div
                key={agent.id}
                className="flex items-center justify-between rounded-lg border border-[#1E293B] bg-[#090D18] px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="truncate text-xs font-medium text-slate-200">{agent.name}</div>
                  <div className="truncate text-[11px] text-slate-400">
                    {agent.model_provider} · {agent.model_name}
                  </div>
                </div>
                <Badge variant={agent.is_enabled ? "green" : "default"}>
                  {agent.is_enabled ? "Ready" : "Paused"}
                </Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      {runResult ? (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Execution Result ({runResult.execution_id.slice(0, 8)})</CardTitle>
                  <CardDescription>
                    Tokens: {runResult.total_tokens} · Duration: {runResult.duration_ms ?? 0}ms
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2">
                  {runResult.is_mock ? <Badge variant="amber">Development Mock Model</Badge> : null}
                  <Badge
                    variant={
                      runResult.status === "completed"
                        ? "green"
                        : runResult.status === "awaiting_approval"
                          ? "amber"
                          : "red"
                    }
                  >
                    {runResult.status}
                  </Badge>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {runResult.guardrail_blocked ? (
                <div className="flex items-center gap-2 rounded-lg border border-red-500/40 bg-red-950/30 p-3 text-xs text-red-200">
                  <ShieldAlert className="h-4 w-4 shrink-0 text-red-400" />
                  <span>{runResult.guardrail_reason}</span>
                </div>
              ) : null}

              {runResult.pending_approvals.length > 0 ? (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/40 bg-amber-950/20 p-3 text-xs text-amber-200">
                  <div>
                    <div className="font-semibold">Human Approval Required</div>
                    <div>{runResult.pending_approvals[0].description}</div>
                  </div>
                  <Link href="/approvals">
                    <Button size="sm" variant="outline">
                      Open Approval Center
                    </Button>
                  </Link>
                </div>
              ) : null}

              {runResult.verification_summary ? (
                <div className="flex items-start gap-2 rounded-lg border border-[#1E293B] bg-[#090D18] p-3 text-xs text-slate-200">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                  <span>{runResult.verification_summary}</span>
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="rounded-lg border border-[#1E293B] bg-[#090D18] p-3 space-y-2">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Agent Collaboration Timeline
                  </div>
                  {runResult.events.map((ev, idx) => (
                    <div
                      key={`${ev.agent}-${idx}`}
                      className="flex items-center justify-between rounded border border-[#1E293B] bg-[#111827] px-2.5 py-2 text-xs"
                    >
                      <div>
                        <span className="font-medium text-white">{ev.agent}</span>
                        <span className="text-slate-400"> · {ev.action}</span>
                      </div>
                      <Badge variant={ev.status === "blocked" || ev.status === "failed" ? "red" : "blue"}>
                        {ev.status}
                      </Badge>
                    </div>
                  ))}
                </div>

                <div className="rounded-lg border border-[#1E293B] bg-[#090D18] p-3 space-y-2">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Generated Plan & MCP Findings
                  </div>
                  <pre className="max-h-64 overflow-auto text-[11px] text-slate-300">
                    {JSON.stringify(
                      {
                        plan: runResult.plan?.steps ?? [],
                        research_findings: runResult.research_findings,
                        tool_results: runResult.tool_results,
                      },
                      null,
                      2
                    )}
                  </pre>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}
    </AppShell>
  );
}
