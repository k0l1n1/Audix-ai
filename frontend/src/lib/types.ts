export type User = {
  id: string;
  email: string;
  full_name: string;
  created_at: string;
};

export type TokenResponse = {
  access_token: string;
  token_type: string;
  user: User;
};

export type RecordingStatus = "queued" | "processing" | "completed" | "failed";

export type SummaryTemplate = "general" | "standup" | "client-call" | "interview" | "1on1";

export type Recording = {
  id: string;
  title: string;
  original_filename: string | null;
  mime_type: string | null;
  size_bytes: number;
  duration: number;
  language: string | null;
  target_language: string | null;
  status: RecordingStatus | string;
  error: string | null;
  progress: number;
  category: string | null;
  folder_id: string | null;
  tags: string[];
  initial_prompt?: string | null;
  created_at: string;
  updated_at: string;
};

export type RecordingListItem = Recording & {
  word_count: number;
  speaker_count: number;
  pending_action_items: number;
  short_summary: string | null;
};

export type Speaker = {
  id: string;
  speaker_label: string;
  display_name: string | null;
};

export type TranscriptSegment = {
  id: string;
  recording_id: string;
  speaker_id: string | null;
  segment_index: number;
  start_time: number;
  end_time: number;
  original_text: string;
  raw_text?: string | null;
  confidence?: number | null;
  correction_source?: string | null;
  translated_text: string | null;
  language: string | null;
};

export type MeetingSummary = {
  id: string;
  recording_id: string;
  short_summary: string;
  detailed_summary: string;
  topics: string[];
  decisions: string[];
  key_points: string[];
  problems: string[];
  open_questions: string[];
  announcements: string[];
  created_at: string;
};

export type ActionItem = {
  id: string;
  recording_id: string;
  title: string;
  description: string;
  assigned_to: string | null;
  deadline: string | null;
  priority: "low" | "medium" | "high" | string;
  status: "pending" | "in_progress" | "completed" | string;
  source_timestamp: number | null;
  created_at: string;
  updated_at: string;
};

export type RecordingDetail = Recording & {
  speakers: Speaker[];
  segments: TranscriptSegment[];
  summary: MeetingSummary | null;
  action_items: ActionItem[];
  word_count: number;
};

export type Citation = {
  segment_id: string;
  start_time: number;
  end_time: number;
  speaker: string | null;
  text: string;
};

export type ChatResponse = {
  answer: string;
  citations: Citation[];
  used_llm: boolean;
  top_k: number;
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant" | string;
  content: string;
  citations: Citation[];
  created_at: string;
};

export type Insight = {
  recording_id: string;
  recording_title: string;
  kind: string;
  text: string;
  created_at: string;
};

export type Stats = {
  total_recordings: number;
  total_duration_seconds: number;
  total_hours: number;
  total_words: number;
  meetings_processed: number;
  pending_action_items: number;
  completed_action_items: number;
  language_count: number;
  recent_insights: Insight[];
  status_counts: Record<string, number>;
};

export type Folder = {
  id: string;
  name: string;
  created_at: string;
};

export type Health = {
  status: string;
  app: string;
  environment: string;
  ai: {
    llm_configured: boolean;
    summary_mode?: "provider" | "extractive";
    llm_provider?: string;
    llm_proofread_enabled?: boolean;
    transcription_provider: string;
    diarization_provider: string;
    diarization_active?: boolean;
    embedding_provider?: string;
    low_memory_mode?: boolean;
    storage_backend: string;
  };
};

export type LiveSegment = {
  id: string;
  start: number;
  end: number;
  text: string;
  language: string | null;
  final: boolean;
};

export type GlobalActionItem = ActionItem & {
  recording_title: string;
};

export type SearchMatch = {
  recording_id: string;
  recording_title: string;
  segment_id: string | null;
  start_time: number | null;
  speaker: string | null;
  snippet: string;
  score: number;
  match_type: string;
};
