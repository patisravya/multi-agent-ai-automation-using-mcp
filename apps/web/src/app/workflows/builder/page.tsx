"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  addEdge,
  Background,
  Connection,
  Controls,
  Edge,
  MiniMap,
  Node,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { CheckCircle2, Plus, Save, Sparkles } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { useAuth } from "@/components/providers/app-providers";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { apiFetch, WorkflowOut } from "@/lib/api";

const NODE_TYPES_PALETTE = [
  { type: "trigger", label: "Trigger", border: "#3B82F6" },
  { type: "input", label: "Input", border: "#06B6D4" },
  { type: "agent", label: "Agent", border: "#8B5CF6" },
  { type: "mcp_tool", label: "MCP Tool", border: "#10B981" },
  { type: "conditional", label: "Conditional", border: "#F59E0B" },
  { type: "parallel", label: "Parallel", border: "#EC4899" },
  { type: "approval", label: "Approval Gate", border: "#F97316" },
  { type: "delay", label: "Delay", border: "#64748B" },
  { type: "output", label: "Output", border: "#22C55E" },
];

const BORDER_BY_TYPE = Object.fromEntries(NODE_TYPES_PALETTE.map((n) => [n.type, n.border]));

function toFlowNode(n: Record<string, unknown>): Node {
  const nodeType = String(n.node_type ?? (n.data as Record<string, unknown> | undefined)?.nodeType ?? "agent");
  const label = String(n.label ?? (n.data as Record<string, unknown> | undefined)?.label ?? n.id);
  const config = (n.config ?? (n.data as Record<string, unknown> | undefined)?.config ?? {}) as Record<
    string,
    unknown
  >;
  return {
    id: String(n.id),
    position: (n.position as { x: number; y: number }) ?? { x: 100, y: 120 },
    data: { label, nodeType, config },
    style: {
      background: "#111827",
      color: "#F8FAFC",
      border: `1px solid ${BORDER_BY_TYPE[nodeType] ?? "#1E293B"}`,
      borderRadius: 10,
      padding: 10,
      fontSize: 12,
    },
  };
}

