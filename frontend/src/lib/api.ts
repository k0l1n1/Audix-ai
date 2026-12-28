import type {
  ActionItem,
  ChatMessage,
  ChatResponse,
  Folder,
  GlobalActionItem,
  Health,
  MeetingSummary,
  Recording,
  RecordingDetail,
  RecordingListItem,
  SearchMatch,
  Speaker,
  Stats,
  SummaryTemplate,
  TokenResponse,
  TranscriptSegment,
  User,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export const WS_URL = process.env.NEXT_PUBLIC_WS_URL || API_URL.replace(/^http/, "ws");
export const TOKEN_KEY = "voxai_token";

export const tokenStore = {
  get(): string | null {
    if (typeof window === "undefined") return null;
    return window.localStorage.getItem(TOKEN_KEY);
  },
  set(token: string) {
    if (typeof window !== "undefined") window.localStorage.setItem(TOKEN_KEY, token);
  },
  clear() {
    if (typeof window !== "undefined") window.localStorage.removeItem(TOKEN_KEY);
  },
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function readDetail(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => (item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : String(item)))
        .join("; ");
    }
  }
  return fallback;
}

function buildHeaders(auth: boolean, isForm: boolean): HeadersInit {
  const headers: Record<string, string> = {};
  if (auth) {
    const token = tokenStore.get();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  if (!isForm) headers["Content-Type"] = "application/json";
  return headers;
}

async function parseError(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`;
  try {
    const payload = await res.json();
    message = readDetail(payload, message);
  } catch {
    // Not JSON; keep the default message.
  }
  if (res.status === 401 && typeof window !== "undefined" && tokenStore.get()) {
    tokenStore.clear();
    if (!window.location.pathname.startsWith("/login") && !window.location.pathname.startsWith("/signup")) {
      window.location.href = "/login";
    }
  }
  return new ApiError(res.status, message);
}

async function request<T>(path: string, options: RequestInit & { auth?: boolean; form?: boolean } = {}): Promise<T> {
  const { auth = true, form = false, headers, ...rest } = options;
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...rest, headers: { ...buildHeaders(auth, form), ...(headers || {}) } });
  } catch {
    throw new ApiError(0, "Cannot reach the VoxAI server. Check that the backend is running.");
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

async function blobRequest(path: string): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { headers: { Authorization: `Bearer ${tokenStore.get() || ""}` } });
  } catch {
    throw new ApiError(0, "Cannot reach the VoxAI server. Check that the backend is running.");
  }
  if (!res.ok) throw await parseError(res);
  return res;
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

export type UploadInput = {
  file: File;
  title?: string;
  language?: string;
  targetLanguage?: string;
  folderId?: string;
  initialPrompt?: string;
};

export const api = {
  // --- Auth ---
  register: (data: { email: string; password: string; full_name: string }) =>
    request<TokenResponse>("/api/auth/register", {
      method: "POST",
      auth: false,
      body: JSON.stringify(data),
    }),
  login: (data: { email: string; password: string }) =>
    request<TokenResponse>("/api/auth/login", { method: "POST", auth: false, body: JSON.stringify(data) }),
  me: () => request<User>("/api/auth/me"),
  exportAccount: async () => {
    const res = await blobRequest("/api/auth/export");
    triggerDownload(await res.blob(), "voxai-account-export.json");
  },
  deleteAccount: () => request<{ message: string }>("/api/auth/account", { method: "DELETE" }),

  // --- Meta & Global Search ---
  health: () => request<Health>("/api/health", { auth: false }),
  stats: () => request<Stats>("/api/stats"),
  searchLibrary: (q: string, limit = 20) => {
    const search = new URLSearchParams({ q, limit: String(limit) });
    return request<SearchMatch[]>(`/api/search?${search.toString()}`);
  },

  // --- Recordings ---
  listRecordings: (params: Record<string, string | number | undefined> = {}) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== "") search.set(key, String(value));
    });
    const query = search.toString();
    return request<RecordingListItem[]>(`/api/recordings${query ? `?${query}` : ""}`);
  },
  uploadRecording: (input: UploadInput) => {
    const form = new FormData();
    form.append("file", input.file);
    if (input.title) form.append("title", input.title);
    if (input.language && input.language !== "auto") form.append("language", input.language);
    if (input.targetLanguage) form.append("target_language", input.targetLanguage);
    if (input.folderId) form.append("folder_id", input.folderId);
    if (input.initialPrompt) form.append("initial_prompt", input.initialPrompt);
    return request<Recording>("/api/recordings", { method: "POST", form: true, body: form });
  },
  getRecording: (id: string) => request<RecordingDetail>(`/api/recordings/${id}`),
  updateRecording: (
    id: string,
    data: Partial<Pick<Recording, "title" | "folder_id" | "tags" | "target_language" | "category" | "initial_prompt">>,
  ) => request<Recording>(`/api/recordings/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteRecording: (id: string) => request<{ message: string }>(`/api/recordings/${id}`, { method: "DELETE" }),
  reprocessRecording: (id: string) => request<Recording>(`/api/recordings/${id}/process`, { method: "POST" }),
  analyzeRecording: (id: string, template: SummaryTemplate = "general") =>
    request<RecordingDetail>(`/api/recordings/${id}/analyze`, {
      method: "POST",
      body: JSON.stringify({ template }),
    }),
  translateRecording: (id: string, language: string) =>
    request<{ message: string }>(`/api/recordings/${id}/translate`, {
      method: "POST",
      body: JSON.stringify({ language }),
    }),
  proofreadRecording: (id: string) =>
    request<{ message: string }>(`/api/recordings/${id}/proofread`, {
      method: "POST",
    }),
  audioStreamUrl: (id: string) => {
    const token = tokenStore.get() || "";
    return `${API_URL}/api/recordings/${id}/audio?token=${encodeURIComponent(token)}`;
  },
  recordingEventsUrl: (id: string) => {
    const token = tokenStore.get() || "";
    return `${API_URL}/api/recordings/${id}/events?token=${encodeURIComponent(token)}`;
  },
  getAudioBlob: async (id: string) => {
    const res = await blobRequest(`/api/recordings/${id}/audio`);
    return res.blob();
  },
  downloadAudio: async (id: string, filename: string) => {
    const res = await blobRequest(`/api/recordings/${id}/audio?download=true`);
    triggerDownload(await res.blob(), filename);
  },
  exportRecording: async (id: string, format: string, title: string, translated = false) => {
    const res = await blobRequest(`/api/recordings/${id}/export?format=${format}${translated ? "&translated=true" : ""}`);
    const blob = await res.blob();
    const disposition = res.headers.get("Content-Disposition") || "";
    const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
    const safeTitle = title.replace(/[^\w\- ]+/g, "").trim().replace(/\s+/g, "-") || "voxai";
    triggerDownload(blob, match ? decodeURIComponent(match[1]) : `${safeTitle}.${format}`);
  },

  // --- Segments ---
  updateSegment: (
    id: string,
    data: Partial<Pick<TranscriptSegment, "original_text" | "translated_text" | "speaker_id" | "start_time" | "end_time">>,
  ) => request<TranscriptSegment>(`/api/segments/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  splitSegment: (id: string, splitAt: number) =>
    request<TranscriptSegment[]>(`/api/segments/${id}/split`, {
      method: "POST",
      body: JSON.stringify({ split_at: splitAt }),
    }),
  deleteSegment: (id: string) => request<{ message: string }>(`/api/segments/${id}`, { method: "DELETE" }),
  createSegment: (
    recordingId: string,
    data: { start_time: number; end_time: number; original_text: string; speaker_id?: string | null },
  ) => request<TranscriptSegment>(`/api/recordings/${recordingId}/segments`, { method: "POST", body: JSON.stringify(data) }),

  // --- Speakers ---
  createSpeaker: (recordingId: string, data: { speaker_label: string; display_name?: string }) =>
    request<Speaker>(`/api/recordings/${recordingId}/speakers`, { method: "POST", body: JSON.stringify(data) }),
  mergeSpeakers: (recordingId: string, sourceSpeakerId: string, targetSpeakerId: string) =>
    request<Speaker>(`/api/recordings/${recordingId}/speakers/merge`, {
      method: "POST",
      body: JSON.stringify({ source_speaker_id: sourceSpeakerId, target_speaker_id: targetSpeakerId }),
    }),
  updateSpeaker: (id: string, data: { display_name: string | null }) =>
    request<Speaker>(`/api/speakers/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteSpeaker: (id: string) => request<{ message: string }>(`/api/speakers/${id}`, { method: "DELETE" }),

  // --- Action items ---
  listAllActionItems: (params: Record<string, string | number | undefined> = {}) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== "") search.set(key, String(value));
    });
    const query = search.toString();
    return request<GlobalActionItem[]>(`/api/action-items${query ? `?${query}` : ""}`);
  },
  createActionItem: (
    recordingId: string,
    data: {
      title: string;
      description?: string;
      assigned_to?: string | null;
      deadline?: string | null;
      priority?: string;
      status?: string;
      source_timestamp?: number | null;
    },
  ) => request<ActionItem>(`/api/recordings/${recordingId}/action-items`, { method: "POST", body: JSON.stringify(data) }),
  updateActionItem: (
    id: string,
    data: Partial<Pick<ActionItem, "title" | "description" | "assigned_to" | "deadline" | "priority" | "status" | "source_timestamp">>,
  ) => request<ActionItem>(`/api/action-items/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteActionItem: (id: string) => request<{ message: string }>(`/api/action-items/${id}`, { method: "DELETE" }),

  // --- Summary ---
  getSummary: (recordingId: string) => request<MeetingSummary>(`/api/recordings/${recordingId}/summary`),

  // --- Chat ---
  getChatHistory: (recordingId: string) => request<ChatMessage[]>(`/api/recordings/${recordingId}/chat`),
  ask: (recordingId: string, question: string) =>
    request<ChatResponse>(`/api/recordings/${recordingId}/chat`, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  clearChat: (recordingId: string) => request<{ message: string }>(`/api/recordings/${recordingId}/chat`, { method: "DELETE" }),

  // --- Folders ---
  listFolders: () => request<Folder[]>("/api/folders"),
  createFolder: (name: string) => request<Folder>("/api/folders", { method: "POST", body: JSON.stringify({ name }) }),
  deleteFolder: (id: string) => request<{ message: string }>(`/api/folders/${id}`, { method: "DELETE" }),
};
