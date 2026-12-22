"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowUpRight, CheckSquare, Clock, Languages, Pencil, Trash2, Users } from "lucide-react";
import { api } from "@/lib/api";
import { formatDuration, languageLabel, relativeTime } from "@/lib/format";
import type { RecordingListItem } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

export function RecordingCard({
  item,
  folderName,
  onDeleted,
  onRename,
}: {
  item: RecordingListItem;
  folderName?: string;
  onDeleted?: (id: string) => void;
  onRename?: (item: RecordingListItem) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const remove = async () => {
    setDeleting(true);
    setError(null);
    try {
      await api.deleteRecording(item.id);
      onDeleted?.(item.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete the recording.");
      setDeleting(false);
    }
  };

  const processing = item.status === "queued" || item.status === "processing";

  return (
    <article className="card group flex flex-col gap-3 p-5 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Link href={`/recordings/${item.id}`} className="block">
            <h3 className="truncate text-[0.98rem] font-semibold tracking-tight text-ink transition-colors group-hover:text-gold-strong">
              {item.title}
            </h3>
          </Link>
          <p className="mt-1 text-xs text-faint">
            {relativeTime(item.created_at)}
            {folderName ? ` · ${folderName}` : ""}
          </p>
        </div>
        <StatusBadge status={item.status} />
      </div>

      {processing ? (
        <div>
          <div className="h-1.5 overflow-hidden rounded-full bg-mist">
            <div className="h-full rounded-full bg-gold transition-all duration-500" style={{ width: `${Math.max(6, item.progress)}%` }} />
          </div>
          <p className="mt-1.5 text-xs text-muted">
            {item.status === "queued" ? "Waiting in queue…" : `Transcribing and analysing… ${item.progress}%`}
          </p>
        </div>
      ) : item.status === "failed" ? (
        <p className="line-clamp-2 text-xs leading-relaxed text-danger">{item.error || "Processing failed."}</p>
      ) : item.short_summary ? (
        <p className="line-clamp-2 text-[0.83rem] leading-relaxed text-muted">{item.short_summary}</p>
      ) : (
        <p className="text-xs italic text-faint">Transcript ready. No AI summary yet.</p>
      )}

      <div className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[0.72rem] text-muted">
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3.5 w-3.5 text-faint" />
          {formatDuration(item.duration)}
        </span>
        <span className="inline-flex items-center gap-1">
          <Languages className="h-3.5 w-3.5 text-faint" />
          {languageLabel(item.language)}
        </span>
        {item.speaker_count > 0 && (
          <span className="inline-flex items-center gap-1">
            <Users className="h-3.5 w-3.5 text-faint" />
            {item.speaker_count}
          </span>
        )}
        {item.pending_action_items > 0 && (
          <span className="inline-flex items-center gap-1 text-gold-strong">
            <CheckSquare className="h-3.5 w-3.5" />
            {item.pending_action_items} pending
          </span>
        )}
      </div>

      {item.tags.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {item.tags.slice(0, 4).map((tag) => (
            <span key={tag} className="chip">
              {tag}
            </span>
          ))}
          {item.tags.length > 4 && <span className="chip">+{item.tags.length - 4}</span>}
        </div>
      )}

      {error && <p className="text-xs text-danger">{error}</p>}

      <div className="flex items-center justify-between border-t border-line pt-3">
        <Link href={`/recordings/${item.id}`} className="inline-flex items-center gap-1 text-xs font-medium text-gold-strong hover:underline">
          Open recording
          <ArrowUpRight className="h-3.5 w-3.5" />
        </Link>
        {confirming ? (
          <span className="flex items-center gap-1.5 text-xs">
            <span className="text-muted">Delete?</span>
            <button type="button" className="btn btn-danger btn-sm" onClick={remove} disabled={deleting}>
              {deleting ? "Deleting…" : "Yes, delete"}
            </button>
            <button type="button" className="btn btn-subtle btn-sm" onClick={() => setConfirming(false)} disabled={deleting}>
              Cancel
            </button>
          </span>
        ) : (
          <span className="flex items-center gap-1">
            {onRename && (
              <button
                type="button"
                className="btn btn-subtle btn-sm btn-icon"
                onClick={() => onRename(item)}
                aria-label={`Rename ${item.title}`}
                title="Rename"
              >
                <Pencil className="h-3.5 w-3.5" />
              </button>
            )}
            <button
              type="button"
              className="btn btn-subtle btn-sm btn-icon"
              onClick={() => setConfirming(true)}
              aria-label={`Delete ${item.title}`}
              title="Delete"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </span>
        )}
      </div>
    </article>
  );
}
