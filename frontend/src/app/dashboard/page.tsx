"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import {
  ArrowRight,
  AudioLines,
  CheckSquare,
  Clock,
  FileText,
  Lightbulb,
  Loader2,
  Mic,
  Sparkles,
  Upload,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { RecordingCard } from "@/components/RecordingCard";
import { UploadDialog } from "@/components/UploadDialog";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatLongDuration, relativeTime } from "@/lib/format";
import type { Folder, Health, RecordingListItem, Stats } from "@/lib/types";

function greetingForNow(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function StatCard({
  icon,
  label,
  value,
  hint,
  accent = false,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  hint: string;
  accent?: boolean;
}) {
  return (
    <div className={`card p-5 ${accent ? "border-[#ecdfbd] bg-gradient-to-br from-white to-gold-soft/50" : ""}`}>
      <div className="flex items-center justify-between">
        <p className="text-[0.72rem] font-semibold uppercase tracking-[0.09em] text-muted">{label}</p>
        <span className={`flex h-8 w-8 items-center justify-center rounded-lg ${accent ? "bg-white text-gold-strong" : "bg-mist text-muted"}`}>
          {icon}
        </span>
      </div>
      <p className="mt-3 font-display text-[2rem] leading-none tracking-tight text-ink">{value}</p>
      <p className="mt-2 text-xs text-faint">{hint}</p>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <AppShell>
      <DashboardContent />
    </AppShell>
  );
}

function DashboardContent() {
  const { user } = useAuth();
  const router = useRouter();
  const [stats, setStats] = useState<Stats | null>(null);
  const [recordings, setRecordings] = useState<RecordingListItem[]>([]);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [statsRes, recsRes, foldersRes, healthRes] = await Promise.all([
        api.stats(),
        api.listRecordings({ limit: 6 }),
        api.listFolders(),
        api.health().catch(() => null),
      ]);
      setStats(statsRes);
      setRecordings(recsRes);
      setFolders(foldersRes);
      setHealth(healthRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // Refresh recent recordings while any of them is still processing.
  useEffect(() => {
    const busy = recordings.some((r) => r.status === "queued" || r.status === "processing");
    if (!busy) return;
    const timer = window.setInterval(() => {
      void api
        .listRecordings({ limit: 6 })
        .then(setRecordings)
        .then(() => api.stats().then(setStats).catch(() => undefined))
        .catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [recordings]);

  const folderName = (id: string | null) => folders.find((f) => f.id === id)?.name;
  const firstName = (user?.full_name || user?.email || "there").split(/[\s@]/)[0];
  const dateLine = new Date().toLocaleDateString(undefined, {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

  const formatHours = (value: number) => {
    if (value >= 10) return `${value.toFixed(0)}h`;
    if (value >= 1) return `${value.toFixed(1)}h`;
    return `${value.toFixed(2)}h`;
  };
  const formatCount = (value: number) => value.toLocaleString();

  return (
    <>
      <PageHeader
        eyebrow={dateLine}
        title={`${greetingForNow()}, ${firstName}.`}
        subtitle="Here is what your conversations are saying."
        actions={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setUploadOpen(true)}>
              <Upload className="h-4 w-4" />
              Upload audio
            </button>
            <Link href="/live" className="btn btn-gold">
              <Mic className="h-4 w-4" />
              Start live recording
            </Link>
          </>
        }
      />

      {error && (
        <Notice
          tone="error"
          className="mb-6"
          action={
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()}>
              Retry
            </button>
          }
        >
          {error}
        </Notice>
      )}

      {health && !health.ai.llm_configured && (
        <Notice tone="info" className="mb-6">
          Transcription runs locally, but AI summaries, action items, translation and AI chat need an LLM key. Set{" "}
          <code className="rounded bg-white/70 px-1.5 py-0.5 text-[0.75rem]">LLM_API_KEY</code> (or{" "}
          <code className="rounded bg-white/70 px-1.5 py-0.5 text-[0.75rem]">OPENAI_API_KEY</code>) and{" "}
          <code className="rounded bg-white/70 px-1.5 py-0.5 text-[0.75rem]">LLM_PROVIDER=openai</code> in{" "}
          <code className="rounded bg-white/70 px-1.5 py-0.5 text-[0.75rem]">.env</code> to enable them. Any
          OpenAI-compatible endpoint (OpenAI, Groq, Gemini, OpenRouter) works.
        </Notice>
      )}

      {/* Stats */}
      <section aria-label="Workspace statistics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {loading && !stats
          ? Array.from({ length: 4 }).map((_, i) => <div key={i} className="skeleton h-[132px]" />)
          : (
              [
                {
                  icon: <Clock className="h-4 w-4" />,
                  label: "Recording hours",
                  value: formatHours(stats?.total_hours ?? 0),
                  hint: stats
                    ? `${formatLongDuration(stats.total_duration_seconds)} across ${stats.total_recordings} recording${stats.total_recordings === 1 ? "" : "s"}`
                    : "—",
                },
                {
                  icon: <FileText className="h-4 w-4" />,
                  label: "Transcribed words",
                  value: formatCount(stats?.total_words ?? 0),
                  hint: stats ? `${stats.language_count} language${stats.language_count === 1 ? "" : "s"} detected` : "—",
                },
                {
                  icon: <Sparkles className="h-4 w-4" />,
                  label: "Meetings processed",
                  value: formatCount(stats?.meetings_processed ?? 0),
                  hint: stats ? `${stats.completed_action_items} action item${stats.completed_action_items === 1 ? "" : "s"} completed` : "—",
                },
                {
                  icon: <CheckSquare className="h-4 w-4" />,
                  label: "Pending action items",
                  value: formatCount(stats?.pending_action_items ?? 0),
                  hint: stats?.pending_action_items ? "Open Action Items to manage tasks" : "Nothing waiting for you",
                  accent: (stats?.pending_action_items ?? 0) > 0,
                  href: "/tasks",
                },
              ] as const
            ).map((card) => (
              <div key={card.label} className="contents">
                {"href" in card && card.href ? (
                  <Link href={card.href} className="block transition-transform hover:-translate-y-0.5">
                    <StatCard icon={card.icon} label={card.label} value={card.value} hint={card.hint} accent={card.accent} />
                  </Link>
                ) : (
                  <StatCard icon={card.icon} label={card.label} value={card.value} hint={card.hint} accent={"accent" in card ? card.accent : false} />
                )}
              </div>
            ))}
      </section>

      {/* First-run help */}
      {!loading && stats && stats.total_recordings === 0 && (
        <section className="card mt-8 overflow-hidden">
          <div className="grid gap-0 md:grid-cols-[1.1fr_0.9fr]">
            <div className="p-7">
              <p className="eyebrow">Get started</p>
              <h2 className="section-title mt-2">Turn your first conversation into notes in minutes.</h2>
              <ol className="mt-5 space-y-3 text-sm text-muted">
                <li className="flex gap-3">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gold-soft text-xs font-semibold text-gold-strong">1</span>
                  Start a live recording, or upload an existing audio file.
                </li>
                <li className="flex gap-3">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gold-soft text-xs font-semibold text-gold-strong">2</span>
                  VoxAI transcribes, labels speakers, summarises and extracts action items.
                </li>
                <li className="flex gap-3">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gold-soft text-xs font-semibold text-gold-strong">3</span>
                  Read the report, ask the assistant questions, and export PDF, DOCX or subtitles.
                </li>
              </ol>
              <div className="mt-6 flex flex-wrap gap-2">
                <Link href="/live" className="btn btn-gold">
                  <Mic className="h-4 w-4" />
                  Start live recording
                </Link>
                <button type="button" className="btn btn-ghost" onClick={() => setUploadOpen(true)}>
                  <Upload className="h-4 w-4" />
                  Upload audio
                </button>
              </div>
            </div>
            <div className="relative hidden items-center justify-center bg-ink p-8 md:flex">
              <div className="pointer-events-none absolute -right-16 -top-16 h-56 w-56 rounded-full bg-gold/25 blur-3xl" />
              <div className="relative text-center">
                <AudioLines className="mx-auto h-10 w-10 text-gold" />
                <p className="mt-4 font-display text-2xl leading-snug text-white">
                  Every Conversation.
                  <br />
                  <span className="text-gold-soft">Intelligently Understood.</span>
                </p>
              </div>
            </div>
          </div>
        </section>
      )}

      {/* Recent recordings */}
      <section className="mt-10">
        <div className="mb-4 flex items-end justify-between gap-4">
          <div>
            <h2 className="section-title">Recent recordings</h2>
            <p className="mt-1 text-sm text-muted">Your latest conversations and their processing state.</p>
          </div>
          <Link href="/recordings" className="btn btn-subtle btn-sm">
            View library
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {loading && recordings.length === 0 ? (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="skeleton h-48" />
            ))}
          </div>
        ) : recordings.length === 0 ? (
          <div className="card flex flex-col items-center justify-center px-6 py-12 text-center">
            <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-mist text-muted">
              <AudioLines className="h-5 w-5" />
            </span>
            <p className="mt-4 font-medium text-ink">No recordings yet</p>
            <p className="mt-1 max-w-sm text-sm text-muted">
              Start a live recording or upload an audio file. It will appear here with its transcript and insights.
            </p>
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {recordings.map((item) => (
              <RecordingCard key={item.id} item={item} folderName={folderName(item.folder_id)} />
            ))}
          </div>
        )}
      </section>

      {/* Recent AI insights */}
      <section className="mt-10">
        <div className="mb-4">
          <h2 className="section-title">Recent AI insights</h2>
          <p className="mt-1 text-sm text-muted">Decisions and key points pulled from your newest meetings.</p>
        </div>
        {loading && !stats ? (
          <div className="skeleton h-40" />
        ) : stats && stats.recent_insights.length > 0 ? (
          <div className="grid gap-3 md:grid-cols-2">
            {stats.recent_insights.map((insight, index) => (
              <Link
                key={`${insight.recording_id}-${index}`}
                href={`/recordings/${insight.recording_id}`}
                className="card group flex items-start gap-3.5 p-4 transition-all hover:-translate-y-0.5 hover:shadow-lift"
              >
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gold-soft text-gold-strong">
                  <Lightbulb className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`chip ${insight.kind === "decision" ? "chip-gold" : ""}`}>{insight.kind}</span>
                    <span className="truncate text-xs text-faint">{insight.recording_title}</span>
                  </div>
                  <p className="mt-2 text-sm leading-relaxed text-ink">{insight.text}</p>
                  <p className="mt-1.5 text-[0.72rem] text-faint">{relativeTime(insight.created_at)}</p>
                </div>
              </Link>
            ))}
          </div>
        ) : (
          <div className="card flex flex-col items-center justify-center px-6 py-10 text-center">
            <Lightbulb className="h-5 w-5 text-faint" />
            <p className="mt-3 text-sm text-muted">
              Decisions and key points from processed meetings will show up here.
            </p>
          </div>
        )}
      </section>

      <UploadDialog
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploaded={(rec) => {
          setUploadOpen(false);
          router.push(`/recordings/${rec.id}`);
        }}
        folders={folders}
      />

      {loading && (
        <div className="pointer-events-none fixed bottom-6 right-6 hidden items-center gap-2 rounded-full border border-line bg-white px-3.5 py-2 text-xs text-muted shadow-soft lg:flex">
          <Loader2 className="h-3.5 w-3.5 animate-spin text-gold" />
          Syncing
        </div>
      )}
    </>
  );
}
