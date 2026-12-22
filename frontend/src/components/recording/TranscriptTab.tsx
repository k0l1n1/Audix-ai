"use client";

import { useMemo, useState } from "react";
import { Check, Languages, Loader2, Pencil, Search, Trash2, X } from "lucide-react";
import { Notice } from "@/components/Notice";
import { ApiError, api } from "@/lib/api";
import { TARGET_LANGUAGES, formatDuration, languageLabel } from "@/lib/format";
import type { TranscriptSegment } from "@/lib/types";
import { speakerNameMap, type TabProps } from "./shared";

export function TranscriptTab({
  rec,
  refresh,
  onSeek,
  currentTime,
}: TabProps & { currentTime: number }) {
  const [query, setQuery] = useState("");
  const [showTranslation, setShowTranslation] = useState(true);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [editTranslated, setEditTranslated] = useState("");
  const [editSpeakerId, setEditSpeakerId] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [translateTo, setTranslateTo] = useState(rec.target_language || "English");
  const [translating, setTranslating] = useState(false);
  const [translateMsg, setTranslateMsg] = useState<string | null>(null);

  const names = useMemo(() => speakerNameMap(rec), [rec]);
  const segments = useMemo(
    () => [...rec.segments].sort((a, b) => a.start_time - b.start_time || a.segment_index - b.segment_index),
    [rec.segments],
  );
  const hasTranslation = segments.some((s) => Boolean(s.translated_text));
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return segments;
    return segments.filter(
      (s) =>
        s.original_text.toLowerCase().includes(q) || (s.translated_text || "").toLowerCase().includes(q),
    );
  }, [segments, query]);
  const activeId = segments.find((s) => currentTime >= s.start_time && currentTime < s.end_time)?.id ?? null;

  const startEdit = (segment: TranscriptSegment) => {
    setEditingId(segment.id);
    setEditText(segment.original_text);
    setEditTranslated(segment.translated_text || "");
    setEditSpeakerId(segment.speaker_id || "");
    setError(null);
  };

  const saveEdit = async (segment: TranscriptSegment) => {
    if (!editText.trim()) {
      setError("Transcript text cannot be empty. Delete the segment instead.");
      return;
    }
    setBusyId(segment.id);
    setError(null);
    try {
      await api.updateSegment(segment.id, {
        original_text: editText.trim(),
        speaker_id: editSpeakerId || null,
        ...(segment.translated_text !== null ? { translated_text: editTranslated.trim() || null } : {}),
      });
      setEditingId(null);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save the segment.");
    } finally {
      setBusyId(null);
    }
  };

  const removeSegment = async (segment: TranscriptSegment) => {
    setBusyId(segment.id);
    setError(null);
    try {
      await api.deleteSegment(segment.id);
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete the segment.");
    } finally {
      setBusyId(null);
    }
  };

  const translate = async () => {
    setTranslating(true);
    setError(null);
    setTranslateMsg(null);
    try {
      const res = await api.translateRecording(rec.id, translateTo);
      await refresh();
      setTranslateMsg(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Translation failed.");
    } finally {
      setTranslating(false);
    }
  };

  if (segments.length === 0) {
    return (
      <div className="card flex flex-col items-center justify-center px-6 py-14 text-center">
        <p className="font-medium text-ink">No transcript segments yet</p>
        <p className="mt-1 max-w-sm text-sm text-muted">
          {rec.status === "completed"
            ? "This recording has no transcript text. Re-run the pipeline from the Overview tab."
            : "Transcription starts automatically. This tab updates as soon as segments are ready."}
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Toolbar */}
      <div className="card flex flex-col gap-3 p-4 md:flex-row md:items-center md:justify-between">
        <div className="relative md:w-72">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-faint" />
          <input
            className="input pl-10"
            placeholder="Find in transcript…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Find in transcript"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {hasTranslation && (
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-muted">
              <input
                type="checkbox"
                className="h-4 w-4 accent-[#9c7a2b]"
                checked={showTranslation}
                onChange={(e) => setShowTranslation(e.target.checked)}
              />
              Show translation
            </label>
          )}
          <span className="chip">
            <Languages className="h-3 w-3" />
            {languageLabel(rec.language)}
          </span>
        </div>
      </div>

      {/* Translation controls */}
      <div className="card flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-sm text-muted">
          {hasTranslation ? (
            <span>
              Translated to <span className="font-medium text-ink">{rec.target_language || "target language"}</span>. The
              original text is always kept.
            </span>
          ) : (
            <span>Translate this transcript into another language. The original stays next to the translation.</span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <select
            className="input w-auto"
            value={translateTo}
            onChange={(e) => setTranslateTo(e.target.value)}
            aria-label="Translation language"
          >
            {TARGET_LANGUAGES.map((lang) => (
              <option key={lang} value={lang}>
                {lang}
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-ghost" onClick={() => void translate()} disabled={translating}>
            {translating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Languages className="h-4 w-4" />}
            {hasTranslation ? "Translate again" : "Translate"}
          </button>
        </div>
      </div>

      {translateMsg && <Notice tone="success">{translateMsg}</Notice>}
      {error && <Notice tone="error">{error}</Notice>}

      {/* Segments */}
      <div className="card space-y-1 p-3 sm:p-4">
        {filtered.length === 0 && (
          <p className="px-2 py-6 text-center text-sm text-muted">No segments contain “{query}”.</p>
        )}
        {filtered.map((segment) => {
          const isActive = segment.id === activeId;
          const editing = editingId === segment.id;
          const busy = busyId === segment.id;
          const speaker = names[segment.speaker_id || ""] || "Unassigned";
          return (
            <div
              key={segment.id}
              id={`segment-${segment.id}`}
              className={`group rounded-2xl border px-3 py-3 transition-colors sm:px-4 ${
                isActive ? "border-gold/60 bg-gold-soft/50" : "border-transparent hover:border-line hover:bg-paper"
              }`}
            >
              {editing ? (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span className="rounded-md bg-gold-soft px-1.5 py-0.5 font-medium tabular-nums text-gold-strong">
                      {formatDuration(segment.start_time)}
                    </span>
                    <select
                      className="input w-auto py-1.5 text-xs"
                      value={editSpeakerId}
                      onChange={(e) => setEditSpeakerId(e.target.value)}
                      aria-label="Segment speaker"
                    >
                      <option value="">Unassigned</option>
                      {rec.speakers.map((sp) => (
                        <option key={sp.id} value={sp.id}>
                          {sp.display_name || sp.speaker_label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <textarea
                    className="input min-h-[84px] leading-relaxed"
                    value={editText}
                    onChange={(e) => setEditText(e.target.value)}
                    aria-label="Transcript text"
                  />
                  {segment.translated_text !== null && (
                    <textarea
                      className="input min-h-[64px] leading-relaxed"
                      value={editTranslated}
                      onChange={(e) => setEditTranslated(e.target.value)}
                      aria-label="Translated text"
                      placeholder="Translated text"
                    />
                  )}
                  <div className="flex items-center gap-2">
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => void saveEdit(segment)} disabled={busy}>
                      {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />}
                      Save
                    </button>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditingId(null)} disabled={busy}>
                      <X className="h-3.5 w-3.5" />
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="flex items-start gap-3">
                  <button
                    type="button"
                    onClick={() => onSeek(segment.start_time)}
                    className="mt-0.5 shrink-0 cursor-pointer rounded-md bg-mist px-1.5 py-0.5 text-[0.7rem] font-medium tabular-nums text-muted transition-colors hover:bg-gold-soft hover:text-gold-strong"
                    title="Jump to this moment"
                  >
                    {formatDuration(segment.start_time)}
                  </button>
                  <div className="min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => onSeek(segment.start_time)}
                      className="block w-full cursor-pointer text-left"
                    >
                      <span className="mr-2 text-[0.78rem] font-semibold text-ink">{speaker}</span>
                      <span className="text-sm leading-relaxed text-ink">{segment.original_text}</span>
                      {showTranslation && segment.translated_text && (
                        <span className="mt-1 block text-sm leading-relaxed text-muted">
                          <span className="mr-1.5 text-[0.68rem] uppercase tracking-wide text-faint">
                            {rec.target_language || "translated"}
                          </span>
                          {segment.translated_text}
                        </span>
                      )}
                    </button>
                  </div>
                  <div className="flex shrink-0 items-center gap-0.5 opacity-100 transition-opacity sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
                    <button
                      type="button"
                      className="btn btn-subtle btn-sm btn-icon"
                      onClick={() => startEdit(segment)}
                      aria-label="Edit segment"
                      title="Edit segment"
                      disabled={busy}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      className="btn btn-subtle btn-sm btn-icon hover:text-danger"
                      onClick={() => void removeSegment(segment)}
                      aria-label="Delete segment"
                      title="Delete segment"
                      disabled={busy}
                    >
                      {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      <p className="text-xs leading-relaxed text-faint">
        Click any segment or timestamp to jump to that moment in the audio. Speaker labels and text can be corrected
        at any time — automatic detection is not perfect, especially with mixed languages or overlapping speech.
      </p>
    </div>
  );
}
