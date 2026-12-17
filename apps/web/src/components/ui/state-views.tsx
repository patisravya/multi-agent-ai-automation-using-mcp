import { AlertTriangle, Inbox, Loader2 } from "lucide-react";
import { Button } from "./button";

export function LoadingState({ label = "Loading workspace data..." }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-3 rounded-xl border border-[#1E293B] bg-[#111827] py-12 text-sm text-slate-400">
      <Loader2 className="h-4 w-4 animate-spin text-[#3B82F6]" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#1E293B] bg-[#111827]/60 px-6 py-10 text-center">
      <div className="mb-3 rounded-lg border border-[#1E293B] bg-[#090D18] p-2.5 text-slate-400">
        <Inbox className="h-5 w-5" />
      </div>
      <h4 className="text-sm font-medium text-slate-200">{title}</h4>
      <p className="mt-1 max-w-md text-xs text-slate-400">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-red-500/30 bg-red-950/20 px-6 py-8 text-center">
      <AlertTriangle className="mb-2 h-5 w-5 text-red-400" />
      <p className="text-sm font-medium text-red-200">Unable to load data</p>
      <p className="mt-1 text-xs text-red-300/80">{message}</p>
      {onRetry ? (
        <Button variant="outline" size="sm" className="mt-4" onClick={onRetry}>
          Retry
        </Button>
      ) : null}
    </div>
  );
}
