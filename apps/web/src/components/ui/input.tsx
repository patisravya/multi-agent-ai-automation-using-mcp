import * as React from "react";
import { cn } from "@/lib/utils";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => (
    <input
      ref={ref}
      className={cn(
        "h-9 w-full rounded-lg border border-[#1E293B] bg-[#090D18] px-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-[#3B82F6] focus:outline-none",
        className
      )}
      {...props}
    />
  )
);
Input.displayName = "Input";

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea
    ref={ref}
    className={cn(
      "w-full rounded-lg border border-[#1E293B] bg-[#090D18] p-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-[#3B82F6] focus:outline-none",
      className
    )}
    {...props}
  />
));
Textarea.displayName = "Textarea";
