"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowLeft,
  CheckSquare,
  ChevronDown,
  Clock,
  Download,
  FileText,
  Gauge,
  Languages,
  Loader2,
  MessageSquareText,
  RefreshCw,
  Sparkles,
  Trash2,
  Users,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { AudioPlayer, type AudioPlayerHandle } from "@/components/AudioPlayer";
import { Modal } from "@/components/Modal";
import { Notice } from "@/components/Notice";
import { StatusBadge } from "@/components/StatusBadge";
import { ActionsTab } from "@/components/recording/ActionsTab";
import { ChatTab } from "@/components/recording/ChatTab";
import { OverviewTab } from "@/components/recording/OverviewTab";
import { SpeakersTab } from "@/components/recording/SpeakersTab";
import { SummaryTab } from "@/components/recording/SummaryTab";
import { TranscriptTab } from "@/components/recording/TranscriptTab";
import type { ExportFormat, TabKey } from "@/components/recording/shared";
import { ApiError, api } from "@/lib/api";
import { formatClock, formatDateTime, formatDuration, languageLabel } from "@/lib/format";
import type { Folder, LiveSegment, RecordingDetail, SummaryTemplate, TranscriptSegment } from "@/lib/types";

const PROCESS_STEPS = [
  { label: "Audio prepared", at: 5 },
  { label: "Speech recognition", at: 35 },
  { label: "Speaker detection", at: 50 },
  { label: "Translation and embeddings", at: 75 },
  { label: "Summary and action items", at: 95 },
];

const EXPORT_OPTIONS: { format: ExportFormat; label: string; hint: string }[] = [
  { format: "txt", label: "TXT transcript", hint: "Plain text with timestamps" },
  { format: "pdf", label: "PDF meeting report", hint: "Branded report with summary and tasks" },
  { format: "docx", label: "DOCX meeting notes", hint: "Editable notes for Word" },
  { format: "srt", label: "SRT subtitles", hint: "Subtitle file with speakers" },
  { format: "json", label: "JSON transcript data", hint: "Full structured export" },
  { format: "csv", label: "CSV action items", hint: "Tasks for spreadsheets" },
];

function findActiveSegmentId(segments: TranscriptSegment[], time: number): string | null {
  let lo = 0;
  let hi = segments.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const seg = segments[mid];
    if (time < seg.start_time) {
      hi = mid - 1;
    } else if (time >= seg.end_time) {
      lo = mid + 1;
    } else {
      return seg.id;
    }
  }
  return null;
}

export default function RecordingDetailPage() {
  return (
    <AppShell>
      <RecordingDetailContent />
    </AppShell>
  );
}

