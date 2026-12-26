import type { RecordingDetail } from "@/lib/types";

export type TabKey = "overview" | "transcript" | "speakers" | "summary" | "actions" | "chat";

export type SeekFn = (seconds: number, play?: boolean) => void;

export type TabProps = {
  rec: RecordingDetail;
  refresh: () => Promise<void> | void;
  onSeek: SeekFn;
};

// Older recordings also carry this marker in their saved summary.
export const highlightPrefix = "Transcript highlights — ";

export type ExportFormat = "txt" | "pdf" | "docx" | "srt" | "json" | "csv";

export function speakerNameMap(rec: RecordingDetail): Record<string, string> {
  const map: Record<string, string> = {};
  rec.speakers.forEach((speaker) => {
    map[speaker.id] = speaker.display_name || speaker.speaker_label;
  });
  return map;
}

export function newLocalId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function parseTags(value: string): string[] {
  return value
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);
}
