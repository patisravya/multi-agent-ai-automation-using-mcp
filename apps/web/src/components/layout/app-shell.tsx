"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Bot,
  BrainCircuit,
  CalendarClock,
  CheckCircle2,
  GitBranch,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Network,
  Play,
  Plus,
  Settings,
  ShieldAlert,
  Sliders,
  Sparkles,
  Store,
  Workflow,
  X,
} from "lucide-react";
import { useAuth } from "@/components/providers/app-providers";
import { apiFetch, WorkspaceOut } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LoadingState } from "@/components/ui/state-views";

const NAV_GROUPS = [
  {
    label: "Core",
    items: [
      { href: "/", label: "Overview Dashboard", icon: LayoutDashboard },
      { href: "/playground", label: "AI Playground", icon: Sparkles },
    ],
  },
  {
    label: "Agents & Workflows",
    items: [
      { href: "/agents", label: "Agent Management", icon: Bot },
      { href: "/agents/config", label: "Agent Configuration", icon: Sliders },
      { href: "/workflows", label: "Workflow Management", icon: Workflow },
      { href: "/workflows/builder", label: "Visual Workflow Builder", icon: GitBranch },
    ],
  },
  {
    label: "MCP Ecosystem",
    items: [
      { href: "/mcp", label: "MCP Integration Hub", icon: Network },
      { href: "/marketplace", label: "Integration Marketplace", icon: Store },
    ],
  },
  {
    label: "Operations & Governance",
    items: [
      { href: "/executions", label: "Execution Monitoring", icon: Play },
      { href: "/approvals", label: "Approval Center", icon: CheckCircle2 },
      { href: "/memory", label: "Agent Memory", icon: BrainCircuit },
      { href: "/observability", label: "Observability Center", icon: Activity },
      { href: "/schedules", label: "Automation Scheduler", icon: CalendarClock },
    ],
  },
  {
    label: "Administration",
    items: [
      { href: "/settings", label: "Workspace Settings", icon: Settings },
      { href: "/audit", label: "Security & Audit Logs", icon: ShieldAlert },
    ],
  },
];

export function AppShell({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, workspaces, activeWorkspace, isLoading, setActiveWorkspaceId, logout, refreshSession } =
    useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [creatingWs, setCreatingWs] = useState(false);
  const [newWsName, setNewWsName] = useState("");
  const [wsError, setWsError] = useState<string | null>(null);

  useEffect(() => {
    if (!isLoading && !user) {
      router.replace("/login");
    }
  }, [isLoading, user, router]);

  if (isLoading || !user) {
    return (
      <div className="min-h-screen bg-[#090D18] p-8">
        <LoadingState label="Verifying authenticated session..." />
      </div>
    );
  }

  async function handleCreateWorkspace(e: React.FormEvent) {
    e.preventDefault();
    if (!newWsName.trim()) return;
    setWsError(null);
    try {
      const created = await apiFetch<WorkspaceOut>("/workspaces", {
        method: "POST",
        body: JSON.stringify({ name: newWsName.trim() }),
      });
      await refreshSession();
      setActiveWorkspaceId(created.id);
      setNewWsName("");
      setCreatingWs(false);
    } catch (err) {
      setWsError(err instanceof Error ? err.message : "Failed to create workspace");
    }
  }

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#111827] border-r border-[#1E293B]">
      <div className="flex items-center justify-between border-b border-[#1E293B] px-4 py-4">
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#3B82F6]/15 border border-[#3B82F6]/40 text-[#3B82F6]">
            <KeyRound className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">AgentFlow AI</div>
            <div className="text-[10px] text-slate-400">Connect. Orchestrate. Automate.</div>
          </div>
        </Link>
        <button
          onClick={() => setMobileOpen(false)}
          className="rounded-md p-1 text-slate-400 hover:text-white lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Workspace Switcher */}
      <div className="border-b border-[#1E293B] p-3">
        <div className="mb-1.5 flex items-center justify-between text-[11px] font-medium uppercase tracking-wider text-slate-400">
          <span>Workspace</span>
          <button
            onClick={() => setCreatingWs((prev) => !prev)}
            className="inline-flex items-center gap-1 text-[#3B82F6] hover:text-blue-400"
            title="Create Workspace"
          >
            <Plus className="h-3 w-3" />
            New
          </button>
        </div>
        <select
          value={activeWorkspace?.id ?? ""}
          onChange={(e) => setActiveWorkspaceId(e.target.value)}
          className="h-9 w-full rounded-lg border border-[#1E293B] bg-[#090D18] px-2.5 text-xs font-medium text-slate-100 focus:border-[#3B82F6] focus:outline-none"
        >
          {workspaces.map((ws) => (
            <option key={ws.id} value={ws.id}>
              {ws.name} ({ws.role})
            </option>
          ))}
        </select>

        {creatingWs ? (
          <form onSubmit={handleCreateWorkspace} className="mt-2 space-y-2">
            <Input
              placeholder="Workspace name"
              value={newWsName}
              onChange={(e) => setNewWsName(e.target.value)}
              className="h-8 text-xs"
            />
            {wsError ? <p className="text-[11px] text-red-400">{wsError}</p> : null}
            <div className="flex gap-1.5">
              <Button type="submit" size="sm" className="flex-1 h-7 text-xs">
                Create
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 text-xs"
                onClick={() => setCreatingWs(false)}
              >
                Cancel
              </Button>
            </div>
          </form>
        ) : null}
      </div>

      {/* Navigation Links */}
      <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-4">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <div className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              {group.label}
            </div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : pathname === item.href ||
                      (item.href !== "/agents" &&
                        item.href !== "/workflows" &&
                        pathname.startsWith(item.href));
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={cn(
                      "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors",
                      active
                        ? "bg-[#3B82F6]/15 text-white border border-[#3B82F6]/30"
                        : "text-slate-400 hover:bg-[#090D18]/70 hover:text-slate-200 border border-transparent"
                    )}
                  >
                    <Icon
                      className={cn("h-4 w-4 shrink-0", active ? "text-[#3B82F6]" : "text-slate-500")}
                    />
                    <span className="truncate">{item.label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {/* User Footer */}
      <div className="border-t border-[#1E293B] p-3">
        <div className="flex items-center justify-between gap-2 rounded-lg bg-[#090D18] p-2.5 border border-[#1E293B]">
          <div className="min-w-0">
            <div className="truncate text-xs font-medium text-slate-100">{user.full_name}</div>
            <div className="truncate text-[11px] text-slate-400">{user.email}</div>
          </div>
          <button
            onClick={() => {
              logout();
              router.replace("/login");
            }}
            className="rounded-md p-1.5 text-slate-400 hover:bg-[#111827] hover:text-red-400"
            title="Sign out"
            aria-label="Sign out"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#090D18] text-slate-100 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 sticky top-0 h-screen">{sidebarContent}</aside>

      {/* Mobile Drawer */}
      {mobileOpen ? (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64 h-full">{sidebarContent}</div>
          <div className="flex-1 bg-black/60" onClick={() => setMobileOpen(false)} />
        </div>
      ) : null}

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-4 border-b border-[#1E293B] bg-[#090D18]/90 px-4 py-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-[#1E293B] bg-[#111827] p-2 text-slate-300 lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-lg font-semibold text-white">{title}</h1>
              {subtitle ? <p className="truncate text-xs text-slate-400">{subtitle}</p> : null}
            </div>
          </div>
          {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
        </header>

        <main className="flex-1 p-4 sm:p-6 space-y-6">{children}</main>
      </div>
    </div>
  );
}
