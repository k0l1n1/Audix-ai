"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AudioLines, LayoutDashboard, LibraryBig, LogOut, Mic, Loader2 } from "lucide-react";
import { useRequireAuth } from "@/lib/auth";
import { Logo } from "./Logo";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/live", label: "Live Recording", icon: Mic },
  { href: "/recordings", label: "Library", icon: LibraryBig },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/recordings") return pathname === "/recordings" || pathname.startsWith("/recordings/");
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading, logout } = useRequireAuth();
  const pathname = usePathname() || "/dashboard";

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-paper">
        <div className="flex items-center gap-2.5 text-sm text-muted">
          <Loader2 className="h-4 w-4 animate-spin text-gold" />
          Loading your workspace…
        </div>
      </div>
    );
  }

  const initials = (user.full_name || user.email || "V")
    .split(/\s+/)
    .map((part) => part[0])
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <div className="min-h-screen bg-paper">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-line bg-white/80 px-5 py-6 backdrop-blur lg:flex">
        <div className="px-1.5">
          <Logo />
        </div>
        <p className="mt-2 px-1.5 text-[0.72rem] leading-relaxed text-faint">
          Every Conversation. Intelligently Understood.
        </p>

        <nav className="mt-8 flex flex-1 flex-col gap-1" aria-label="Main navigation">
          {NAV.map((item) => {
            const active = isActive(pathname, item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all ${
                  active ? "bg-ink text-white shadow-soft" : "text-muted hover:bg-mist hover:text-ink"
                }`}
              >
                <Icon className={`h-4 w-4 ${active ? "text-gold-soft" : "text-faint group-hover:text-gold"}`} />
                {item.label}
                {item.href === "/live" && !active && (
                  <span className="ml-auto h-1.5 w-1.5 rounded-full bg-gold animate-pulse-dot" />
                )}
              </Link>
            );
          })}
        </nav>

        <div className="mt-6 rounded-2xl border border-line bg-paper p-3.5">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gold-soft text-xs font-semibold text-gold-strong">
              {initials}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-ink">{user.full_name || "VoxAI user"}</p>
              <p className="truncate text-[0.72rem] text-faint">{user.email}</p>
            </div>
          </div>
          <button type="button" onClick={logout} className="btn btn-subtle btn-sm mt-3 w-full justify-start">
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </div>
      </aside>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-paper/90 px-4 py-3 backdrop-blur lg:hidden">
        <Logo />
        <div className="flex items-center gap-2">
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gold-soft text-[0.68rem] font-semibold text-gold-strong">
            {initials}
          </span>
          <button type="button" onClick={logout} className="btn btn-subtle btn-sm" aria-label="Sign out">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </header>

      <main className="min-h-screen px-4 pb-28 pt-6 sm:px-6 lg:pb-14 lg:pl-64 lg:pr-8 lg:pt-10">
        <div className="mx-auto w-full max-w-5xl">{children}</div>
      </main>

      {/* Mobile bottom nav */}
      <nav
        className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-around border-t border-line bg-white/95 px-4 py-2 backdrop-blur lg:hidden"
        aria-label="Main navigation"
      >
        {NAV.map((item) => {
          const active = isActive(pathname, item.href);
          const Icon = item.icon;
          const isLive = item.href === "/live";
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`flex flex-col items-center gap-1 rounded-xl px-4 py-1.5 text-[0.66rem] font-medium transition-colors ${
                active ? "text-ink" : "text-faint"
              }`}
            >
              {isLive ? (
                <span className={`flex h-10 w-10 items-center justify-center rounded-full ${active ? "bg-ink text-white" : "bg-gold-soft text-gold-strong"}`}>
                  <AudioLines className="h-4 w-4" />
                </span>
              ) : (
                <Icon className={`h-[18px] w-[18px] ${active ? "text-gold" : ""}`} />
              )}
              {item.label.split(" ")[0]}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
