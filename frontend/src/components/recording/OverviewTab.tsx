"use client";

import { useEffect, useState } from "react";
import {
  CalendarDays,
  Clock,
  FileText,
  FolderOpen,
  Languages,
  Loader2,
  RefreshCw,
  Save,
  Sparkles,
  Tag,
  Trash2,
  Users,
} from "lucide-react";
import { Notice } from "@/components/Notice";
import { ApiError, api } from "@/lib/api";
import { formatDateTime, formatDuration, languageLabel } from "@/lib/format";
import type { Folder, SummaryTemplate } from "@/lib/types";
import { highlightPrefix, parseTags, speakerNameMap, type TabProps } from "./shared";

export function OverviewTab({
  rec,
  refresh,
  folders,
  onReprocess,
  reprocessing,
  onAnalyzeOnly,
  analyzing,
  onRequestDelete,
}: TabProps & {
  folders: Folder[];
  onReprocess: () => void;
  reprocessing: boolean;
  onAnalyzeOnly: (template: SummaryTemplate) => void;
  analyzing: boolean;
  onRequestDelete: () => void;
}) {
  const [title, setTitle] = useState(rec.title);
  const [folderId, setFolderId] = useState(rec.folder_id || "");
  const [tagsInput, setTagsInput] = useState(rec.tags.join(", "));
  const [promptInput, setPromptInput] = useState(rec.initial_prompt || "");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    setTitle(rec.title);
    setFolderId(rec.folder_id || "");
    setTagsInput(rec.tags.join(", "));
    setPromptInput(rec.initial_prompt || "");
  }, [rec.id, rec.title, rec.folder_id, rec.tags, rec.initial_prompt]);

  const dirty =
    title.trim() !== rec.title ||
    (folderId || null) !== (rec.folder_id || null) ||
    tagsInput !== rec.tags.join(", ") ||
    promptInput.trim() !== (rec.initial_prompt || "");

  const save = async () => {
    if (!title.trim()) {
      setSaveError("The title cannot be empty.");
      return;
    }
    setSaving(true);
    setSaveError(null);
    setSaved(false);
    try {
      await api.updateRecording(rec.id, {
        title: title.trim(),
        folder_id: folderId || null,
        tags: parseTags(tagsInput),
        initial_prompt: promptInput.trim() || null,
      });
      await refresh();
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2500);
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : "Could not save changes.");
    } finally {
      setSaving(false);
    }
  };

  const summary = rec.summary;
  const highlights = summary?.short_summary.startsWith(highlightPrefix);
  const names = speakerNameMap(rec);
  const participants = Array.from(new Set(Object.values(names)));
  const completed = rec.action_items.filter((a) => a.status === "completed").length;

  const details: { icon: React.ReactNode; label: string; value: string }[] = [
    { icon: <Clock className="h-4 w-4" />, label: "Duration", value: formatDuration(rec.duration) },
    { icon: <Languages className="h-4 w-4" />, label: "Language", value: languageLabel(rec.language) },
    { icon: <Users className="h-4 w-4" />, label: "Speakers", value: `${rec.speakers.length}` },
    { icon: <FileText className="h-4 w-4" />, label: "Transcribed words", value: rec.word_count.toLocaleString() },
    { icon: <CalendarDays className="h-4 w-4" />, label: "Uploaded", value: formatDateTime(rec.created_at) },
  ];

  return (
    <div className="grid gap-5 lg:grid-cols-[1.2fr_0.8fr]">
      <div className="space-y-5">
        {/* Summary preview */}
        <section className="card p-6">
          <div className="flex items-center justify-between gap-3">
            <h2 className="section-title text-xl">At a glance</h2>
            {summary && (
              <span className="chip chip-gold">
                <Sparkles className="h-3 w-3" />
                {highlights ? "Local highlights" : "AI summary"}
              </span>
            )}
          </div>
          {summary ? (
            <>
              <p className="mt-3 text-[0.95rem] leading-relaxed text-ink">{highlights ? summary.short_summary.slice(highlightPrefix.length) : summary.short_summary}</p>
              {!highlights && <div className="mt-5 grid gap-4 sm:grid-cols-2">
                <div className="rounded-2xl bg-paper p-4">
                  <p className="eyebrow mb-2">Decisions</p>
                  {summary.decisions.length ? (
                    <ul className="space-y-1.5 text-sm text-muted">
                      {summary.decisions.slice(0, 4).map((item, i) => (
                        <li key={i} className="flex gap-2">
                          <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-gold" />
                          {item}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-sm text-faint">No explicit decisions were recorded.</p>
                  )}
                </div>
                <div className="rounded-2xl bg-paper p-4">
                  <p className="eyebrow mb-2">Open questions</p>
                  {summary.open_questions.length ? (
                    <ul className="space-y-1.5 text-sm text-muted">
                      {summary.open_questions.slice(0, 4).map((item, i) => (
                        <li key={i} className="flex gap-2">
                          <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-gold" />
                          {item}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-sm text-faint">No unresolved questions were left.</p>
                  )}
                </div>
              </div>}
              <p className="mt-4 text-xs text-faint">
                {rec.action_items.length} action item{rec.action_items.length === 1 ? "" : "s"} ·{" "}
                {completed} completed
              </p>
            </>
          ) : (
            <p className="mt-3 text-sm leading-relaxed text-muted">
              {rec.status === "completed"
                ? "Open the Summary tab to generate notes from your transcript."
                : "The summary appears here once processing finishes."}
            </p>
          )}
        </section>

        {/* Organise */}
        <section className="card p-6">
          <h2 className="section-title text-xl">Organise</h2>
          <p className="mt-1 text-sm text-muted">Rename the recording, move it to a folder, add tags, or set transcription vocabulary hints.</p>

          <div className="mt-5 space-y-4">
            {saveError && <Notice tone="error">{saveError}</Notice>}
            <div>
              <label className="label" htmlFor="overview-title">
                Title
              </label>
              <input
                id="overview-title"
                className="input"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={300}
              />
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="label" htmlFor="overview-folder">
                  <FolderOpen className="mr-1 inline h-3 w-3" />
                  Folder
                </label>
                <select id="overview-folder" className="input" value={folderId} onChange={(e) => setFolderId(e.target.value)}>
                  <option value="">No folder</option>
                  {folders.map((folder) => (
                    <option key={folder.id} value={folder.id}>
                      {folder.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="overview-tags">
                  <Tag className="mr-1 inline h-3 w-3" />
                  Tags (comma separated)
                </label>
                <input
                  id="overview-tags"
                  className="input"
                  value={tagsInput}
                  onChange={(e) => setTagsInput(e.target.value)}
                  placeholder="client, roadmap, q3"
                />
              </div>
            </div>
            <div>
              <label className="label" htmlFor="overview-prompt">
                Keywords / speaker names (used if re-transcribing)
              </label>
              <input
                id="overview-prompt"
                className="input"
                value={promptInput}
                onChange={(e) => setPromptInput(e.target.value)}
                placeholder="e.g. VoxAI, Priya, Kubernetes, Q4 OKRs"
                maxLength={1000}
              />
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button type="button" className="btn btn-primary" onClick={() => void save()} disabled={saving || !dirty}>
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                Save changes
              </button>
              {saved && <span className="text-xs font-medium text-[#276b3a]">Saved</span>}
              {!dirty && !saved && <span className="text-xs text-faint">No unsaved changes</span>}
            </div>
          </div>
        </section>
      </div>

      <div className="space-y-5">
        <section className="card p-6">
          <h2 className="section-title text-xl">Recording details</h2>
          <dl className="mt-4 space-y-3.5">
            {details.map((row) => (
              <div key={row.label} className="flex items-center justify-between gap-3 text-sm">
                <dt className="flex items-center gap-2 text-muted">
                  <span className="text-faint">{row.icon}</span>
                  {row.label}
                </dt>
                <dd className="text-right font-medium text-ink">{row.value}</dd>
              </div>
            ))}
            <div className="flex items-center justify-between gap-3 text-sm">
              <dt className="flex items-center gap-2 text-muted">
                <span className="text-faint"><Tag className="h-4 w-4" /></span>
                Category
              </dt>
              <dd className="text-right font-medium text-ink">{rec.category || "—"}</dd>
            </div>
            {rec.target_language && (
              <div className="flex items-center justify-between gap-3 text-sm">
                <dt className="flex items-center gap-2 text-muted">
                  <span className="text-faint"><Languages className="h-4 w-4" /></span>
                  Translation
                </dt>
                <dd className="text-right font-medium text-ink">{rec.target_language}</dd>
              </div>
            )}
          </dl>
          {participants.length > 0 && (
            <div className="mt-5 border-t border-line pt-4">
              <p className="label">Participants</p>
              <div className="flex flex-wrap gap-1.5">
                {participants.map((name) => (
                  <span key={name} className="chip">{name}</span>
                ))}
              </div>
            </div>
          )}
          {rec.original_filename && (
            <p className="mt-4 truncate text-xs text-faint" title={rec.original_filename}>
              File: {rec.original_filename}
            </p>
          )}
        </section>

        <section className="card p-6">
          <h2 className="section-title text-xl">Processing</h2>
          <p className="mt-2 text-sm leading-relaxed text-muted">
            Use <strong>Refresh summary</strong> to regenerate insights from your edited transcript and speaker
            names without losing edits, or re-run the full audio pipeline from scratch.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {rec.segments.length > 0 && (
              <button
                type="button"
                className="btn btn-gold"
                onClick={() => onAnalyzeOnly("general")}
                disabled={analyzing || reprocessing}
              >
                {analyzing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                {analyzing ? "Analysing…" : "Refresh summary"}
              </button>
            )}
            <button type="button" className="btn btn-ghost" onClick={onReprocess} disabled={reprocessing || analyzing}>
              {reprocessing ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              {reprocessing ? "Queuing…" : "Re-run full pipeline"}
            </button>
            <button type="button" className="btn btn-danger" onClick={onRequestDelete}>
              <Trash2 className="h-4 w-4" />
              Delete recording
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
