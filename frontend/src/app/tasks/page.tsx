"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  CalendarClock,
  Check,
  CheckSquare,
  Clock,
  Loader2,
  Search,
  Trash2,
  UserRound,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { ApiError, api } from "@/lib/api";
import { formatDuration } from "@/lib/format";
import type { GlobalActionItem } from "@/lib/types";

const PRIORITY_STYLES: Record<string, string> = {
  high: "border-[#f0d3cc] bg-[#fdf4f1] text-[#8c3324]",
  medium: "border-[#ecdfbd] bg-gold-soft text-gold-strong",
  low: "border-line bg-mist text-muted",
};

export default function TasksPage() {
  return (
    <AppShell>
      <TasksContent />
    </AppShell>
  );
}

function TasksContent() {
  const [items, setItems] = useState<GlobalActionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"open" | "completed" | "">("open");
  const [priority, setPriority] = useState("");
  const [search, setSearch] = useState("");
  const [debounced, setDebounced] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(search.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api.listAllActionItems({
      status: statusFilter || undefined,
      priority: priority || undefined,
      q: debounced || undefined,
    }).then((data) => {
      if (!cancelled) setItems(data);
    }).catch((err) => {
      if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load action items.");
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => { cancelled = true; };
  }, [statusFilter, priority, debounced]);

  const toggle = async (item: GlobalActionItem) => {
    setBusyId(item.id);
    setError(null);
    const nextStatus = item.status === "completed" ? "pending" : "completed";
    try {
      await api.updateActionItem(item.id, { status: nextStatus });
      setItems((prev) =>
        statusFilter === "open" && nextStatus === "completed"
          ? prev.filter((x) => x.id !== item.id)
          : statusFilter === "completed" && nextStatus !== "completed"
            ? prev.filter((x) => x.id !== item.id)
            : prev.map((x) => (x.id === item.id ? { ...x, status: nextStatus } : x)),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update task.");
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (item: GlobalActionItem) => {
    if (!window.confirm(`Delete “${item.title}”? This cannot be undone.`)) return;
    setBusyId(item.id);
    setError(null);
    try {
      await api.deleteActionItem(item.id);
      setItems((prev) => prev.filter((x) => x.id !== item.id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete task.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Tasks"
        title="Action items inbox"
        subtitle="Track, complete, and jump back to the exact spoken moment for every task across your recordings."
        actions={
          <Link href="/recordings" className="btn btn-ghost">
            Open library
          </Link>
        }
      />

      <div className="card mb-5 flex flex-col gap-3 p-4 md:flex-row md:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
          <input
            className="input pl-10"
            placeholder="Filter tasks by title, owner, or meeting…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Filter tasks"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              { value: "open", label: "Open" },
              { value: "completed", label: "Completed" },
              { value: "", label: "All" },
            ] as const
          ).map((opt) => (
            <button
              key={opt.label}
              aria-pressed={statusFilter === opt.value}
              type="button"
              onClick={() => setStatusFilter(opt.value)}
              className={`chip cursor-pointer transition-colors ${statusFilter === opt.value ? "chip-gold" : "hover:border-gold"}`}
            >
              {opt.label}
            </button>
          ))}
          <select
            className="input w-auto"
            value={priority}
            onChange={(e) => setPriority(e.target.value)}
            aria-label="Priority filter"
          >
            <option value="">Any priority</option>
            <option value="high">High priority</option>
            <option value="medium">Medium priority</option>
            <option value="low">Low priority</option>
          </select>
        </div>
      </div>

      {error && <Notice tone="error" className="mb-5">{error}</Notice>}

      {loading ? (
        <div className="space-y-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="skeleton h-24" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="card flex flex-col items-center justify-center px-6 py-14 text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-mist text-muted">
            <CheckSquare className="h-5 w-5" />
          </span>
          <p className="mt-4 font-medium text-ink">No matching action items</p>
          <p className="mt-1 max-w-sm text-sm text-muted">
            Tasks extracted from your meetings or added manually appear here.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => {
            const done = item.status === "completed";
            const busy = busyId === item.id;
            const targetUrl =
              item.source_timestamp !== null && item.source_timestamp !== undefined
                ? `/recordings/${item.recording_id}?t=${Math.floor(item.source_timestamp)}`
                : `/recordings/${item.recording_id}`;

            return (
              <article key={item.id} className={`card p-5 transition-colors ${done ? "bg-paper" : ""}`}>
                <div className="flex items-start gap-3.5">
                  <button
                    type="button"
                    onClick={() => void toggle(item)}
                    disabled={busy}
                    className={`mt-0.5 flex h-5 w-5 shrink-0 cursor-pointer items-center justify-center rounded-md border transition-colors ${
                      done ? "border-gold bg-gold text-white" : "border-[#cfcbbf] bg-white hover:border-gold"
                    }`}
                    aria-label={done ? `Reopen ${item.title}` : `Complete ${item.title}`}
                  >
                    {busy ? <Loader2 className="h-3 w-3 animate-spin text-muted" /> : done ? <Check className="h-3.5 w-3.5" /> : null}
                  </button>

                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className={`text-[0.96rem] font-semibold ${done ? "text-muted line-through" : "text-ink"}`}>
                        {item.title}
                      </h2>
                      <Link href={targetUrl} className="inline-flex items-center gap-1 text-xs font-medium text-gold-strong hover:underline">
                        {item.recording_title}
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </Link>
                    </div>
                    {item.description && (
                      <p className="mt-1 text-sm leading-relaxed text-muted">{item.description}</p>
                    )}
                    <div className="mt-3 flex flex-wrap items-center gap-1.5">
                      <span className="chip">
                        <UserRound className="h-3 w-3" />
                        {item.assigned_to || "Owner not mentioned"}
                      </span>
                      <span className="chip">
                        <CalendarClock className="h-3 w-3" />
                        {item.deadline || "No deadline stated"}
                      </span>
                      <span className={`chip ${PRIORITY_STYLES[item.priority] || ""}`}>{item.priority} priority</span>
                      {item.source_timestamp !== null && item.source_timestamp !== undefined && (
                        <Link href={targetUrl} className="chip transition-colors hover:border-gold hover:text-gold-strong">
                          <Clock className="h-3 w-3" />
                          {formatDuration(item.source_timestamp)}
                        </Link>
                      )}
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => void remove(item)}
                    disabled={busy}
                    className="btn btn-subtle btn-sm btn-icon hover:text-danger"
                    aria-label={`Delete ${item.title}`}
                    title="Delete task"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}