function RecordingDetailContent() {
  const params = useParams<{ id: string }>();
  const id = params?.id || "";
  const router = useRouter();

  const [rec, setRec] = useState<RecordingDetail | null>(null);
  const [folders, setFolders] = useState<Folder[]>([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>("overview");
  const [activeSegmentId, setActiveSegmentId] = useState<string | null>(null);
  const [liveDraft, setLiveDraft] = useState<LiveSegment[]>([]);

  const [exportOpen, setExportOpen] = useState(false);
  const [useTranslated, setUseTranslated] = useState(false);
  const [exporting, setExporting] = useState<string | null>(null);
  const [downloadingAudio, setDownloadingAudio] = useState(false);

  const [reprocessing, setReprocessing] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const playerRef = useRef<AudioPlayerHandle | null>(null);
  const initialSeekHandledRef = useRef(false);

  const load = useCallback(
    async (silent = false) => {
      if (!id) return;
      if (!silent) setLoading(true);
      try {
        const data = await api.getRecording(id);
        setRec(data);
        setNotFound(false);
        setError(null);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true);
        } else if (!silent) {
          setError(err instanceof ApiError ? err.message : "Could not load the recording.");
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [id],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!id || typeof window === "undefined") return;
    try {
      const raw = window.sessionStorage.getItem(`voxai_live_draft_${id}`);
      if (raw) {
        const parsed = JSON.parse(raw) as LiveSegment[];
        if (Array.isArray(parsed) && parsed.length > 0) setLiveDraft(parsed);
      }
    } catch {
      // ignore
    }
  }, [id]);

  useEffect(() => {
    if (rec && rec.segments.length > 0 && typeof window !== "undefined") {
      try {
        window.sessionStorage.removeItem(`voxai_live_draft_${rec.id}`);
      } catch {
        // ignore
      }
      setLiveDraft([]);
    }
  }, [rec]);

  useEffect(() => {
    api
      .listFolders()
      .then(setFolders)
      .catch(() => undefined);
  }, []);

  // Seek to ?t=<seconds> when linked from Global Search or Action Items inbox.
  useEffect(() => {
    if (!rec || initialSeekHandledRef.current || typeof window === "undefined") return;
    initialSeekHandledRef.current = true;
    const rawT = new URLSearchParams(window.location.search).get("t");
    if (rawT !== null) {
      const sec = Number(rawT);
      if (Number.isFinite(sec) && sec >= 0) {
        setTab("transcript");
        window.setTimeout(() => playerRef.current?.seek(sec, true), 150);
      }
    }
  }, [rec]);

  const processing = rec !== null && (rec.status === "queued" || rec.status === "processing");

  // Stream live pipeline progress via SSE with automatic polling fallback.
  useEffect(() => {
    if (!processing || !id) return;
    let closed = false;
    let pollTimer: number | null = null;

    const startFallbackPolling = () => {
      if (pollTimer !== null || closed) return;
      pollTimer = window.setInterval(() => void load(true), 2500);
    };

    if (typeof EventSource === "undefined") {
      startFallbackPolling();
      return () => {
        closed = true;
        if (pollTimer !== null) window.clearInterval(pollTimer);
      };
    }

    const es = new EventSource(api.recordingEventsUrl(id));
    es.onmessage = (event) => {
      if (closed) return;
      try {
        const payload = JSON.parse(String(event.data)) as {
          status: string;
          progress: number;
          error: string | null;
        };
        setRec((prev) =>
          prev
            ? {
                ...prev,
                status: payload.status,
                progress: payload.progress,
                error: payload.error,
              }
            : prev,
        );
        if (payload.status === "completed" || payload.status === "failed") {
          es.close();
          void load(true);
        }
      } catch {
        // Ignore malformed SSE packets
      }
    };
    es.onerror = () => {
      es.close();
      startFallbackPolling();
    };

    return () => {
      closed = true;
      es.close();
      if (pollTimer !== null) window.clearInterval(pollTimer);
    };
  }, [processing, id, load]);

  const sortedSegments = useMemo(
    () =>
      rec
        ? [...rec.segments].sort((a, b) => a.start_time - b.start_time || a.segment_index - b.segment_index)
        : [],
    [rec],
  );
  const sortedSegmentsRef = useRef<TranscriptSegment[]>([]);
  sortedSegmentsRef.current = sortedSegments;

  const onSeek = useCallback((seconds: number, play = true) => {
    playerRef.current?.seek(seconds, play);
  }, []);

  // Only trigger React state updates when the active segment actually changes.
  const onTime = useCallback((seconds: number) => {
    const nextId = findActiveSegmentId(sortedSegmentsRef.current, seconds);
    setActiveSegmentId((prev) => (prev === nextId ? prev : nextId));
  }, []);

  // Global playback keyboard shortcuts (Space, Left/Right +/-5s, [ / ] speed).
  useEffect(() => {
    if (!rec) return;
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (event.defaultPrevented || target?.closest("input, textarea, select, button, a, dialog, [contenteditable]")) {
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.code === "Space") {
        event.preventDefault();
        playerRef.current?.togglePlay();
      } else if (event.code === "ArrowLeft") {
        event.preventDefault();
        const cur = playerRef.current?.getCurrentTime() ?? 0;
        playerRef.current?.seek(Math.max(0, cur - 5), false);
      } else if (event.code === "ArrowRight") {
        event.preventDefault();
        const cur = playerRef.current?.getCurrentTime() ?? 0;
        playerRef.current?.seek(cur + 5, false);
      } else if (event.key === "[") {
        event.preventDefault();
        playerRef.current?.stepSpeed(-1);
      } else if (event.key === "]") {
        event.preventDefault();
        playerRef.current?.stepSpeed(1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [rec]);

  const refresh = useCallback(async () => {
    await load(true);
  }, [load]);

  const reprocess = async () => {
    if (!rec) return;
    if (rec.segments.length && !window.confirm(
      "Reprocessing replaces the transcript, including edits and speaker assignments. Export a copy first if you need to keep them. Continue?"
    )) return;
    setReprocessing(true);
    setActionError(null);
    try {
      await api.reprocessRecording(rec.id);
      await load(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not start reprocessing.");
    } finally {
      setReprocessing(false);
    }
  };

  const analyzeOnly = async (template: SummaryTemplate = "general") => {
    if (!rec) return;
    setAnalyzing(true);
    setActionError(null);
    try {
      const updated = await api.analyzeRecording(rec.id, template);
      setRec(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not run AI analysis.");
    } finally {
      setAnalyzing(false);
    }
  };

  const downloadAudio = async () => {
    if (!rec) return;
    setDownloadingAudio(true);
    setActionError(null);
    try {
      const filename = rec.original_filename || `${rec.title.replace(/[^\w\- ]+/g, "").trim() || "recording"}.webm`;
      await api.downloadAudio(rec.id, filename);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not download the audio.");
    } finally {
      setDownloadingAudio(false);
    }
  };

  const runExport = async (format: ExportFormat) => {
    if (!rec) return;
    setExporting(format);
    setActionError(null);
    setExportOpen(false);
    try {
      const translated = useTranslated && ["txt", "pdf", "docx", "srt"].includes(format);
      await api.exportRecording(rec.id, format, rec.title, translated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Export failed.");
    } finally {
      setExporting(null);
    }
  };

  const confirmDelete = async () => {
    if (!rec) return;
    setDeleting(true);
    setActionError(null);
    try {
      await api.deleteRecording(rec.id);
      router.push("/recordings");
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not delete the recording.");
      setDeleting(false);
      setDeleteOpen(false);
    }
  };

  const tabs = useMemo(() => {
    if (!rec) return [];
    const pendingActions = rec.action_items.filter((a) => a.status !== "completed").length;
    return [
      { key: "overview" as TabKey, label: "Overview", icon: <Gauge className="h-4 w-4" />, badge: null as string | null, dot: false },
      { key: "transcript" as TabKey, label: "Transcript", icon: <FileText className="h-4 w-4" />, badge: rec.segments.length ? String(rec.segments.length) : null, dot: false },
      { key: "speakers" as TabKey, label: "Speakers", icon: <Users className="h-4 w-4" />, badge: rec.speakers.length ? String(rec.speakers.length) : null, dot: false },
      { key: "summary" as TabKey, label: "Summary", icon: <Sparkles className="h-4 w-4" />, badge: null, dot: Boolean(rec.summary) },
      { key: "actions" as TabKey, label: "Action Items", icon: <CheckSquare className="h-4 w-4" />, badge: pendingActions ? String(pendingActions) : null, dot: false },
      { key: "chat" as TabKey, label: "AI Chat", icon: <MessageSquareText className="h-4 w-4" />, badge: null, dot: false },
    ];
  }, [rec]);

  if (loading && !rec) {
    return (
      <div className="space-y-5">
        <div className="skeleton h-8 w-40" />
        <div className="skeleton h-14 w-2/3" />
        <div className="skeleton h-20 w-full" />
        <div className="skeleton h-10 w-full" />
        <div className="grid gap-5 lg:grid-cols-2">
          <div className="skeleton h-64" />
          <div className="skeleton h-64" />
        </div>
      </div>
    );
  }

  if (notFound) {
    return (
      <div className="card mx-auto flex max-w-lg flex-col items-center px-6 py-14 text-center">
        <p className="font-display text-2xl tracking-tight text-ink">Recording not found</p>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          This recording does not exist, or it belongs to another account.
        </p>
        <Link href="/recordings" className="btn btn-primary mt-6">
          <ArrowLeft className="h-4 w-4" />
          Back to library
        </Link>
      </div>
    );
  }

  if (error && !rec) {
    return (
      <Notice
        tone="error"
        action={
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => void load()}>
            Retry
          </button>
        }
      >
        {error}
      </Notice>
    );
  }

  if (!rec) return null;

  return (
    <>
      {/* Header */}
      <div className="mb-5">
        <Link href="/recordings" className="inline-flex items-center gap-1.5 text-sm text-muted transition-colors hover:text-ink">
          <ArrowLeft className="h-4 w-4" />
          Library
        </Link>

        <div className="mt-4 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <h1 className="break-words font-display text-[1.8rem] leading-tight tracking-tight text-ink sm:text-[2.1rem]">
              {rec.title}
            </h1>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <StatusBadge status={rec.status} />
              <span className="chip">
                <Clock className="h-3 w-3" />
                {formatDuration(rec.duration)}
              </span>
              <span className="chip">
                <Languages className="h-3 w-3" />
                {languageLabel(rec.language)}
                {rec.target_language ? ` → ${rec.target_language}` : ""}
              </span>
              <span className="chip">{formatDateTime(rec.created_at)}</span>
              {rec.category && <span className="chip chip-gold">{rec.category}</span>}
              {rec.tags.map((tag) => (
                <span key={tag} className="chip">{tag}</span>
              ))}
            </div>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <button type="button" className="btn btn-ghost btn-sm sm:btn" aria-label="Download audio" onClick={() => void downloadAudio()} disabled={downloadingAudio}>
              {downloadingAudio ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              <span className="hidden sm:inline">Audio</span>
            </button>

            <div className="relative" onKeyDown={(event) => {
              if (event.key === "Escape" && exportOpen) {
                setExportOpen(false);
                event.currentTarget.querySelector("button")?.focus();
              }
            }}>
              <button
                type="button"
                className="btn btn-primary btn-sm sm:btn"
                onClick={() => setExportOpen((v) => !v)}
                aria-expanded={exportOpen}
              >
                {exporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
                Export
                <ChevronDown className={`h-3.5 w-3.5 transition-transform ${exportOpen ? "rotate-180" : ""}`} />
              </button>
              <AnimatePresence>
                {exportOpen && (
                  <>
                    <div className="fixed inset-0 z-30" onClick={() => setExportOpen(false)} />
                    <motion.div
                      initial={{ opacity: 0, y: -6, scale: 0.98 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      exit={{ opacity: 0, y: -4, scale: 0.98 }}
                      transition={{ duration: 0.15 }}
                      className="card absolute -left-14 z-40 mt-2 max-h-[60dvh] w-72 max-w-[calc(100vw-2rem)] overflow-y-auto p-2 shadow-lift sm:left-auto sm:right-0"
                      role="group" aria-label="Export options"
                    >
                      {EXPORT_OPTIONS.map((option) => (
                        <button
                          key={option.format}
                          type="button"
                          onClick={() => void runExport(option.format)}
                          disabled={exporting !== null}
                          className="flex w-full cursor-pointer items-start gap-3 rounded-xl px-3 py-2.5 text-left transition-colors hover:bg-mist disabled:opacity-50"
                        >
                          <span className="mt-0.5 rounded-md bg-gold-soft px-1.5 py-0.5 text-[0.65rem] font-semibold uppercase text-gold-strong">
                            {option.format}
                          </span>
                          <span className="min-w-0">
                            <span className="block text-sm font-medium text-ink">{option.label}</span>
                            <span className="block text-xs text-faint">{option.hint}</span>
                          </span>
                        </button>
                      ))}
                      <label className="mt-1 flex cursor-pointer items-start gap-2.5 border-t border-line px-3 py-2.5 text-xs text-muted">
                        <input
                          type="checkbox"
                          className="mt-0.5 h-3.5 w-3.5 accent-[#9c7a2b]"
                          checked={useTranslated}
                          onChange={(e) => setUseTranslated(e.target.checked)}
                        />
                        Use translated text when available (TXT, PDF, DOCX, SRT)
                      </label>
                    </motion.div>
                  </>
                )}
              </AnimatePresence>
            </div>

            <button
              type="button"
              className="btn btn-danger btn-sm btn-icon sm:p-2.5"
              onClick={() => setDeleteOpen(true)}
              aria-label="Delete recording"
              title="Delete recording"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>

      {actionError && (
        <Notice
          tone="error"
          className="mb-5"
          action={
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setActionError(null)}>
              Dismiss
            </button>
          }
        >
          {actionError}
        </Notice>
      )}

      {/* Persistent audio player */}
      <div className="mb-5">
        <AudioPlayer ref={playerRef} recordingId={rec.id} duration={rec.duration} onTime={onTime} />
      </div>

      {/* Processing state */}
      {processing && (
        <div className="card mb-5 p-6" role="status" aria-live="polite">
          <div className="flex items-center gap-3">
            <Loader2 className="h-5 w-5 animate-spin text-gold" />
            <div>
              <p className="font-medium text-ink">
                {rec.status === "queued" ? "Queued for processing" : "Processing your recording"}
              </p>
              <p className="text-sm text-muted">Live updates enabled. You can stay on this page.</p>
            </div>
            <span className="ml-auto text-sm font-medium tabular-nums text-gold-strong">{rec.progress}%</span>
          </div>
          <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-mist">
            <div className="h-full rounded-full bg-gold transition-all duration-700" style={{ width: `${Math.max(4, rec.progress)}%` }} />
          </div>
          <ul className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {PROCESS_STEPS.map((step) => {
              const done = rec.progress >= step.at;
              const activeStep = !done && rec.progress >= step.at - 20;
              return (
                <li key={step.label} className={`flex items-center gap-2 text-xs ${done ? "text-ink" : activeStep ? "text-gold-strong" : "text-faint"}`}>
                  {done ? (
                    <span className="flex h-4 w-4 items-center justify-center rounded-full bg-gold text-white">
                      <svg viewBox="0 0 12 12" className="h-2.5 w-2.5" fill="none" stroke="currentColor" strokeWidth="2">
                        <path d="M2 6.2 4.8 9 10 3.2" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    </span>
                  ) : activeStep ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <span className="h-4 w-4 rounded-full border border-line" />
                  )}
                  {step.label}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {processing && rec.segments.length === 0 && liveDraft.length > 0 && (
        <div className="card mb-5 p-5">
          <p className="eyebrow mb-3">Live draft preview (refining final transcript &amp; speakers…)</p>
          <div className="scroll-slim max-h-56 space-y-1.5 overflow-y-auto pr-1">
            {liveDraft.map((seg) => (
              <div key={seg.id} className="flex items-start gap-3 text-sm">
                <span className="mt-0.5 shrink-0 rounded-md bg-gold-soft px-1.5 py-0.5 text-[0.7rem] font-medium tabular-nums text-gold-strong">
                  {formatClock(seg.start)}
                </span>
                <p className="leading-relaxed text-muted">{seg.text}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {rec.status === "failed" && (
        <Notice
          tone="error"
          className="mb-5"
          action={
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => void reprocess()} disabled={reprocessing}>
              {reprocessing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
              Try again
            </button>
          }
        >
          <span className="font-semibold">Processing failed.</span> {rec.error || "The pipeline stopped unexpectedly."}
        </Notice>
      )}

      {rec.status === "completed" && rec.error && (
        <Notice
          tone="warning"
          className="mb-5"
          action={
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => void analyzeOnly("general")}
              disabled={analyzing || reprocessing}
            >
              {analyzing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              Refresh summary
            </button>
          }
        >
          The transcript is ready, with notes: {rec.error}
        </Notice>
      )}

      {/* Tabs */}
      <div className="scroll-slim -mx-1 mb-5 flex gap-1 overflow-x-auto border-b border-line px-1" role="tablist" aria-label="Recording sections">
        {tabs.map((item, index) => {
          const selected = tab === item.key;
          return (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={selected}
              tabIndex={selected ? 0 : -1}
              onKeyDown={(event) => {
                const positions: Record<string, number> = {
                  ArrowLeft: (index + tabs.length - 1) % tabs.length,
                  ArrowRight: (index + 1) % tabs.length,
                  Home: 0,
                  End: tabs.length - 1,
                };
                const next = positions[event.key];
                if (typeof next !== "number") return;
                event.preventDefault();
                setTab(tabs[next].key);
                event.currentTarget.parentElement?.querySelectorAll("button")[next]?.focus();
              }}
              onClick={() => setTab(item.key)}
              className={`relative inline-flex shrink-0 cursor-pointer items-center gap-2 px-3.5 py-3 text-sm font-medium transition-colors ${
                selected ? "text-ink" : "text-muted hover:text-ink"
              }`}
            >
              <span className={selected ? "text-gold" : "text-faint"}>{item.icon}</span>
              {item.label}
              {item.badge && (
                <span className={`rounded-full px-1.5 py-0.5 text-[0.65rem] font-semibold ${selected ? "bg-gold-soft text-gold-strong" : "bg-mist text-muted"}`}>
                  {item.badge}
                </span>
              )}
              {item.dot && <span className="h-1.5 w-1.5 rounded-full bg-gold" />}
              {selected && (
                <motion.span layoutId="recording-tab-underline" className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-gold" />
              )}
            </button>
          );
        })}
      </div>

      {/* Tab content */}
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={tab}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.16 }}
        >
          {tab === "overview" && (
            <OverviewTab
              rec={rec}
              refresh={refresh}
              onSeek={onSeek}
              folders={folders}
              onReprocess={() => void reprocess()}
              reprocessing={reprocessing}
              onAnalyzeOnly={(template) => void analyzeOnly(template)}
              analyzing={analyzing}
              onRequestDelete={() => setDeleteOpen(true)}
            />
          )}
          {tab === "transcript" && <TranscriptTab rec={rec} refresh={refresh} onSeek={onSeek} activeSegmentId={activeSegmentId} />}
          {tab === "speakers" && <SpeakersTab rec={rec} refresh={refresh} onSeek={onSeek} />}
          {tab === "summary" && (
            <SummaryTab
              rec={rec}
              refresh={refresh}
              onSeek={onSeek}
              onReprocess={() => void reprocess()}
              reprocessing={reprocessing}
              onAnalyzeOnly={(template) => void analyzeOnly(template)}
              analyzing={analyzing}
            />
          )}
          {tab === "actions" && <ActionsTab rec={rec} refresh={refresh} onSeek={onSeek} />}
          {tab === "chat" && <ChatTab rec={rec} refresh={refresh} onSeek={onSeek} />}
        </motion.div>
      </AnimatePresence>

      {/* Delete confirmation */}
      <Modal
        open={deleteOpen}
        onClose={() => {
          if (!deleting) setDeleteOpen(false);
        }}
        title="Delete this recording?"
        subtitle="The audio file, transcript, summary, action items and chat history are removed permanently."
      >
        <div className="space-y-4">
          <div className="rounded-xl border border-line bg-paper px-4 py-3 text-sm">
            <p className="font-medium text-ink">{rec.title}</p>
            <p className="mt-0.5 text-xs text-muted">
              {formatDuration(rec.duration)} · {formatDateTime(rec.created_at)}
            </p>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setDeleteOpen(false)} disabled={deleting}>
              Keep recording
            </button>
            <button type="button" className="btn btn-danger" onClick={() => void confirmDelete()} disabled={deleting}>
              {deleting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
              {deleting ? "Deleting…" : "Delete permanently"}
            </button>
          </div>
        </div>
      </Modal>
    </>
  );
}
