"use client";

import { memo } from "react";

export const Waveform = memo(function Waveform({
  levels,
  active,
  bars = 44,
  className = "",
}: {
  levels: number[];
  active: boolean;
  bars?: number;
  className?: string;
}) {
  const values = Array.from({ length: bars }, (_, i) => levels[i % Math.max(1, levels.length)] ?? 0);
  return (
    <div className={`flex h-20 items-center justify-center gap-[3px] ${className}`} aria-hidden="true">
      {values.map((value, index) => {
        const height = active ? Math.max(10, Math.min(100, value * 100)) : 8;
        const opacity = active ? 0.35 + value * 0.65 : 0.22;
        return (
          <span
            key={index}
            className="w-[3px] rounded-full bg-gold transition-[height,opacity] duration-100 ease-out"
            style={{ height: `${height}%`, opacity, minHeight: 5 }}
          />
        );
      })}
    </div>
  );
});
