"use client";

import { motion } from "framer-motion";

export function Waveform({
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
        return (
          <motion.span
            key={index}
            className="w-[3px] rounded-full bg-gold"
            animate={{ height: `${height}%`, opacity: active ? 0.35 + value * 0.65 : 0.22 }}
            transition={{ duration: 0.12, ease: "easeOut" }}
            style={{ minHeight: 5 }}
          />
        );
      })}
    </div>
  );
}
