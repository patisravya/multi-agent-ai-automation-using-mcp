import type { Metadata } from "next";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "./globals.css";
import { AppProviders } from "@/components/providers/app-providers";

export const metadata: Metadata = {
  title: "AgentFlow AI — Connect. Orchestrate. Automate. Evolve.",
  description:
    "Production AI Agent Orchestration, Model Context Protocol (MCP) Integration Hub, and Intelligent Workflow Automation.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="font-sans antialiased bg-[#090D18] text-slate-100">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
