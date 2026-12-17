import * as React from "react";
import { cn } from "@/lib/utils";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "outline" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", ...props }, ref) => {
    const variants = {
      primary: "bg-[#3B82F6] hover:bg-blue-500 text-white border border-blue-500/40",
      secondary: "bg-[#8B5CF6] hover:bg-purple-500 text-white border border-purple-500/40",
      outline: "bg-[#111827] hover:bg-[#162033] text-slate-200 border border-[#1E293B]",
      ghost: "bg-transparent hover:bg-[#111827] text-slate-300 border border-transparent",
      danger: "bg-red-600/90 hover:bg-red-500 text-white border border-red-500/40",
    };
    const sizes = {
      sm: "h-8 px-3 text-xs",
      md: "h-9 px-4 text-sm",
      lg: "h-10 px-5 text-sm",
    };

    return (
      <button
        ref={ref}
        className={cn(
          "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:opacity-50 disabled:pointer-events-none",
          variants[variant],
          sizes[size],
          className
        )}
        {...props}
      />
    );
  }
);
Button.displayName = "Button";