function BuilderInner() {
  const searchParams = useSearchParams();
  const editId = searchParams.get("id");
  const { activeWorkspace } = useAuth();
  const queryClient = useQueryClient();

  const [workflowId, setWorkflowId] = useState<string | null>(editId);
  const [workflowName, setWorkflowName] = useState("Visual Automation Flow");
  const [nlPrompt, setNlPrompt] = useState("");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [validationMsg, setValidationMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([
    toFlowNode({ id: "trigger-1", node_type: "trigger", label: "Trigger: Manual", position: { x: 80, y: 140 } }),
    toFlowNode({ id: "agent-1", node_type: "agent", label: "Agent: Planner", position: { x: 340, y: 140 } }),
    toFlowNode({ id: "output-1", node_type: "output", label: "Output: JSON", position: { x: 600, y: 140 } }),
  ]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([
    { id: "e1", source: "trigger-1", target: "agent-1", animated: true },
    { id: "e2", source: "agent-1", target: "output-1" },
  ]);

  const existingQuery = useQuery({
    queryKey: ["workflow-detail", activeWorkspace?.id, editId],
    queryFn: () => apiFetch<WorkflowOut>(`/workflows/${editId}`),
    enabled: Boolean(activeWorkspace?.id && editId),
  });

  useEffect(() => {
    if (existingQuery.data) {
      setWorkflowId(existingQuery.data.id);
      setWorkflowName(existingQuery.data.name);
      const def = existingQuery.data.definition as {
        nodes?: Array<Record<string, unknown>>;
        edges?: Edge[];
      };
      if (Array.isArray(def?.nodes) && def.nodes.length > 0) {
        setNodes(def.nodes.map(toFlowNode));
      }
      if (Array.isArray(def?.edges)) {
        setEdges(def.edges);
      }
    }
  }, [existingQuery.data, setEdges, setNodes]);

  const onConnect = useCallback(
    (connection: Connection) => setEdges((eds) => addEdge(connection, eds)),
    [setEdges]
  );

  function addPaletteNode(nodeType: string, label: string) {
    const id = `${nodeType}-${Date.now().toString().slice(-4)}`;
    setNodes((nds) => [
      ...nds,
      toFlowNode({
        id,
        node_type: nodeType,
        label,
        position: { x: 140 + (nds.length % 4) * 180, y: 240 + Math.floor(nds.length / 4) * 90 },
      }),
    ]);
  }

  function buildCanonicalDefinition() {
    return {
      schema_version: "1.0",
      nodes: nodes.map((n) => ({
        id: n.id,
        node_type: String((n.data as Record<string, unknown>)?.nodeType ?? "agent"),
        label: String((n.data as Record<string, unknown>)?.label ?? n.id),
        position: n.position,
        config: ((n.data as Record<string, unknown>)?.config ?? {}) as Record<string, unknown>,
      })),
      edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target })),
    };
  }

  const validateMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ valid: boolean; errors: string[]; warnings: string[]; execution_order: string[] }>(
        "/workflows/validate",
        {
          method: "POST",
          body: JSON.stringify(buildCanonicalDefinition()),
        }
      ),
    onSuccess: (res) => {
      if (res.valid) {
        setErrorMsg(null);
        setValidationMsg(`Valid DAG · Order: ${res.execution_order.join(" → ")}`);
      } else {
        setValidationMsg(null);
        setErrorMsg(res.errors.join(" | "));
      }
    },
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      apiFetch<{
        definition: { nodes: Array<Record<string, unknown>>; edges: Edge[] };
        validation: { valid: boolean; execution_order: string[] };
      }>("/workflows/generate", {
        method: "POST",
        body: JSON.stringify({ prompt: nlPrompt, save: false }),
      }),
    onSuccess: (res) => {
      setErrorMsg(null);
      setNodes(res.definition.nodes.map(toFlowNode));
      setEdges(res.definition.edges);
      setWorkflowName(nlPrompt.slice(0, 48));
      setValidationMsg(`Generated ${res.definition.nodes.length}-node DAG`);
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "Generation failed"),
  });

  const saveMutation = useMutation({
    mutationFn: () => {
      const def = buildCanonicalDefinition();
      if (workflowId) {
        return apiFetch<WorkflowOut>(`/workflows/${workflowId}`, {
          method: "PUT",
          body: JSON.stringify({ name: workflowName.trim(), definition: def }),
        });
      }
      return apiFetch<WorkflowOut>("/workflows", {
        method: "POST",
        body: JSON.stringify({
          name: workflowName.trim() || "Visual Automation Flow",
          description: `Visual DAG with ${def.nodes.length} nodes`,
          definition: def,
        }),
      });
    },
    onSuccess: (wf) => {
      setErrorMsg(null);
      setWorkflowId(wf.id);
      setValidationMsg(`Saved "${wf.name}" (v${wf.version})`);
      void queryClient.invalidateQueries({ queryKey: ["workflows", activeWorkspace?.id] });
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "Save failed"),
  });

  const selectedNode = nodes.find((n) => n.id === selectedNodeId) ?? null;

  return (
    <AppShell
      title="Visual Workflow Builder"
      subtitle="Generate from natural language or compose validated DAG workflows visually."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={workflowName}
            onChange={(e) => setWorkflowName(e.target.value)}
            className="w-48 h-8 text-xs"
            placeholder="Workflow name"
          />
          <Button
            size="sm"
            variant="outline"
            onClick={() => validateMutation.mutate()}
            disabled={validateMutation.isPending}
          >
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
            Validate DAG
          </Button>
          <Button size="sm" onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}>
            <Save className="h-3.5 w-3.5" />
            {workflowId ? "Save New Version" : "Save Workflow"}
          </Button>
        </div>
      }
    >
      <Card>
        <CardContent className="pt-4 flex flex-wrap items-center gap-2">
          <Input
            className="flex-1 min-w-[240px] h-9 text-xs"
            placeholder="Natural-language builder: describe a workflow to auto-generate nodes and approval gates..."
            value={nlPrompt}
            onChange={(e) => setNlPrompt(e.target.value)}
          />
          <Button
            size="sm"
            variant="secondary"
            disabled={!nlPrompt.trim() || generateMutation.isPending}
            onClick={() => generateMutation.mutate()}
          >
            <Sparkles className="h-3.5 w-3.5" />
            {generateMutation.isPending ? "Generating..." : "Generate Graph"}
          </Button>
        </CardContent>
      </Card>

      {validationMsg ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/20 px-3 py-2 text-xs text-emerald-200">
          {validationMsg}
        </div>
      ) : null}
      {errorMsg ? (
        <div className="rounded-lg border border-red-500/30 bg-red-950/20 px-3 py-2 text-xs text-red-300">
          {errorMsg}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-6">
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Node Palette</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5">
            {NODE_TYPES_PALETTE.map((item) => (
              <Button
                key={item.type}
                variant="outline"
                size="sm"
                className="w-full justify-start text-xs"
                onClick={() => addPaletteNode(item.type, item.label)}
              >
                <Plus className="h-3.5 w-3.5 text-[#3B82F6]" />
                {item.label}
              </Button>
            ))}
          </CardContent>
        </Card>

        <Card className="lg:col-span-4 overflow-hidden">
          <div className="h-[540px] w-full bg-[#090D18]">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, node) => setSelectedNodeId(node.id)}
              fitView
              colorMode="dark"
            >
              <Background color="#1E293B" gap={20} />
              <Controls />
              <MiniMap style={{ backgroundColor: "#111827" }} nodeColor="#3B82F6" />
            </ReactFlow>
          </div>
        </Card>

        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle>Node Inspector</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {selectedNode ? (
              <>
                <div>
                  <div className="text-slate-400 mb-1">Type</div>
                  <Badge variant="purple">
                    {String((selectedNode.data as Record<string, unknown>)?.nodeType ?? "node")}
                  </Badge>
                </div>
                <div className="space-y-1">
                  <label className="text-slate-400">Label</label>
                  <Input
                    className="h-8 text-xs"
                    value={String((selectedNode.data as Record<string, unknown>)?.label ?? "")}
                    onChange={(e) => {
                      const val = e.target.value;
                      setNodes((nds) =>
                        nds.map((n) =>
                          n.id === selectedNode.id ? { ...n, data: { ...n.data, label: val } } : n
                        )
                      );
                    }}
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-slate-400">Config (JSON)</label>
                  <Textarea
                    rows={5}
                    className="font-mono text-[11px]"
                    value={JSON.stringify((selectedNode.data as Record<string, unknown>)?.config ?? {}, null, 2)}
                    onChange={(e) => {
                      try {
                        const parsed = JSON.parse(e.target.value);
                        setNodes((nds) =>
                          nds.map((n) =>
                            n.id === selectedNode.id ? { ...n, data: { ...n.data, config: parsed } } : n
                          )
                        );
                      } catch {
                        // Allow typing intermediate invalid JSON
                      }
                    }}
                  />
                </div>
              </>
            ) : (
              <p className="text-slate-400">Click any node on the canvas to inspect or edit its label and config.</p>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}

export default function VisualWorkflowBuilderPage() {
  return (
    <Suspense fallback={<div className="p-8 text-xs text-slate-400">Loading Visual Workflow Builder...</div>}>
      <BuilderInner />
    </Suspense>
  );
}
