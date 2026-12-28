import type { ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from "lucide-react";

type Tone = "error" | "warning" | "info" | "success";

const TONES: Record<Tone, { box: string; icon: ReactNode }> = {
  error: {
    box: "border-[#f0d3cc] bg-[#fdf4f1] text-[#8c3324]",
    icon: <AlertCircle className="h-4 w-4 shrink-0" />,
  },
  warning: {
    box: "border-[#ecdfbd] bg-gold-soft text-gold-strong",
    icon: <TriangleAlert className="h-4 w-4 shrink-0" />,
  },
  info: {
    box: "border-line bg-mist text-muted",
    icon: <Info className="h-4 w-4 shrink-0" />,
  },
  success: {
    box: "border-[#cfe5d4] bg-[#f1f8f2] text-[#276b3a]",
    icon: <CheckCircle2 className="h-4 w-4 shrink-0" />,
  },
};

export function Notice({
  tone = "info",
  children,
  action,
  className = "",
}: {
  tone?: Tone;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const config = TONES[tone];
  return (
    <div className={`flex flex-wrap items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm ${config.box} ${className}`} role={tone === "error" ? "alert" : "status"}>
      <span className="mt-0.5">{config.icon}</span>
      <div className="min-w-0 flex-1 leading-relaxed">{children}</div>
      {action && <div className="w-full sm:w-auto">{action}</div>}
    </div>
  );
}
