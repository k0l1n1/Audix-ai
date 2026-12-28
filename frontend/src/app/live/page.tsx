"use client";

import { Vocabulary } from "@/components/Vocabulary";

import { memo, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, forwardRef } from "react";
import { useRouter } from "next/navigation";
import {
  AudioLines,
  Bookmark,
  Circle,
  Languages,
  Loader2,
  Mic,
  MonitorSpeaker,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Square,
  Users,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Notice } from "@/components/Notice";
import { PageHeader } from "@/components/PageHeader";
import { useAuth } from "@/lib/auth";
import { Waveform } from "@/components/Waveform";
import { ApiError, WS_URL, api, tokenStore } from "@/lib/api";
import { LANGUAGES, TARGET_LANGUAGES, formatClock, languageLabel } from "@/lib/format";
import {
  appendLiveBackupChunk,
  clearLiveBackup,
  loadLiveBackup,
  startLiveBackup,
  type LiveBackupSession,
} from "@/lib/liveBackup";
import { LiveCapture } from "@/lib/liveCapture";
import type { Health, LiveSegment } from "@/lib/types";

type Phase = "idle" | "starting" | "recording" | "paused" | "stopping" | "uploading" | "error";
type WsStatus = "closed" | "connecting" | "open" | "reconnecting";

const BARS = 48;
const IDLE_LEVELS = Array.from({ length: BARS }, () => 0.06);

function micErrorText(err: unknown): string {
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Microphone permission was blocked. Allow microphone access in your browser settings and try again.";
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") {
    return "No microphone was found. Connect a microphone and refresh the device list.";
  }
  if (name === "NotReadableError" || name === "AbortError") {
    return "The microphone is busy in another app or could not be opened. Close it and try again.";
  }
  return err instanceof Error ? err.message : "Could not start the microphone.";
}

function newId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

// Isolated timer + waveform components keep high-frequency updates (10-18 Hz) from
// re-rendering the transcript list and session inputs.
type MeterHandle = {
  pushLevel: (level: number) => void;
  resetLevels: () => void;
  resetClock: () => void;
  getElapsedSeconds: () => number;
};

const LiveMeterAndClock = forwardRef<MeterHandle, { phase: Phase; micLabel: string; diarizationNote: string }>(
  function LiveMeterAndClock({ phase, micLabel, diarizationNote }, ref) {
    const [levels, setLevels] = useState<number[]>(IDLE_LEVELS);
    const [elapsedMs, setElapsedMs] = useState(0);

    const levelsRef = useRef<number[]>(IDLE_LEVELS);
    const lastLevelAtRef = useRef(0);
    const startTsRef = useRef(0);
    const accumulatedRef = useRef(0);
    const elapsedRef = useRef(0);

    useEffect(() => {
      if (phase === "recording") {
        startTsRef.current = performance.now();
        const id = window.setInterval(() => {
          const next = accumulatedRef.current + (performance.now() - startTsRef.current);
          elapsedRef.current = next;
          setElapsedMs(next);
        }, 100);
        return () => {
          accumulatedRef.current += performance.now() - startTsRef.current;
          elapsedRef.current = accumulatedRef.current;
          window.clearInterval(id);
        };
      }
      if (phase === "idle") {
        accumulatedRef.current = 0;
        elapsedRef.current = 0;
        setElapsedMs(0);
      }
    }, [phase]);

    useImperativeHandle(
      ref,
      () => ({
        pushLevel(level: number) {
          const now = performance.now();
          if (now - lastLevelAtRef.current < 55) return;
          lastLevelAtRef.current = now;
          const next = levelsRef.current.slice(1);
          next.push(level);
          levelsRef.current = next;
          setLevels(next);
        },
        resetLevels() {
          levelsRef.current = IDLE_LEVELS;
          setLevels(IDLE_LEVELS);
        },
        resetClock() {
          accumulatedRef.current = 0;
          elapsedRef.current = 0;
          setElapsedMs(0);
        },
        getElapsedSeconds() {
          if (phase === "recording") {
            return (accumulatedRef.current + (performance.now() - startTsRef.current)) / 1000;
          }
          return elapsedRef.current / 1000;
        },
      }),
      [phase],
    );

    return (
      <>
        <div className="mt-6">
          <Waveform levels={levels} active={phase === "recording"} bars={BARS} />
        </div>
        <div className="mt-5 text-center">
          <p className="font-display text-6xl leading-none tracking-tight tabular-nums text-ink" aria-live="off">
            {formatClock(elapsedMs / 1000)}
          </p>
          <p className="mt-3 break-words text-xs leading-relaxed text-muted">
            {micLabel ? `Microphone: ${micLabel}` : "Microphone is off"}
            <span className="mx-2 text-faint">·</span>
            <Users className="mr-1 inline h-3 w-3 text-faint" />
            {diarizationNote}
          </p>
        </div>
      </>
    );
  },
);

