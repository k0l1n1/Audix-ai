"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AudioLines,
  CheckSquare,
  Clock,
  LayoutDashboard,
  LibraryBig,
  Loader2,
  LogOut,
  Mic,
  Search,
} from "lucide-react";
import { api } from "@/lib/api";
import { useRequireAuth } from "@/lib/auth";
import { formatDuration } from "@/lib/format";
import type { SearchMatch } from "@/lib/types";
import { Logo } from "./Logo";
import { Modal } from "./Modal";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/live", label: "Live Recording", icon: Mic },
  { href: "/recordings", label: "Library", icon: LibraryBig },
  { href: "/tasks", label: "Action Items", icon: CheckSquare },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/recordings") return pathname === "/recordings" || pathname.startsWith("/recordings/");
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading, logout } = useRequireAuth();
  const pathname = usePathname() || "/dashboard";
  const router = useRouter();

  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [matches, setMatches] = useState<SearchMatch[]>([]);
  const [searchError, setSearchError] = useState<string | null>(null);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!searchOpen && document.querySelector("dialog[open]")) return;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [searchOpen]);

  useEffect(() => {
    if (!searchOpen) return;
    const trimmed = query.trim();
    if (!trimmed) {
      setMatches([]);
      setSearchError(null);
      setSearching(false);
      return;
    }
    let cancelled = false;
    setMatches([]);
    setSearchError(null);
    setSearching(true);
    const timer = window.setTimeout(() => {
      api
        .searchLibrary(trimmed, 20)
        .then((res) => {
          if (!cancelled) {
            setMatches(res);
            setSearchError(null);
          }
        })
        .catch((err) => {
          if (!cancelled) setSearchError(err instanceof Error ? err.message : "Search failed.");
        })
        .finally(() => {
          if (!cancelled) setSearching(false);
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, searchOpen]);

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

  const openMatch = (match: SearchMatch) => {
    setSearchOpen(false);
    setQuery("");
    const suffix = match.start_time !== null && match.start_time !== undefined ? `?t=${Math.floor(match.start_time)}` : "";
    router.push(`/recordings/${match.recording_id}${suffix}`);
  };

  return (
    <div className="min-h-screen bg-paper">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-line bg-white/80 px-5 py-6 backdrop-blur lg:flex">
        <div className="px-1.5">
          <Logo href="/dashboard" />
        </div>
        <p className="mt-2 px-1.5 text-[0.72rem] leading-relaxed text-faint">
          Every Conversation. Intelligently Understood.
        </p>

        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          className="mt-6 flex items-center justify-between rounded-xl border border-line bg-paper px-3 py-2 text-xs text-muted transition-colors hover:border-gold hover:text-ink"
        >
          <span className="inline-flex items-center gap-2">
            <Search className="h-3.5 w-3.5 text-faint" />
            Search all meetings…
          </span>
          <kbd className="rounded border border-line bg-white px-1.5 py-0.5 text-[0.65rem] text-faint">Ctrl+K</kbd>
        </button>

        <nav className="mt-5 flex flex-1 flex-col gap-1" aria-label="Main navigation">
          {NAV.map((item) => {
            const active = isActive(pathname, item.href);
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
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
        <Logo href="/dashboard" />
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            className="btn btn-subtle btn-sm"
            aria-label="Quick search"
          >
            <Search className="h-4 w-4" />
          </button>
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gold-soft text-[0.68rem] font-semibold text-gold-strong">
            {initials}
          </span>
          <button type="button" onClick={logout} className="btn btn-subtle btn-sm" aria-label="Sign out">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </header>

      <main className="min-h-screen px-4 pb-28 pt-6 sm:px-6 lg:pb-14 lg:pl-72 lg:pr-8 lg:pt-10">
        <div className="mx-auto w-full max-w-5xl">{children}</div>
      </main>

      {/* Mobile bottom nav */}
      <nav
        className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-around border-t border-line bg-white/95 px-1 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] backdrop-blur lg:hidden"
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
                aria-current={active ? "page" : undefined}
              className={`flex flex-col items-center gap-1 rounded-xl px-3 py-1.5 text-[0.66rem] font-medium transition-colors ${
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
              {isLive ? "Live" : item.href === "/tasks" ? "Tasks" : item.label}
            </Link>
          );
        })}
      </nav>

      {/* Cross-recording search modal */}
      <Modal
        open={searchOpen}
        onClose={() => setSearchOpen(false)}
        title="Quick search"
        subtitle="Search across every recording title, summary, and spoken moment."
      >
        <div className="space-y-4">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
            <input
              data-initial-focus
              aria-label="Search meetings"
              className="input pl-10"
              placeholder="Search decisions, people, topics, or exact quotes…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          {searchError && <p className="text-xs text-danger">{searchError}</p>}

          <div className="scroll-slim max-h-80 space-y-2 overflow-y-auto">
            {searching && (
              <div className="flex items-center gap-2 py-4 text-xs text-muted">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-gold" />
                Searching across recordings…
              </div>
            )}
            {!searching && query.trim() && matches.length === 0 && !searchError && (
              <p className="py-6 text-center text-sm text-muted">No matches found for “{query.trim()}”.</p>
            )}
            {matches.map((match, idx) => (
              <button
                key={`${match.recording_id}-${match.segment_id || match.match_type}-${idx}`}
                type="button"
                onClick={() => openMatch(match)}
                className="flex w-full cursor-pointer flex-col gap-1 rounded-xl border border-line bg-paper p-3 text-left transition-colors hover:border-gold hover:bg-gold-soft/30"
              >
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-semibold text-ink">{match.recording_title}</span>
                  <span className="chip">{match.match_type}</span>
                  {match.start_time !== null && match.start_time !== undefined && (
                    <span className="chip chip-gold">
                      <Clock className="h-3 w-3" />
                      {formatDuration(match.start_time)}
                    </span>
                  )}
                  {match.speaker && <span className="text-muted">{match.speaker}</span>}
                </div>
                <p className="line-clamp-2 text-xs leading-relaxed text-muted">{match.snippet}</p>
              </button>
            ))}
          </div>
        </div>
      </Modal>
    </div>
  );
}
