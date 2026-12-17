"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plug, Store } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ErrorState, LoadingState } from "@/components/ui/state-views";
import { apiFetch, MarketplaceEntry, MCPDiscoveryResponse } from "@/lib/api";

type PresetId = "agentflow-mcp" | "github-mcp" | "gmail-mcp" | "gcalendar-mcp";

export default function IntegrationMarketplacePage() {
  const router = useRouter();
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();
  const [tokens, setTokens] = useState<Record<string, string>>({});
  const [connectError, setConnectError] = useState<string | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["mcp-marketplace", activeWorkspace?.id],
    queryFn: () => apiFetch<MarketplaceEntry[]>("/mcp/marketplace"),
    enabled: Boolean(activeWorkspace?.id),
  });

  const connectMutation = useMutation({
    mutationFn: (presetId: PresetId) => {
      const tokenVal = (tokens[presetId] ?? "").trim();
      const credentials: Record<string, string> = {};
      if (tokenVal) {
        if (presetId === "github-mcp") credentials.GITHUB_TOKEN = tokenVal;
        if (presetId === "gmail-mcp") credentials.GMAIL_ACCESS_TOKEN = tokenVal;
        if (presetId === "gcalendar-mcp") credentials.GCALENDAR_ACCESS_TOKEN = tokenVal;
      }
      return apiFetch<MCPDiscoveryResponse>("/mcp/servers/connect-preset", {
        method: "POST",
        body: JSON.stringify({
          preset_id: presetId,
          credentials,
          auto_discover: true,
        }),
      });
    },
    onSuccess: () => {
      setConnectError(null);
      void queryClient.invalidateQueries({ queryKey: ["mcp-servers", activeWorkspace?.id] });
      void queryClient.invalidateQueries({ queryKey: ["overview", activeWorkspace?.id] });
      router.push("/mcp");
    },
    onError: (err) => setConnectError(err instanceof Error ? err.message : "Connection failed"),
  });

  return (
    <AppShell
      title="Integration Marketplace"
      subtitle="Connect official and custom Model Context Protocol servers to your workspace."
    >
      {isLoading ? <LoadingState /> : null}
      {error ? <ErrorState message={error.message} onRetry={() => void refetch()} /> : null}
      {connectError ? (
        <div className="rounded-lg border border-red-500/30 bg-red-950/20 px-4 py-3 text-xs text-red-300">
          {connectError}
        </div>
      ) : null}

      {data ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {data.map((item) => {
            const isReady = item.phase_status === "Ready";
            return (
              <Card key={item.id} className="flex flex-col justify-between">
                <CardHeader>
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Store className="h-4 w-4 text-[#8B5CF6]" />
                      <CardTitle>{item.name}</CardTitle>
                    </div>
                    <Badge variant={isReady ? "green" : "blue"}>{item.phase_status}</Badge>
                  </div>
                  <CardDescription>{item.description}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex flex-wrap gap-1.5 text-[11px] text-slate-400">
                    <Badge variant="default">{item.category}</Badge>
                    <Badge variant="default">{item.transport}</Badge>
                    <Badge variant={item.auth_required ? "amber" : "green"}>
                      {item.auth_required ? "Optional Token / Mock Mode" : "Built-in"}
                    </Badge>
                  </div>

                  <div className="rounded-lg border border-[#1E293B] bg-[#090D18] p-2.5">
                    <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      Exposed Tools
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {item.tools_preview.map((tool) => (
                        <code
                          key={tool}
                          className="rounded bg-[#111827] px-1.5 py-0.5 text-[11px] text-blue-300"
                        >
                          {tool}
                        </code>
                      ))}
                    </div>
                  </div>

                  {item.auth_required ? (
                    <Input
                      type="password"
                      placeholder="Access Token / PAT (leave blank for Development Mock Mode)"
                      value={tokens[item.id] ?? ""}
                      onChange={(e) => setTokens((prev) => ({ ...prev, [item.id]: e.target.value }))}
                      className="text-xs"
                    />
                  ) : null}

                  <Button
                    size="sm"
                    className="w-full"
                    disabled={!isReady || connectMutation.isPending}
                    onClick={() => connectMutation.mutate(item.id as PresetId)}
                  >
                    <Plug className="h-3.5 w-3.5" />
                    {connectMutation.isPending ? "Connecting & Discovering..." : `Connect ${item.name}`}
                  </Button>
                </CardContent>
              </Card>
            );
          })}
        </div>
      ) : null}
    </AppShell>
  );
}