const LiveTranscriptPanel = memo(function LiveTranscriptPanel({
  segments,
  bookmarks,
  phase,
  languageDisplay,
}: {
  segments: LiveSegment[];
  bookmarks: number[];
  phase: Phase;
  languageDisplay: string;
}) {
  const transcriptRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const panel = transcriptRef.current;
    if (panel) panel.scrollTop = panel.scrollHeight;
  }, [segments]);

  return (
    <section className="card flex min-h-[420px] min-w-0 flex-col p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="section-title text-xl">Live transcript</h2>
          <p className="mt-1 text-xs text-muted">
            {segments.length} segment{segments.length === 1 ? "" : "s"}
            {bookmarks.length > 0 ? ` · ${bookmarks.length} bookmark${bookmarks.length === 1 ? "" : "s"}` : ""}
          </p>
        </div>
        <span className="chip">
          <Languages className="h-3 w-3" />
          {languageDisplay}
        </span>
      </div>

      {bookmarks.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {bookmarks.map((sec, idx) => (
            <span key={`${sec}-${idx}`} className="chip chip-gold">
              <Bookmark className="h-3 w-3" />
              {formatClock(sec)}
            </span>
          ))}
        </div>
      )}

      <div ref={transcriptRef} className="scroll-slim mt-4 max-h-[430px] min-h-[260px] flex-1 space-y-1.5 overflow-y-auto pr-1">
        {segments.length === 0 ? (
          <div className="flex h-full min-h-[240px] flex-col items-center justify-center rounded-2xl border border-dashed border-line bg-paper px-6 text-center">
            <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gold-soft text-gold-strong">
              <AudioLines className="h-5 w-5" />
            </span>
            <p className="mt-3 text-sm font-medium text-ink">
              {phase === "recording" ? "Listening…" : "Your transcript will appear here"}
            </p>
            <p className="mt-1 max-w-xs text-xs leading-relaxed text-muted">
              {phase === "recording"
                ? "Speak naturally. The first words appear after a few seconds."
                : "Press Start recording and speak. Segments appear in real time with timestamps."}
            </p>
            {phase === "recording" && (
              <span className="mt-4 flex items-center gap-1">
                {[0, 1, 2].map((i) => (
                  <span
                    key={i}
                    className="h-1.5 w-1.5 rounded-full bg-gold animate-pulse-dot"
                    style={{ animationDelay: `${i * 0.18}s` }}
                  />
                ))}
              </span>
            )}
          </div>
        ) : (
          segments.map((segment) => (
            <div key={segment.id} className="animate-rise flex items-start gap-3 rounded-xl px-2.5 py-2 hover:bg-paper">
              <span className="mt-0.5 shrink-0 rounded-md bg-gold-soft px-1.5 py-0.5 text-[0.7rem] font-medium tabular-nums text-gold-strong">
                {formatClock(segment.start)}
              </span>
              <p className="text-sm leading-relaxed text-ink">{segment.text}</p>
            </div>
          ))
        )}
      </div>

      {phase === "paused" && (
        <p className="mt-3 rounded-xl bg-mist px-3 py-2 text-xs text-muted">Paused — nothing is being transcribed.</p>
      )}
      <p className="mt-3 text-[0.7rem] leading-relaxed text-faint">
        Live text is produced in ~4 second windows with overlap, so wording may be refined. When you stop, VoxAI
        runs the full pipeline on the complete recording.
      </p>
    </section>
  );
});

