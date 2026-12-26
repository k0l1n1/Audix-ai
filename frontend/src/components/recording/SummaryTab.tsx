"use client";

import { useState, type ReactNode } from "react";
import {
  AlertTriangle,
  Bell,
  Check,
  Copy,
  FileText,
  HelpCircle,
  Lightbulb,
  ListChecks,
  Loader2,
  RefreshCw,
  Sparkles,
  Tags,
} from "lucide-react";
import { formatDuration } from "@/lib/format";
import type { MeetingSummary, RecordingDetail, SummaryTemplate } from "@/lib/types";
import { highlightPrefix, type TabProps } from "./shared";

type SectionKey = "topics" | "key_points" | "decisions" | "problems" | "open_questions" | "announcements";

const SECTIONS: { key: SectionKey; label: string; icon: ReactNode; accent?: boolean }[] = [
  { key: "topics", label: "Main discussion topics", icon: <Tags className="h-4 w-4" /> },
  { key: "key_points", label: "Key points", icon: <Lightbulb className="h-4 w-4" /> },
  { key: "decisions", label: "Important decisions", icon: <ListChecks className="h-4 w-4" />, accent: true },
  { key: "problems", label: "Problems & concerns", icon: <AlertTriangle className="h-4 w-4" /> },
  { key: "open_questions", label: "Unresolved questions", icon: <HelpCircle className="h-4 w-4" /> },
  { key: "announcements", label: "Announcements", icon: <Bell className="h-4 w-4" /> },
];

const TEMPLATES: { value: SummaryTemplate; label: string }[] = [
  { value: "general", label: "General meeting" },
  { value: "standup", label: "Engineering standup" },
  { value: "client-call", label: "Client call" },
  { value: "interview", label: "Interview" },
  { value: "1on1", label: "1:1 check-in" },
];

function sectionItems(summary: MeetingSummary, key: SectionKey): string[] {
  const value = summary[key];
  return Array.isArray(value) ? value.map((item) => String(item)) : [];
}

function buildMarkdownReport(rec: RecordingDetail, summary: MeetingSummary): string {
  const lines: string[] = [`# ${rec.title}`, ""];
  lines.push("## Summary", summary.short_summary, "");
  if (summary.detailed_summary && summary.detailed_summary !== summary.short_summary) {
    lines.push("## Detailed Notes", summary.detailed_summary, "");
  }
  for (const sec of SECTIONS) {
    const items = sectionItems(summary, sec.key);
    if (items.length) {
      lines.push(`## ${sec.label}`, ...items.map((item) => `- ${item}`), "");
    }
  }
  if (rec.action_items.length) {
    lines.push("## Action Items");
    for (const a of rec.action_items) {
      const box = a.status === "completed" ? "[x]" : "[ ]";
      const meta = [
        a.assigned_to ? `@${a.assigned_to}` : null,
        a.deadline ? `due ${a.deadline}` : null,
        a.source_timestamp !== null && a.source_timestamp !== undefined ? formatDuration(a.source_timestamp) : null,
      ]
        .filter(Boolean)
        .join(" · ");
      lines.push(`- ${box} **${a.title}**${meta ? ` (${meta})` : ""}`);
    }
    lines.push("");
  }
  return lines.join("\n");
}

