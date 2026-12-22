import { Check, Clock, Loader2, X } from "lucide-react";

const MAP: Record<string, { label: string; className: string }> = {
  queued: { label: "Queued", className: "border-line bg-mist text-muted" },
  processing: { label: "Processing", className: "border-[#ecdfbd] bg-gold-soft text-gold-strong" },
  completed: { label: "Ready", className: "border-[#cfe5d4] bg-[#f1f8f2] text-[#276b3a]" },
  failed: { label: "Failed", className: "border-[#f0d3cc] bg-[#fdf4f1] text-[#8c3324]" },
};

export function StatusBadge({ status }: { status: string }) {
  const config = MAP[status] || { label: status, className: "border-line bg-mist text-muted" };
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[0.72rem] font-medium ${config.className}`}>
      {status === "processing" && <Loader2 className="h-3 w-3 animate-spin" />}
      {status === "queued" && <Clock className="h-3 w-3" />}
      {status === "completed" && <Check className="h-3 w-3" />}
      {status === "failed" && <X className="h-3 w-3" />}
      {config.label}
    </span>
  );
}