export default function LivePage() {
  return (
    <AppShell>
      <LiveRecorder />
    </AppShell>
  );
}

function LiveRecorder() {
  const { user } = useAuth();
  return user ? <RecorderSession key={user.id} userId={user.id} /> : null;
}

function RecorderSession({ userId }: { userId: string }) {
  const router = useRouter();

  const [phase, setPhase] = useState<Phase>("idle");
  const [wsStatus, setWsStatus] = useState<WsStatus>("closed");
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const [includeSystemAudio, setIncludeSystemAudio] = useState(false);
  const [displayAudioSupported, setDisplayAudioSupported] = useState(false);
  const [micLabel, setMicLabel] = useState("");
  const [language, setLanguage] = useState("auto");
  const [targetLanguage, setTargetLanguage] = useState("");
  const [title, setTitle] = useState("");
  const [initialPrompt, setInitialPrompt] = useState("");
  const [detectedLanguage, setDetectedLanguage] = useState<string | null>(null);
  const [segments, setSegments] = useState<LiveSegment[]>([]);
  const [bookmarks, setBookmarks] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [recoverySession, setRecoverySession] = useState<LiveBackupSession | null>(null);
  const [recovering, setRecovering] = useState(false);

  const meterRef = useRef<MeterHandle | null>(null);
  const captureRef = useRef<LiveCapture | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const activeRef = useRef(false);
  const stoppingRef = useRef(false);
  const langRef = useRef(language);
  const titleRef = useRef(title);
  const promptRef = useRef(initialPrompt);
  const segmentsRef = useRef<LiveSegment[]>([]);
  const reconnectTimerRef = useRef<number | null>(null);
  const reconnectAttemptsRef = useRef(0);
  const finalizeResolverRef = useRef<(() => void) | null>(null);
  const lastWsErrorRef = useRef("");
  const recordedBlobRef = useRef<Blob | null>(null);
  const startedAtRef = useRef<Date | null>(null);

  useEffect(() => {
    langRef.current = language;
  }, [language]);
  useEffect(() => {
    titleRef.current = title;
  }, [title]);
  useEffect(() => {
    promptRef.current = initialPrompt;
  }, [initialPrompt]);
  useEffect(() => {
    segmentsRef.current = segments;
  }, [segments]);

  const active =
    phase === "recording" || phase === "paused" || phase === "starting" || phase === "stopping" || phase === "uploading";
  useEffect(() => {
    activeRef.current = active;
  }, [active]);

  useEffect(() => {
    setDisplayAudioSupported(LiveCapture.isDisplayAudioSupported());
    api
      .health()
      .then(setHealth)
      .catch(() => undefined);
    LiveCapture.listMicrophones()
      .then(setDevices)
      .catch(() => undefined);
    loadLiveBackup(userId)
      .then((backup) => {
        if (backup) setRecoverySession(backup);
      })
      .catch(() => undefined);
  }, [userId]);

  // Warn before leaving while recording.
  useEffect(() => {
    if (phase !== "recording" && phase !== "paused") return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [phase]);

  // 'B' hotkey adds a timestamped bookmark while recording.
  const addBookmark = useCallback(() => {
    if (phase !== "recording" && phase !== "paused") return;
    const sec = Math.floor(meterRef.current?.getElapsedSeconds() || 0);
    setBookmarks((prev) => [...prev, sec]);
  }, [phase]);

  useEffect(() => {
    if (phase !== "recording" && phase !== "paused") return;
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
      if (event.key.toLowerCase() === "b") {
        event.preventDefault();
        addBookmark();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [phase, addBookmark]);

  const closeSocket = () => {
    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      ws.onopen = null;
      ws.onmessage = null;
      ws.onclose = null;
      ws.onerror = null;
      try {
        ws.close();
      } catch {
        // already closed
      }
    }
    setWsStatus("closed");
  };

  const handleSocketEvent = useCallback((event: Record<string, unknown>) => {
    const type = event.type as string;
    if (type === "ready") {
      setWsStatus("open");
    } else if (type === "segment") {
      const text = String(event.text || "").trim();
      if (!text) return;
      setSegments((prev) => [
        ...prev,
        {
          id: newId(),
          start: Number(event.start ?? 0),
          end: Number(event.end ?? 0),
          text,
          language: (event.language as string | null) ?? null,
          final: Boolean(event.final),
        },
      ]);
    } else if (type === "language") {
      const detected = event.language as string | null;
      if (detected) setDetectedLanguage(detected);
    } else if (type === "error") {
      const message = String(event.message || "Live transcription reported an error.");
      lastWsErrorRef.current = message;
      setWarning(message);
    } else if (type === "done") {
      const resolve = finalizeResolverRef.current;
      finalizeResolverRef.current = null;
      resolve?.();
    }
  }, []);

  const abortRecording = useCallback(async () => {
    stoppingRef.current = true;
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    closeSocket();
    const capture = captureRef.current;
    captureRef.current = null;
    if (capture) {
      try {
        await capture.cancel();
      } catch {
        // ignore cleanup errors
      }
    }
    meterRef.current?.resetLevels();
    activeRef.current = false;
    setPhase("error");
  }, []);

  const connectSocket = useCallback(
    (langCode: string, promptHint: string, sessionTitle: string) => {
      const token = tokenStore.get();
      if (!token) {
        setError("Your session expired. Sign in again to record.");
        return;
      }
      let url = `${WS_URL}/api/ws/transcribe?token=${encodeURIComponent(token)}&language=${encodeURIComponent(
        langCode,
      )}&sample_rate=16000`;
      if (promptHint.trim()) {
        url += `&initial_prompt=${encodeURIComponent(promptHint.trim().slice(0, 500))}`;
      }
      if (sessionTitle.trim()) {
        url += `&title=${encodeURIComponent(sessionTitle.trim().slice(0, 300))}`;
      }
      setWsStatus("connecting");
      const ws = new WebSocket(url);
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        if (wsRef.current !== ws) return;
        reconnectAttemptsRef.current = 0;
        setWsStatus("open");
      };
      ws.onmessage = (message) => {
        if (wsRef.current !== ws) return;
        try {
          handleSocketEvent(JSON.parse(String(message.data)) as Record<string, unknown>);
        } catch {
          // Ignore malformed frames.
        }
      };
      ws.onclose = (closeEvent) => {
        if (wsRef.current !== ws) return;
        wsRef.current = null;
        const resolve = finalizeResolverRef.current;
        finalizeResolverRef.current = null;
        resolve?.();

        if (stoppingRef.current || !activeRef.current) {
          setWsStatus("closed");
          return;
        }
        if (closeEvent.code === 4401) {
          setWsStatus("closed");
          setError("Your session expired. Sign in again to record.");
          void abortRecording();
          return;
        }
        if (closeEvent.code === 4429) {
          setWsStatus("closed");
          setError("Live transcription hit the rate limit. Wait a minute and try again.");
          void abortRecording();
          return;
        }
        if (closeEvent.code === 4400 || closeEvent.code === 1011) {
          setWsStatus("closed");
          setWarning(lastWsErrorRef.current || "Live transcription is not available on the server.");
          void abortRecording();
          return;
        }
        setWsStatus("reconnecting");
        const attempt = reconnectAttemptsRef.current + 1;
        reconnectAttemptsRef.current = attempt;
        reconnectTimerRef.current = window.setTimeout(
          () => {
            if (activeRef.current && !stoppingRef.current) connectSocket(langRef.current, promptRef.current, titleRef.current);
          },
          Math.min(1200 * attempt, 5000),
        );
      };
      ws.onerror = () => {
        // onclose always follows and handles recovery.
      };
    },
    [handleSocketEvent, abortRecording],
  );

  const refreshDevices = useCallback(async () => {
    try {
      setDevices(await LiveCapture.listMicrophones());
    } catch {
      // Permission may not be granted yet.
    }
  }, []);

  const resetSession = () => {
    stoppingRef.current = false;
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    closeSocket();
    captureRef.current = null;
    recordedBlobRef.current = null;
    meterRef.current?.resetClock();
    meterRef.current?.resetLevels();
    setSegments([]);
    setBookmarks([]);
    setDetectedLanguage(null);
    setError(null);
    setWarning(null);
    setPhase("idle");
  };

  const start = async () => {
    setError(null);
    setWarning(null);
    if (!LiveCapture.isSupported()) {
      setError("This browser cannot capture microphone audio. Use a recent Chrome, Edge or Firefox on HTTPS or localhost.");
      return;
    }
    setPhase("starting");
    stoppingRef.current = false;
    lastWsErrorRef.current = "";
    recordedBlobRef.current = null;
    setSegments([]);
    setBookmarks([]);
    setDetectedLanguage(null);
    meterRef.current?.resetClock();
    meterRef.current?.resetLevels();

    const capture = new LiveCapture({
      deviceId: deviceId || undefined,
      includeSystemAudio,
      onPcm: (pcm) => {
        const ws = wsRef.current;
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(pcm.buffer as ArrayBuffer);
        }
      },
      onLevel: (lvl) => meterRef.current?.pushLevel(lvl),
      onChunk: (chunk) => {
        void appendLiveBackupChunk(userId, chunk);
      },
      onRecorderError: (message) => setWarning(message),
    });

    try {
      await capture.start();
    } catch (err) {
      setPhase("idle");
      setError(micErrorText(err));
      return;
    }
    captureRef.current = capture;
    setMicLabel(capture.mimeType);
    startedAtRef.current = new Date();
    activeRef.current = true;
    setRecoverySession(null);
    void refreshDevices();
    void startLiveBackup(userId, {
      mimeType: capture.recorderMime || "audio/webm",
      title: title.trim(),
      language,
      targetLanguage,
      startedAt: startedAtRef.current.toISOString(),
    });

    reconnectAttemptsRef.current = 0;
    connectSocket(language, initialPrompt, title);
    setPhase("recording");
  };

  const pause = () => {
    if (phase !== "recording") return;
    captureRef.current?.pause();
    meterRef.current?.resetLevels();
    setPhase("paused");
  };

  const resume = () => {
    if (phase !== "paused") return;
    captureRef.current?.resume();
    setPhase("recording");
  };

  const uploadBlob = async (blob: Blob, customMeta?: { title?: string; language?: string; targetLanguage?: string; startedAt?: Date }) => {
    setPhase("uploading");
    setError(null);
    const startedAt = customMeta?.startedAt || startedAtRef.current || new Date();
    const defaultTitle = `Live recording · ${startedAt.toLocaleString(undefined, {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    })}`;
    const stamp = startedAt.toISOString().replace(/[:.]/g, "-");
    let ext = "webm";
    if (blob.type.includes("mp4")) ext = "m4a";
    else if (blob.type.includes("ogg")) ext = "ogg";
    const file = new File([blob], `live-${stamp}.${ext}`, { type: blob.type || "audio/webm" });
    const chosenLang = customMeta?.language ?? language;
    const chosenTarget = customMeta?.targetLanguage ?? targetLanguage;
    const chosenTitle = customMeta?.title ?? title;

    try {
      const recording = await api.uploadRecording({
        file,
        title: chosenTitle.trim() || defaultTitle,
        language: chosenLang === "auto" ? undefined : chosenLang,
        targetLanguage: chosenTarget || undefined,
        initialPrompt: initialPrompt.trim() || undefined,
      });
      await clearLiveBackup(userId);
      if (segmentsRef.current.length > 0 && typeof window !== "undefined") {
        try {
          window.sessionStorage.setItem(
            `voxai_live_draft_${recording.id}`,
            JSON.stringify(segmentsRef.current),
          );
        } catch {
          // Ignore quota errors
        }
      }
      resetSession();
      router.push(`/recordings/${recording.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed. Check your connection and try again.");
      setPhase("error");
    }
  };

  const stop = async () => {
    if (phase !== "recording" && phase !== "paused") return;
    stoppingRef.current = true;
    setPhase("stopping");
    meterRef.current?.resetLevels();

    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      await new Promise<void>((resolve) => {
        let settled = false;
        const finish = () => {
          if (settled) return;
          settled = true;
          finalizeResolverRef.current = null;
          resolve();
        };
        finalizeResolverRef.current = finish;
        try {
          ws.send(JSON.stringify({ type: "finalize" }));
        } catch {
          finish();
        }
        window.setTimeout(finish, 3500);
      });
    }
    closeSocket();

    const capture = captureRef.current;
    captureRef.current = null;
    let blob: Blob | null = null;
    if (capture) {
      try {
        blob = await capture.stop();
      } catch {
        blob = null;
      }
    }
    activeRef.current = false;
    if (!blob || blob.size === 0) {
      setError("No audio was captured. Check your microphone and try again.");
      setPhase("error");
      return;
    }
    recordedBlobRef.current = blob;
    await uploadBlob(blob);
  };

  const recoverUnsaved = async () => {
    if (!recoverySession) return;
    setRecovering(true);
    const blob = new Blob(recoverySession.chunks, { type: recoverySession.mimeType || "audio/webm" });
    await uploadBlob(blob, {
      title: recoverySession.title,
      language: recoverySession.language,
      targetLanguage: recoverySession.targetLanguage,
      startedAt: new Date(recoverySession.startedAt),
    });
    setRecovering(false);
  };

  const discardBackup = async () => {
    await clearLiveBackup(userId);
    setRecoverySession(null);
  };

  const discard = () => {
    void abortRecording().then(() => {
      void clearLiveBackup(userId);
      setError(null);
      setPhase("idle");
    });
  };

  useEffect(() => {
    return () => {
      stoppingRef.current = true;
      activeRef.current = false;
      if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current);
      const ws = wsRef.current;
      wsRef.current = null;
      try {
        ws?.close();
      } catch {
        // ignore
      }
      void captureRef.current?.cancel();
    };
  }, []);

  const statusText = useMemo(() => {
    switch (phase) {
      case "starting":
        return "Opening microphone…";
      case "recording":
        return "Recording";
      case "paused":
        return "Paused";
      case "stopping":
        return "Finishing transcript…";
      case "uploading":
        return "Uploading for analysis…";
      case "error":
        return "Not recording";
      default:
        return "Ready to record";
    }
  }, [phase]);

  const wsLabel: Record<WsStatus, string> = {
    closed: "Offline",
    connecting: "Connecting…",
    open: "Live",
    reconnecting: "Reconnecting…",
  };

  const diarizationNote =
    health && (health.ai.diarization_active === false || health.ai.diarization_provider.toLowerCase() === "none")
      ? "Speaker detection: single speaker (pyannote not configured)"
      : "Speaker detection: runs after you stop";

  const languageDisplay =
    language !== "auto"
      ? languageLabel(language)
      : detectedLanguage
        ? `${languageLabel(detectedLanguage)} (detected)`
        : "Detecting language…";

  return (
    <>
      <PageHeader
        eyebrow="Live session"
        title="Capture a conversation"
        subtitle="VoxAI listens in short overlapping windows, writes the transcript as you speak, then runs speaker detection, summaries and action items when you stop."
        actions={
          <span className="chip chip-gold">
            <Circle className={`h-2 w-2 fill-current ${phase === "recording" ? "animate-pulse-dot" : ""}`} />
            {statusText}
          </span>
        }
      />

      {recoverySession && (phase === "idle" || phase === "error") && (
        <Notice
          tone="warning"
          className="mb-5"
          action={
            <span className="flex flex-wrap gap-2">
              <button type="button" className="btn btn-gold btn-sm" onClick={() => void recoverUnsaved()} disabled={recovering}>
                {recovering ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />}
                Upload recovered audio
              </button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => void discardBackup()} disabled={recovering}>
                Discard
              </button>
            </span>
          }
        >
          Found an unsaved recording backup from {new Date(recoverySession.startedAt).toLocaleString()} (
          {recoverySession.chunks.length} audio chunks).
        </Notice>
      )}

      {phase === "recording" || phase === "paused" ? (
        <Notice tone="warning" className="mb-5">
          <span className="font-semibold">Recording in progress.</span> Make sure everyone in the conversation knows
          it is being recorded. Press <kbd className="rounded bg-white/70 px-1.5 py-0.5 text-[0.7rem]">B</kbd> to
          bookmark a key moment.
        </Notice>
      ) : (
        <Notice tone="info" className="mb-5">
          VoxAI shows a clear recording indicator whenever the microphone is on. Audio is buffered locally in IndexedDB
          as a crash safeguard until uploaded.
        </Notice>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)]">
        {/* Capture card */}
        <section className="card flex min-w-0 flex-col p-4 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="inline-flex items-center gap-2 text-sm font-medium text-ink">
              <AudioLines className="h-4 w-4 text-gold" />
              {statusText}
            </span>
            <span
              className={`chip ${wsStatus === "open" ? "chip-gold" : wsStatus === "reconnecting" ? "border-[#f0d3cc] text-danger" : ""}`}
              title="Live transcription connection"
            >
              {wsStatus === "connecting" || wsStatus === "reconnecting" ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <span className={`h-1.5 w-1.5 rounded-full ${wsStatus === "open" ? "bg-gold" : "bg-faint"}`} />
              )}
              {wsLabel[wsStatus]}
            </span>
          </div>

          <LiveMeterAndClock ref={meterRef} phase={phase} micLabel={micLabel} diarizationNote={diarizationNote} />

          <div className="mt-7 flex flex-wrap items-center justify-center gap-2.5">
            {(phase === "idle" || phase === "error") && (
              <button type="button" className="btn btn-gold px-7 py-3 text-[0.95rem]" disabled={!!recoverySession || !!recordedBlobRef.current} onClick={() => void start()}>
                <Mic className="h-4 w-4" />
                Start recording
              </button>
            )}
            {phase === "recording" && (
              <>
                <button type="button" className="btn btn-ghost px-4 py-3" onClick={pause}>
                  <Pause className="h-4 w-4" />
                  Pause
                </button>
                <button type="button" className="btn btn-ghost px-4 py-3" onClick={addBookmark} title="Bookmark moment (B)">
                  <Bookmark className="h-4 w-4 text-gold" />
                  Bookmark
                </button>
                <button type="button" className="btn btn-primary px-6 py-3" onClick={() => void stop()}>
                  <Square className="h-3.5 w-3.5 fill-current" />
                  Stop &amp; analyse
                </button>
              </>
            )}
            {phase === "paused" && (
              <>
                <button type="button" className="btn btn-gold px-5 py-3" onClick={resume}>
                  <Play className="h-4 w-4" />
                  Resume
                </button>
                <button type="button" className="btn btn-primary px-6 py-3" onClick={() => void stop()}>
                  <Square className="h-3.5 w-3.5 fill-current" />
                  Stop &amp; analyse
                </button>
              </>
            )}
            {phase === "starting" && (
              <button type="button" className="btn btn-gold px-7 py-3 text-[0.95rem]" disabled>
                <Loader2 className="h-4 w-4 animate-spin" />
                Opening microphone…
              </button>
            )}
            {phase === "stopping" && (
              <button type="button" className="btn btn-primary px-7 py-3" disabled>
                <Loader2 className="h-4 w-4 animate-spin" />
                Finishing transcript…
              </button>
            )}
            {phase === "uploading" && (
              <button type="button" className="btn btn-gold px-7 py-3" disabled>
                <Loader2 className="h-4 w-4 animate-spin" />
                Uploading for analysis…
              </button>
            )}
          </div>

          {error && (
            <Notice
              tone="error"
              className="mt-5"
              action={
                <span className="flex flex-wrap gap-1.5">
                  {recordedBlobRef.current && (
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => recordedBlobRef.current && void uploadBlob(recordedBlobRef.current)}>
                      <RotateCcw className="h-3.5 w-3.5" />
                      Retry upload
                    </button>
                  )}
                  <button type="button" className="btn btn-ghost btn-sm" onClick={resetSession}>
                    Reset
                  </button>
                </span>
              }
            >
              {error}
            </Notice>
          )}
          {warning && (
            <Notice
              tone="warning"
              className="mt-5"
              action={
                (phase === "idle" || phase === "error") && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setWarning(null)}>
                    Dismiss
                  </button>
                )
              }
            >
              {warning}
            </Notice>
          )}

          {phase === "error" && recordedBlobRef.current && !error && (
            <div className="mt-4 flex justify-center">
              <button type="button" className="btn btn-gold" onClick={discard}>
                Discard session
              </button>
            </div>
          )}

          <div className="mt-7 grid grid-cols-1 gap-4 border-t border-line pt-5 sm:grid-cols-2">
            <div>
              <label className="label" htmlFor="live-mic">
                Microphone
              </label>
              <div className="flex gap-2">
                <select
                  id="live-mic"
                  className="input min-w-0 flex-1"
                  value={deviceId}
                  onChange={(e) => setDeviceId(e.target.value)}
                  disabled={active}
                >
                  <option value="">Default microphone</option>
                  {devices.map((device, index) => (
                    <option key={device.deviceId || index} value={device.deviceId}>
                      {device.label || `Microphone ${index + 1}`}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="btn btn-ghost btn-icon shrink-0"
                  onClick={() => void refreshDevices()}
                  disabled={active}
                  aria-label="Refresh microphone list"
                  title="Refresh microphone list"
                >
                  <RefreshCw className="h-4 w-4" />
                </button>
              </div>
            </div>
            <div>
              <label className="label" htmlFor="live-language">
                Spoken language
              </label>
              <select
                id="live-language"
                className="input"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                disabled={active}
              >
                {LANGUAGES.map((lang) => (
                  <option key={lang.code} value={lang.code}>
                    {lang.label}
                  </option>
                ))}
              </select>
            </div>
            {displayAudioSupported && (
              <label className="sm:col-span-2 flex cursor-pointer items-center gap-2.5 text-xs text-muted">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-[#9c7a2b]"
                  checked={includeSystemAudio}
                  onChange={(e) => setIncludeSystemAudio(e.target.checked)}
                  disabled={active}
                />
                <MonitorSpeaker className="h-4 w-4 text-gold" />
                Also capture browser tab / meeting audio (great for Google Meet &amp; Zoom)
              </label>
            )}
          </div>
        </section>

        <LiveTranscriptPanel
          segments={segments}
          bookmarks={bookmarks}
          phase={phase}
          languageDisplay={languageDisplay}
        />
      </div>

      {/* Session options */}
      <section className="card mt-5 p-5">
        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label className="label" htmlFor="live-title">
              Recording title
            </label>
            <input
              id="live-title"
              className="input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Leave empty for an automatic title"
              maxLength={300}
              disabled={active}
            />
          </div>
          <div>
            <label className="label" htmlFor="live-target">
              Translate after recording
            </label>
            <select
              id="live-target"
              className="input"
              value={targetLanguage}
              onChange={(e) => setTargetLanguage(e.target.value)}
              disabled={active}
            >
              <option value="">No translation</option>
              {TARGET_LANGUAGES.map((lang) => (
                <option key={lang} value={lang}>
                  {lang}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="live-prompt">
              Keywords / speaker names
            </label>
            <input
              id="live-prompt"
              className="input"
              value={initialPrompt}
              onChange={(e) => setInitialPrompt(e.target.value)}
              placeholder="e.g. VoxAI, Priya, Kubernetes"
              maxLength={240}
              disabled={active}
            />
            {!active && <Vocabulary value={initialPrompt} onUse={setInitialPrompt} />}
          </div>
        </div>
        <p className="mt-4 text-xs leading-relaxed text-muted">
          On stop, the audio is uploaded privately and processed: speech recognition, speaker diarization, optional
          translation, AI summary, action items and semantic indexing. Your live transcript appears immediately as a
          draft preview while the final pass completes.
        </p>
      </section>
    </>
  );
}
