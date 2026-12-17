"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { KeyRound, Loader2, Server } from "lucide-react";
import { useAuth } from "@/components/providers/app-providers";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getApiBaseUrl, setApiBaseUrl } from "@/lib/api";

export default function RegisterPage() {
  const router = useRouter();
  const { register } = useAuth();
  const [fullName, setFullName] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [apiUrl, setApiUrl] = useState("http://localhost:8000");
  const [showApiConfig, setShowApiConfig] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setApiUrl(getApiBaseUrl());
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    setApiBaseUrl(apiUrl);
    try {
      await register({
        full_name: fullName,
        workspace_name: workspaceName || undefined,
        email,
        password,
      });
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#090D18] flex items-center justify-center p-4">
      <Card className="w-full max-w-md border-[#1E293B] bg-[#111827]">
        <CardHeader className="space-y-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#8B5CF6]/15 border border-[#8B5CF6]/40 text-[#8B5CF6]">
              <KeyRound className="h-4 w-4" />
            </div>
            <div>
              <CardTitle className="text-base text-white">Create your AgentFlow AI account</CardTitle>
              <CardDescription>Provision an isolated workspace with 6 specialized agents.</CardDescription>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Full Name</label>
              <Input
                required
                placeholder="Alex Morgan"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Workspace Name</label>
              <Input
                placeholder="Engineering Automation"
                value={workspaceName}
                onChange={(e) => setWorkspaceName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Work Email</label>
              <Input
                type="email"
                required
                placeholder="alex@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Password (min 8 chars)</label>
              <Input
                type="password"
                required
                minLength={8}
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>

            <div className="pt-1">
              <button
                type="button"
                onClick={() => setShowApiConfig((v) => !v)}
                className="inline-flex items-center gap-1.5 text-[11px] text-slate-400 hover:text-slate-200"
              >
                <Server className="h-3 w-3" />
                Backend API: <span className="font-mono text-slate-300">{apiUrl}</span>
              </button>
              {showApiConfig ? (
                <div className="mt-2 space-y-1">
                  <Input
                    type="url"
                    placeholder="http://localhost:8000"
                    value={apiUrl}
                    onChange={(e) => setApiUrl(e.target.value)}
                    className="h-8 text-xs font-mono"
                  />
                  <p className="text-[11px] text-slate-500">
                    Point to your running FastAPI server (local or cloud deployment).
                  </p>
                </div>
              ) : null}
            </div>

            {error ? (
              <div className="rounded-lg border border-red-500/30 bg-red-950/30 px-3 py-2 text-xs text-red-300">
                {error}
              </div>
            ) : null}
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Create Workspace & Continue
            </Button>
          </form>
          <p className="mt-4 text-center text-xs text-slate-400">
            Already registered?{" "}
            <Link href="/login" className="text-[#3B82F6] hover:underline">
              Sign in
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
