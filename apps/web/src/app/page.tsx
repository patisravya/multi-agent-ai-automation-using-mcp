"use client";

import { OverviewDashboardView } from "@/components/dashboard/overview-dashboard";
import { DynamicHomepage } from "@/components/home/dynamic-homepage";
import { useAuth } from "@/components/providers/app-providers";

export default function HomePage() {
  const { user } = useAuth();

  if (user) {
    return <OverviewDashboardView />;
  }

  return <DynamicHomepage />;
}
