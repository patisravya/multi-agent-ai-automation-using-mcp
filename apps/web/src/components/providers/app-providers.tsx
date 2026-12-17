"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  apiFetch,
  AuthResponse,
  getStoredToken,
  getStoredWorkspaceId,
  setStoredToken,
  setStoredWorkspaceId,
  UserOut,
  WorkspaceOut,
} from "@/lib/api";

interface AuthContextValue {
  user: UserOut | null;
  workspaces: WorkspaceOut[];
  activeWorkspace: WorkspaceOut | null;
  authMode: string;
  isLoading: boolean;
  setActiveWorkspaceId: (id: string) => void;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    workspace_name?: string;
  }) => Promise<void>;
  logout: () => void;
  refreshSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AppProviders");
  }
  return ctx;
}

export function AppProviders({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            retry: 1,
          },
        },
      })
  );

  const [user, setUser] = useState<UserOut | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceOut[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceIdState] = useState<string | null>(null);
  const [authMode, setAuthMode] = useState<string>("local");
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const applyWorkspaceSelection = useCallback((list: WorkspaceOut[]) => {
    const stored = getStoredWorkspaceId();
    const match = list.find((w) => w.id === stored) ?? list[0] ?? null;
    if (match) {
      setStoredWorkspaceId(match.id);
      setActiveWorkspaceIdState(match.id);
    } else {
      setStoredWorkspaceId(null);
      setActiveWorkspaceIdState(null);
    }
  }, []);

  const refreshSession = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setWorkspaces([]);
      setIsLoading(false);
      return;
    }
    try {
      const me = await apiFetch<{
        auth_mode: string;
        user: UserOut;
        workspaces: WorkspaceOut[];
      }>("/auth/me");
      setUser(me.user);
      setWorkspaces(me.workspaces);
      setAuthMode(me.auth_mode);
      applyWorkspaceSelection(me.workspaces);
    } catch {
      setStoredToken(null);
      setStoredWorkspaceId(null);
      setUser(null);
      setWorkspaces([]);
    } finally {
      setIsLoading(false);
    }
  }, [applyWorkspaceSelection]);

  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const setActiveWorkspaceId = useCallback(
    (id: string) => {
      setStoredWorkspaceId(id);
      setActiveWorkspaceIdState(id);
      queryClient.invalidateQueries();
    },
    [queryClient]
  );

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await apiFetch<AuthResponse>("/auth/login", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify({ email, password }),
      });
      setStoredToken(res.access_token);
      setUser(res.user);
      setWorkspaces(res.workspaces);
      setAuthMode(res.auth_mode);
      applyWorkspaceSelection(res.workspaces);
      queryClient.clear();
    },
    [applyWorkspaceSelection, queryClient]
  );

  const register = useCallback(
    async (payload: {
      email: string;
      password: string;
      full_name: string;
      workspace_name?: string;
    }) => {
      const res = await apiFetch<AuthResponse>("/auth/register", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify(payload),
      });
      setStoredToken(res.access_token);
      setUser(res.user);
      setWorkspaces(res.workspaces);
      setAuthMode(res.auth_mode);
      applyWorkspaceSelection(res.workspaces);
      queryClient.clear();
    },
    [applyWorkspaceSelection, queryClient]
  );

  const logout = useCallback(() => {
    setStoredToken(null);
    setStoredWorkspaceId(null);
    setUser(null);
    setWorkspaces([]);
    setActiveWorkspaceIdState(null);
    queryClient.clear();
  }, [queryClient]);

  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId) ?? workspaces[0] ?? null;

  return (
    <QueryClientProvider client={queryClient}>
      <AuthContext.Provider
        value={{
          user,
          workspaces,
          activeWorkspace,
          authMode,
          isLoading,
          setActiveWorkspaceId,
          login,
          register,
          logout,
          refreshSession,
        }}
      >
        {children}
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