export function SummaryTab({
  rec,
  onSeek,
  onReprocess,
  reprocessing,
  onAnalyzeOnly,
  analyzing,
}: TabProps & {
  onReprocess: () => void;
  reprocessing: boolean;
  onAnalyzeOnly: (template: SummaryTemplate) => void;
  analyzing: boolean;
}) {
  const [template, setTemplate] = useState<SummaryTemplate>("general");
  const [copied, setCopied] = useState(false);
  const summary = rec.summary;
  const highlights = summary?.short_summary.startsWith(highlightPrefix);

  const copyMarkdown = async () => {
    if (!summary) return;
    try {
      await navigator.clipboard.writeText(buildMarkdownReport(rec, summary));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard unavailable
    }
  };

  if (!summary) {
    return (
      <div className="card flex flex-col items-center justify-center px-6 py-14 text-center">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gold-soft text-gold-strong">
          <Sparkles className="h-5 w-5" />
        </span>
        <p className="mt-4 font-medium text-ink">No summary yet</p>
        <p className="mt-1 max-w-md text-sm leading-relaxed text-muted">
          {rec.status === "completed"
            ? "Generate a summary from your transcript. Without a language model, Audix selects timestamped highlights."
            : "The summary will appear here after processing finishes."}
        </p>
        {rec.status === "completed" && (
          <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
            <select
              className="input w-auto"
              value={template}
              onChange={(e) => setTemplate(e.target.value as SummaryTemplate)}
              aria-label="Summary template"
            >
              {TEMPLATES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            {rec.segments.length > 0 ? (
              <button type="button" className="btn btn-gold" onClick={() => onAnalyzeOnly(template)} disabled={analyzing}>
                {analyzing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                {analyzing ? "Analysing…" : "Generate summary"}
              </button>
            ) : (
              <button type="button" className="btn btn-gold" onClick={onReprocess} disabled={reprocessing}>
                {reprocessing ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
                {reprocessing ? "Queuing…" : "Generate summary"}
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {highlights && (
        <p className="card p-4 text-sm text-muted">
          These are direct quotes from the transcript. Select a timestamp to listen.
          Existing tasks are unchanged.
        </p>
      )}
      {/* Actions toolbar */}
      <div className="card flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <select
            className="input w-auto py-1.5 text-xs"
            value={template}
            onChange={(e) => setTemplate(e.target.value as SummaryTemplate)}
            aria-label="Summary template"
          >
            {TEMPLATES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => onAnalyzeOnly(template)}
            disabled={analyzing || rec.segments.length === 0}
            title="Refresh summary using your edited transcript and speaker names"
          >
            {analyzing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
            {analyzing ? "Refreshing…" : "Regenerate summary"}
          </button>
        </div>

        <button type="button" className="btn btn-subtle btn-sm self-start sm:self-auto" onClick={() => void copyMarkdown()}>
          {copied ? <Check className="h-3.5 w-3.5 text-[#276b3a]" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? "Copied Markdown" : "Copy as Markdown"}
        </button>
      </div>

      <section className="card overflow-hidden">
        <div className="border-b border-line bg-gradient-to-br from-white to-gold-soft/40 px-6 py-6">
          <p className="eyebrow inline-flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5" />
            {highlights ? "Local highlights" : "Short summary"}
          </p>
          <p className="mt-3 text-[1.05rem] leading-relaxed text-ink">{highlights ? summary.short_summary.slice(highlightPrefix.length) : summary.short_summary}</p>
        </div>
        <div className="px-6 py-6">
          <p className="eyebrow inline-flex items-center gap-1.5">
            <FileText className="h-3.5 w-3.5" />
            {highlights ? "In the recording" : "Detailed summary"}
          </p>
          <div className="mt-3 space-y-3 text-[0.93rem] leading-relaxed text-muted">
            {summary.detailed_summary
              .split(/\n+/)
              .map((para) => para.trim())
              .filter(Boolean)
              .map((para, index) => {
                const stamp = highlights && /^\[(\d+:\d{2}(?::\d{2})?)\] /.exec(para);
                if (!stamp) return <p key={index}>{para}</p>;
                const seconds = stamp[1].split(":").reduce((n, part) => n * 60 + Number(part), 0);
                return (
                  <p key={index} className="flex items-baseline gap-3">
                    <button
                      type="button"
                      className="chip chip-gold shrink-0 tabular-nums hover:underline"
                      aria-label={`Listen at ${stamp[1]}`}
                      onClick={() => onSeek(seconds, true)}
                    >
                      {stamp[1]}
                    </button>
                    <span>{para.slice(stamp[0].length)}</span>
                  </p>
                );
              })}
          </div>
        </div>
      </section>

      {!highlights && <div className="grid gap-4 md:grid-cols-2">
        {SECTIONS.map((section) => {
          const items = sectionItems(summary, section.key);
          return (
            <section
              key={section.key}
              className={`card p-5 ${section.accent ? "border-[#ecdfbd] bg-gradient-to-br from-white to-gold-soft/40" : ""}`}
            >
              <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
                <span className={section.accent ? "text-gold-strong" : "text-gold"}>{section.icon}</span>
                {section.label}
              </h3>
              {items.length === 0 ? (
                <p className="mt-3 text-sm italic text-faint">Nothing of this kind was found in the conversation.</p>
              ) : (
                <ul className="mt-3 space-y-2">
                  {items.map((item, index) => (
                    <li key={index} className="flex gap-2.5 text-sm leading-relaxed text-muted">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-gold" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          );
        })}
      </div>}

      <p className="text-xs leading-relaxed text-faint">
        Check important details against the recording before acting on them.
      </p>
    </div>
  );
}
