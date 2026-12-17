"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { ErrorState, LoadingState } from "@/components/ui/state-views";
import { AgentOut, apiFetch } from "@/lib/api";

export default function AgentConfigurationPage() {
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();

  const { data: agents, isLoading, error, refetch } = useQuery({
    queryKey: ["agents", activeWorkspace?.id],
    queryFn: () => apiFetch<AgentOut[]>("/agents"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const [selectedId, setSelectedId] = useState<string>("");
  const [modelProvider, setModelProvider] = useState("nvidia_nim");
  const [modelName, setModelName] = useState("");
  const [temperature, setTemperature] = useState("0.2");
  const [maxSteps, setMaxSteps] = useState("12");
  const [systemPrompt, setSystemPrompt] = useState("");
  const [savedNotice, setSavedNotice] = useState(false);

  const selectedAgent = agents?.find((a) => a.id === selectedId) ?? agents?.[0] ?? null;

  useEffect(() => {
    if (selectedAgent) {
      setSelectedId(selectedAgent.id);
      setModelProvider(selectedAgent.model_provider);
      setModelName(selectedAgent.model_name);
      setTemperature(String(selectedAgent.temperature));
      setMaxSteps(String(selectedAgent.max_steps));
      setSystemPrompt(selectedAgent.system_prompt);
    }
  }, [selectedAgent]);

  const updateMutation = useMutation({
    mutationFn: () =>
      apiFetch<AgentOut>(`/agents/${selectedAgent?.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          model_provider: modelProvider,
          model_name: modelName,
          temperature: Number(temperature),
          max_steps: Number(maxSteps),
          system_prompt: systemPrompt,
        }),
      }),
    onSuccess: () => {
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 3000);
      void queryClient.invalidateQueries({ queryKey: ["agents", activeWorkspace?.id] });
    },
  });

  return (
    <AppShell
      title="Agent Configuration"
      subtitle="Tune system instructions, NVIDIA NIM / Gemini model bindings, temperature, and step budgets."
    >
      {isLoading ? <LoadingState /> : null}
      {error ? <ErrorState message={error.message} onRetry={() => void refetch()} /> : null}

      {agents && selectedAgent ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle>Select Agent</CardTitle>
              <CardDescription>Choose an agent profile to inspect or update.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-1.5">
              {agents.map((a) => (
                <button
                  key={a.id}
                  onClick={() => setSelectedId(a.id)}
                  className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                    a.id === selectedAgent.id
                      ? "border-[#3B82F6] bg-[#3B82F6]/15 text-white"
                      : "border-[#1E293B] bg-[#090D18] text-slate-300 hover:bg-[#162033]"
                  }`}
                >
                  <div className="font-medium">{a.name}</div>
                  <div className="text-[11px] text-slate-400">{a.model_provider}</div>
                </button>
              ))}
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>{selectedAgent.name}</CardTitle>
              <CardDescription>{selectedAgent.description}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-300">Model Provider</label>
                  <select
                    value={modelProvider}
                    onChange={(e) => setModelProvider(e.target.value)}
                    className="h-9 w-full rounded-lg border border-[#1E293B] bg-[#090D18] px-3 text-sm text-slate-100"
                  >
                    <option value="nvidia_nim">NVIDIA NIM (Nemotron)</option>
                    <option value="gemini">Google Gemini</option>
                  </select>
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-300">Model Identifier</label>
                  <Input value={modelName} onChange={(e) => setModelName(e.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-300">Temperature (0.0 – 2.0)</label>
                  <Input
                    type="number"
                    step="0.05"
                    min="0"
                    max="2"
                    value={temperature}
                    onChange={(e) => setTemperature(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-300">Max Reasoning Steps</label>
                  <Input
                    type="number"
                    min="1"
                    max="50"
                    value={maxSteps}
                    onChange={(e) => setMaxSteps(e.target.value)}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">System Prompt</label>
                <Textarea
                  rows={6}
                  value={systemPrompt}
                  onChange={(e) => setSystemPrompt(e.target.value)}
                />
              </div>

              {savedNotice ? (
                <p className="text-xs text-emerald-400">Configuration saved and logged to audit trail.</p>
              ) : null}

              <Button onClick={() => updateMutation.mutate()} disabled={updateMutation.isPending}>
                <Save className="h-4 w-4" />
                {updateMutation.isPending ? "Saving..." : "Save Configuration"}
              </Button>
            </CardContent>
          </Card>
        </div>
      ) : null}
    </AppShell>
  );
}
