"use client";

import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Loader2, Pause, Play, Volume2 } from "lucide-react";
import { api } from "@/lib/api";
import { formatDuration } from "@/lib/format";

export type AudioPlayerHandle = {
  seek: (seconds: number, play?: boolean) => void;
  togglePlay: () => void;
  stepSpeed: (delta: number) => void;
  getCurrentTime: () => number;
};

type AudioPlayerProps = {
  recordingId: string;
  duration: number;
  onTime?: (seconds: number) => void;
};

const RATES = [1, 1.25, 1.5, 2];

export const AudioPlayer = forwardRef<AudioPlayerHandle, AudioPlayerProps>(function AudioPlayer(
  { recordingId, duration, onTime },
  ref,
) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const onTimeRef = useRef(onTime);
  onTimeRef.current = onTime;
  const pendingSeek = useRef<{ time: number; play: boolean } | null>(null);

  const streamUrl = useMemo(() => api.audioStreamUrl(recordingId), [recordingId]);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [total, setTotal] = useState(duration || 0);
  const [rateIndex, setRateIndex] = useState(0);

  useEffect(() => {
    setTotal(duration || 0);
  }, [duration]);

  // Reset playback state when switching recordings (stream directly via Range 206, no full blob download).
  useEffect(() => {
    setReady(false);
    setError(null);
    setCurrent(0);
    setPlaying(false);
    const audio = audioRef.current;
    if (audio) {
      audio.load();
    }
  }, [streamUrl]);

  // Apply playback speed without reloading the media stream.
  useEffect(() => {
    const audio = audioRef.current;
    if (audio) {
      audio.playbackRate = RATES[rateIndex];
    }
  }, [rateIndex]);

  useImperativeHandle(
    ref,
    () => ({
      seek(seconds: number, play = true) {
        const audio = audioRef.current;
        const max = audio && Number.isFinite(audio.duration) ? audio.duration : total || duration;
        const target = Math.max(0, Math.min(seconds, max || seconds));
        if (!audio || audio.readyState < 1) {
          pendingSeek.current = { time: target, play };
          setCurrent(target);
          return;
        }
        audio.currentTime = target;
        setCurrent(target);
        onTimeRef.current?.(target);
        if (play) {
          void audio.play().catch(() => undefined);
        }
      },
      togglePlay() {
        const audio = audioRef.current;
        if (!audio) return;
        if (audio.paused) {
          void audio.play().catch(() => setError("Playback was blocked by the browser. Press play again."));
        } else {
          audio.pause();
        }
      },
      stepSpeed(delta: number) {
        setRateIndex((i) => (i + delta + RATES.length) % RATES.length);
      },
      getCurrentTime() {
        return audioRef.current?.currentTime ?? 0;
      },
    }),
    [total, duration],
  );

  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.paused) {
      void audio.play().catch(() => setError("Playback was blocked by the browser. Press play again."));
    } else {
      audio.pause();
    }
  };

  const onLoaded = () => {
    const audio = audioRef.current;
    if (!audio) return;
    setReady(true);
    audio.playbackRate = RATES[rateIndex];
    if (Number.isFinite(audio.duration) && audio.duration > 0) setTotal(audio.duration);
    if (pendingSeek.current) {
      const { time, play } = pendingSeek.current;
      pendingSeek.current = null;
      audio.currentTime = time;
      setCurrent(time);
      onTimeRef.current?.(time);
      if (play) void audio.play().catch(() => undefined);
    }
  };

  const progress = total > 0 ? (current / total) * 100 : 0;

  return (
    <div className="flex items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3 sm:gap-4">
      <button
        type="button"
        onClick={toggle}
        disabled={Boolean(error)}
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-ink text-white transition-transform hover:scale-105 disabled:opacity-40"
        aria-label={playing ? "Pause audio" : "Play audio"}
        title="Play / Pause (Space)"
      >
        {!ready && !error ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : playing ? (
          <Pause className="h-4 w-4" />
        ) : (
          <Play className="ml-0.5 h-4 w-4" />
        )}
      </button>

      <div className="min-w-0 flex-1">
        {error ? (
          <p className="text-xs text-danger">{error}</p>
        ) : (
          <>
            <div className="flex items-center justify-between text-[0.72rem] tabular-nums text-muted">
              <span>{formatDuration(current)}</span>
              <span>{formatDuration(total)}</span>
            </div>
            <div className="relative mt-2 h-4">
              <div className="pointer-events-none absolute top-1/2 h-1 w-full -translate-y-1/2 overflow-hidden rounded-full bg-mist">
                <div className="h-full rounded-full bg-gold" style={{ width: `${progress}%` }} />
              </div>
              <input
                type="range"
                min={0}
                max={total || 0}
                step={0.05}
                value={Math.min(current, total || 0)}
                onChange={(e) => {
                  const value = Number(e.target.value);
                  const audio = audioRef.current;
                  if (audio) audio.currentTime = value;
                  setCurrent(value);
                  onTimeRef.current?.(value);
                }}
                className="range relative z-10 w-full bg-transparent"
                aria-label="Audio position"
                disabled={Boolean(error)}
              />
            </div>
          </>
        )}
      </div>

      <button
        type="button"
        onClick={() => setRateIndex((i) => (i + 1) % RATES.length)}
        className="btn btn-subtle btn-sm shrink-0 tabular-nums"
        aria-label="Playback speed"
        title="Playback speed ([ or ])"
      >
        <Volume2 className="h-3.5 w-3.5" />
        {RATES[rateIndex]}×
      </button>

      <audio
        ref={audioRef}
        src={streamUrl}
        preload="metadata"
        onLoadedMetadata={onLoaded}
        onCanPlay={onLoaded}
        onTimeUpdate={(e) => {
          const t = e.currentTarget.currentTime;
          setCurrent(t);
          onTimeRef.current?.(t);
        }}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onError={() => setError("This audio file could not be played in your browser.")}
        className="hidden"
      />
    </div>
  );
});
