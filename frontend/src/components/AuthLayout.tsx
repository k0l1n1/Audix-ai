"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { AudioLines, Check } from "lucide-react";
import { Logo } from "@/components/Logo";

const POINTS = [
  "Live transcription with timestamps",
  "Speaker identification and renaming",
  "Summaries, decisions and action items",
  "Ask questions about any recording",
];

export function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer: ReactNode;
}) {
  return (
    <div className="flex min-h-screen bg-paper">
      <aside className="relative hidden w-[46%] flex-col justify-between overflow-hidden bg-ink p-10 text-white lg:flex xl:p-14">
        <div className="pointer-events-none absolute -right-24 top-10 h-80 w-80 rounded-full bg-gold/25 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -left-16 h-80 w-80 rounded-full bg-gold/15 blur-3xl" />

        <Link href="/" className="relative inline-flex items-center gap-2.5 text-white">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/10">
            <span className="flex h-4 items-end gap-[2.5px]">
              <span className="h-2 w-[2.5px] rounded-full bg-gold-soft" />
              <span className="h-4 w-[2.5px] rounded-full bg-gold" />
              <span className="h-3 w-[2.5px] rounded-full bg-gold-soft" />
              <span className="h-[7px] w-[2.5px] rounded-full bg-gold" />
            </span>
          </span>
          <span className="text-[1.05rem] font-semibold tracking-tight">
            Vox<span className="text-gold-soft">AI</span>
          </span>
        </Link>

        <div className="relative">
          <p className="eyebrow text-gold-soft">Voice intelligence platform</p>
          <h2 className="mt-4 max-w-md font-display text-[2.4rem] leading-[1.1] tracking-tight">
            Every Conversation.
            <br />
            <span className="text-gold-soft">Intelligently Understood.</span>
          </h2>
          <ul className="mt-8 space-y-3">
            {POINTS.map((point) => (
              <li key={point} className="flex items-center gap-3 text-sm text-white/75">
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-gold/25 text-gold-soft">
                  <Check className="h-3 w-3" />
                </span>
                {point}
              </li>
            ))}
          </ul>
        </div>

        <div className="relative flex items-center gap-2 text-xs text-white/45">
          <AudioLines className="h-3.5 w-3.5" />
          Record only with the consent of all participants.
        </div>
      </aside>

      <main className="flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md">
          <div className="mb-8 lg:hidden">
            <Logo />
          </div>
          <h1 className="font-display text-3xl tracking-tight text-ink">{title}</h1>
          <p className="mt-2 text-sm leading-relaxed text-muted">{subtitle}</p>
          <div className="mt-7">{children}</div>
          <div className="mt-6 text-center text-sm text-muted">{footer}</div>
        </div>
      </main>
    </div>
  );
}
