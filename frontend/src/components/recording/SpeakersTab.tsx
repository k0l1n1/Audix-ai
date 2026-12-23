"use client";

import { useMemo, useState } from "react";
import { Check, GitMerge, Loader2, Pencil, Plus, Trash2, UserRound, X } from "lucide-react";
import { Notice } from "@/components/Notice";
import { ApiError, api } from "@/lib/api";
import { formatDuration } from "@/lib/format";
import type { Speaker } from "@/lib/types";
import type { TabProps } from "./shared";

const PALETTE = ["#9c7a2b", "#1b1a17", "#6f6d66", "#b99a54", "#4a4740", "#c9b27c"];

export function SpeakersTab({ rec, refresh, onSeek }: TabProps) {
  const [error, setError] = useState<string | null>(null);
  const [newLabel, setNewLabel] = useState("");
  const [newName, setNewName] = useState("");
  const [adding, setAdding] = useState(false);

  const [mergeSource, setMergeSource] = useState("");
  const [mergeTarget, setMergeTarget] = useState("");
  const [merging, setMerging] = useState(false);

  const totalDuration = useMemo(() => {
    const maxEnd = rec.segments.reduce((max, s) => Math.max(max, s.end_time), 0);
    return rec.duration || maxEnd || 1;
  }, [rec.segments, rec.duration]);

  const stats = useMemo(() => {
    const map: Record<string, { segments: number; seconds: number }> = {};
    rec.speakers.forEach((sp) => {
      map[sp.id] = { segments: 0, seconds: 0 };
    });
    map["__unassigned"] = { segments: 0, seconds: 0 };
    rec.segments.forEach((seg) => {
      const key = seg.speaker_id && map[seg.speaker_id] ? seg.speaker_id : "__unassigned";
      map[key].segments += 1;
      map[key].seconds += Math.max(0, seg.end_time - seg.start_time);
    });
    return map;
  }, [rec.speakers, rec.segments]);

  const unassigned = stats["__unassigned"];

  const addSpeaker = async () => {
    const label = newLabel.trim();
    if (!label) return;
    setAdding(true);
    setError(null);
    try {
      await api.createSpeaker(rec.id, { speaker_label: label, display_name: newName.trim() || undefined });
      setNewLabel("");
      setNewName("");
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add the speaker.");
    } finally {
      setAdding(false);
    }
  };

  const mergeSpeakers = async () => {
    if (!mergeSource || !mergeTarget || mergeSource === mergeTarget) return;
    setMerging(true);
    setError(null);
    try {
      await api.mergeSpeakers(rec.id, mergeSource, mergeTarget);
      setMergeSource("");
      setMergeTarget("");
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not merge speakers.");
    } finally {
      setMerging(false);
    }
  };

  return (
    <div className="space-y-5">
      {error && <Notice tone="error">{error}</Notice>}
      <Notice tone="info">
        Speaker labels are anonymous diarization clusters (Speaker 1, Speaker 2…). VoxAI does not identify real
        people. Rename each speaker to a real name, or merge duplicate clusters below.
      </Notice>

      {/* Timeline */}
      <section className="card p-6">
        <div className="flex items-end justify-between gap-3">
          <div>
            <h2 className="section-title text-xl">Conversation timeline</h2>
            <p className="mt-1 text-sm text-muted">When each speaker speaks across the recording. Click a block to listen.</p>
          </div>
          <span className="chip shrink-0">{formatDuration(totalDuration)}</span>
        </div>

        {rec.speakers.length === 0 ? (
          <p className="mt-5 text-sm text-muted">No speakers have been detected for this recording yet.</p>
        ) : (
          <div className="mt-5 space-y-4">
            {rec.speakers.map((speaker, index) => {
              const color = PALETTE[index % PALETTE.length];
              const row = stats[speaker.id] || { segments: 0, seconds: 0 };
              const pct = totalDuration > 0 ? Math.round((row.seconds / totalDuration) * 100) : 0;
              const blocks = rec.segments.filter((s) => s.speaker_id === speaker.id);
              return (
                <div key={speaker.id}>
                  <div className="mb-1.5 flex items-center justify-between gap-3 text-xs">
                    <span className="inline-flex items-center gap-2 font-medium text-ink">
                      <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: color }} />
                      {speaker.display_name || speaker.speaker_label}
                    </span>
                    <span className="tabular-nums text-muted">
                      {formatDuration(row.seconds)} · {pct}% · {row.segments} segment{row.segments === 1 ? "" : "s"}
                    </span>
                  </div>
                  <div className="relative h-8 overflow-hidden rounded-xl bg-mist">
                    {blocks.map((seg) => {
                      const left = (seg.start_time / totalDuration) * 100;
                      const width = Math.max(0.8, ((seg.end_time - seg.start_time) / totalDuration) * 100);
                      return (
                        <button
                          key={seg.id}
                          type="button"
                          onClick={() => onSeek(seg.start_time)}
                          className="absolute top-1/2 h-4 -translate-y-1/2 cursor-pointer rounded-full opacity-80 transition-opacity hover:opacity-100"
                          style={{
                            left: `${Math.min(99.2, left)}%`,
                            width: `${Math.min(100 - Math.min(99.2, left), width)}%`,
                            backgroundColor: color,
                          }}
                          title={`${formatDuration(seg.start_time)} — ${speaker.display_name || speaker.speaker_label}: ${seg.original_text.slice(0, 80)}`}
                          aria-label={`Play ${speaker.display_name || speaker.speaker_label} at ${formatDuration(seg.start_time)}`}
                        />
                      );
                    })}
                  </div>
                </div>
              );
            })}
            {unassigned.segments > 0 && (
              <div>
                <div className="mb-1.5 flex items-center justify-between text-xs">
                  <span className="font-medium text-muted">Unassigned</span>
                  <span className="tabular-nums text-muted">
                    {formatDuration(unassigned.seconds)} · {unassigned.segments} segment{unassigned.segments === 1 ? "" : "s"}
                  </span>
                </div>
                <div className="relative h-8 overflow-hidden rounded-xl bg-mist">
                  {rec.segments
                    .filter((s) => !s.speaker_id || !rec.speakers.some((sp) => sp.id === s.speaker_id))
                    .map((seg) => {
                      const left = (seg.start_time / totalDuration) * 100;
                      const width = Math.max(0.8, ((seg.end_time - seg.start_time) / totalDuration) * 100);
                      return (
                        <button
                          key={seg.id}
                          type="button"
                          onClick={() => onSeek(seg.start_time)}
                          className="absolute top-1/2 h-4 -translate-y-1/2 cursor-pointer rounded-full bg-faint opacity-80 hover:opacity-100"
                          style={{ left: `${Math.min(99.2, left)}%`, width: `${Math.min(100 - Math.min(99.2, left), width)}%` }}
                          title={`${formatDuration(seg.start_time)} — unassigned`}
                          aria-label={`Play unassigned segment at ${formatDuration(seg.start_time)}`}
                        />
                      );
                    })}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Speaker management */}
      <section className="card p-6">
        <h2 className="section-title text-xl">Speakers</h2>
        <p className="mt-1 text-sm text-muted">Rename speakers so summaries, chat and exports use real names.</p>

        <div className="mt-5 space-y-3">
          {rec.speakers.length === 0 && (
            <p className="text-sm text-muted">No speakers yet. Add one below, or re-run the pipeline.</p>
          )}
          {rec.speakers.map((speaker, index) => (
            <SpeakerRow key={speaker.id} speaker={speaker} color={PALETTE[index % PALETTE.length]} onRefresh={refresh} onError={setError} />
          ))}
        </div>

        {rec.speakers.length >= 2 && (
          <div className="mt-6 border-t border-line pt-5">
            <p className="label">Merge duplicate speaker clusters</p>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <select
                className="input flex-1"
                value={mergeSource}
                onChange={(e) => setMergeSource(e.target.value)}
                aria-label="Speaker to merge from"
              >
                <option value="">Move segments from…</option>
                {rec.speakers.map((sp) => (
                  <option key={sp.id} value={sp.id}>
                    {sp.display_name || sp.speaker_label}
                  </option>
                ))}
              </select>
              <select
                className="input flex-1"
                value={mergeTarget}
                onChange={(e) => setMergeTarget(e.target.value)}
                aria-label="Speaker to merge into"
              >
                <option value="">Into speaker…</option>
                {rec.speakers
                  .filter((sp) => sp.id !== mergeSource)
                  .map((sp) => (
                    <option key={sp.id} value={sp.id}>
                      {sp.display_name || sp.speaker_label}
                    </option>
                  ))}
              </select>
              <button
                type="button"
                className="btn btn-ghost shrink-0"
                onClick={() => void mergeSpeakers()}
                disabled={merging || !mergeSource || !mergeTarget || mergeSource === mergeTarget}
              >
                {merging ? <Loader2 className="h-4 w-4 animate-spin" /> : <GitMerge className="h-4 w-4" />}
                Merge speakers
              </button>
            </div>
          </div>
        )}

        <div className="mt-6 border-t border-line pt-5">
          <p className="label">Add a speaker manually</p>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              className="input sm:w-44"
              placeholder="Label (e.g. Speaker 3)"
              value={newLabel}
              onChange={(e) => setNewLabel(e.target.value)}
              maxLength={60}
              aria-label="New speaker label"
            />
            <input
              className="input flex-1"
              placeholder="Display name (optional)"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              maxLength={120}
              aria-label="New speaker display name"
            />
            <button type="button" className="btn btn-primary shrink-0" onClick={() => void addSpeaker()} disabled={adding || !newLabel.trim()}>
              {adding ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
              Add speaker
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}

function SpeakerRow({
  speaker,
  color,
  onRefresh,
  onError,
}: {
  speaker: Speaker;
  color: string;
  onRefresh: () => Promise<void> | void;
  onError: (message: string | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(speaker.display_name || "");
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    onError(null);
    try {
      await api.updateSpeaker(speaker.id, { display_name: name.trim() || null });
      setEditing(false);
      await onRefresh();
    } catch (err) {
      onError(err instanceof ApiError ? err.message : "Could not rename the speaker.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    onError(null);
    try {
      await api.deleteSpeaker(speaker.id);
      await onRefresh();
    } catch (err) {
      onError(err instanceof ApiError ? err.message : "Could not delete the speaker.");
      setBusy(false);
    }
  };

  return (
    <div className="flex items-center gap-3 rounded-2xl border border-line bg-paper px-4 py-3">
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-white" style={{ backgroundColor: color }}>
        <UserRound className="h-4 w-4" />
      </span>
      {editing ? (
        <div className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-center">
          <input
            className="input flex-1"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={speaker.speaker_label}
            maxLength={120}
            autoFocus
            onKeyDown={(e) => {
              if (e.key === "Enter") void save();
              if (e.key === "Escape") setEditing(false);
            }}
            aria-label={`Display name for ${speaker.speaker_label}`}
          />
          <div className="flex gap-1.5">
            <button type="button" className="btn btn-primary btn-sm" onClick={() => void save()} disabled={busy}>
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
              Save
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)} disabled={busy}>
              <X className="h-3.5 w-3.5" />
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-ink">{speaker.display_name || speaker.speaker_label}</p>
            <p className="text-xs text-faint">
              {speaker.display_name ? `Label: ${speaker.speaker_label}` : "No display name yet"}
            </p>
          </div>
          <button
            type="button"
            className="btn btn-subtle btn-sm btn-icon"
            onClick={() => {
              setName(speaker.display_name || "");
              setEditing(true);
            }}
            aria-label={`Rename ${speaker.speaker_label}`}
            title="Rename speaker"
            disabled={busy}
          >
            <Pencil className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            className="btn btn-subtle btn-sm btn-icon hover:text-danger"
            onClick={() => void remove()}
            aria-label={`Delete ${speaker.speaker_label}`}
            title="Delete speaker (segments become unassigned)"
            disabled={busy}
          >
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
          </button>
        </>
      )}
    </div>
  );
}
