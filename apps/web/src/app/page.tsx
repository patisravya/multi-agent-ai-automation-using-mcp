"use client";

import { OverviewDashboardView } from "@/components/dashboard/overview-dashboard";
import { DynamicHomepage } from "@/components/home/dynamic-homepage";
import { useAuth } from "@/components/providers/app-providers";
import { LoadingState } from "@/components/ui/state-views";

export default function HomePage() {
  const { user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#090D18] p-8">
        <LoadingState label="Initializing AgentFlow AI..." />
      </div>
    );
  }

  if (!user) {
    return <DynamicHomepage />;
  }

  return <OverviewDashboardView />;
}
