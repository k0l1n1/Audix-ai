# VoxAI — Architecture

> Every Conversation. Intelligently Understood.

VoxAI is a voice intelligence platform. It turns live or uploaded conversations into transcripts,
speaker-labelled dialogue, translations, summaries, decisions, action items and a searchable
assistant — with private, per-user storage.

## 1. System overview

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                            Browser (Next.js 15)                             │
│  Landing · Auth · Dashboard · Library · Live Recording · Recording Details  │
│  Web Audio API + AudioWorklet (PCM16 16 kHz) · MediaRecorder (upload blob)  │
└───────────────┬──────────────────────────────────────────────┬───────────────┘
                │ REST (Bearer JWT)                            │ WebSocket (JWT in query)
                ▼                                              ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                         Backend (FastAPI, Python 3.12)                       │
│  Routers: auth · recordings · segments · speakers · action_items · chat ·   │
│           library (stats, folders) · ws (/api/ws/transcribe)                │
│  Core: settings · JWT security · rate limiter · CORS                        │
│  Services:                                                                   │
│   • audio.py        validation, ffprobe duration, ffmpeg → 16 kHz mono WAV   │
│   • registry.py     chooses AI providers from env (easy to swap/mock)       │
│   • transcription/  FasterWhisperProvider · OpenAIWhisperProvider            │
│   • diarization/    PyannoteDiarizer · SingleSpeakerDiarizer fallback       │
│   • llm/            OpenAICompatibleLLM (OpenAI, Groq, OpenRouter, vLLM)   │
│   • embeddings/     OpenAIEmbeddingProvider · SentenceTransformerProvider   │
│   • analysis.py     summary + decisions + action items (strict JSON schema) │
│   • translation.py  batched segment translation, original preserved         │
│   • chat.py         RAG: retrieve → prompt → answer + citations             │
│   • exports.py      TXT · SRT · JSON · CSV · DOCX · PDF                     │
│   • pipeline.py     async end-to-end processing                             │
│   • worker.py       ThreadPoolExecutor background jobs                      │
│   • live.py         overlapping window buffer + timestamp reconciliation     │
│  Storage: LocalStorage (private disk) | SupabaseStorage (private bucket)    │
└───────┬───────────────────────────────────────┬──────────────────────────────┘
        │ SQLAlchemy                            │ HTTPS
        ▼                                       ▼
┌───────────────────────────┐        ┌──────────────────────────────────────┐
│ SQLite (local dev/tests)  │        │ Supabase (production)                │
│ or Supabase Postgres +    │        │ • Postgres + pgvector (HNSW index)   │
│ pgvector (embedding col)  │        │ • Row Level Security on every table  │
│ 8 tables, indexed         │        │ • Private `recordings` storage bucket│
└───────────────────────────┘        └──────────────────────────────────────┘
```

## 2. Folder structure

```
Audix-ai/
├── .env.example                 # every backend + frontend variable, documented
├── render.yaml                  # Render blueprint (backend Docker service)
├── docs/
│   ├── ARCHITECTURE.md
│   └── DEPLOYMENT.md
├── supabase/migrations/
│   ├── 0001_init.sql            # tables, indexes, pgvector, match function
│   ├── 0002_rls_and_storage.sql # RLS policies + private bucket policies
│   ├── 0003_performance_indexes.sql
│   └── 0004_transcript_quality.sql
├── backend/
│   ├── requirements.txt         # core API (FastAPI, SQLAlchemy, reportlab, docx…)
│   ├── requirements-ai.txt      # faster-whisper, sentence-transformers, pyannote
│   ├── requirements-supabase.txt# psycopg + pgvector for Supabase Postgres
│   ├── requirements-dev.txt     # pytest, coverage
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py              # create_app, middleware, routers, error handlers
│   │   ├── schemas.py           # Pydantic request/response models
│   │   ├── core/                # config.py, security.py, rate_limit.py
│   │   ├── db/                  # database.py (engine, EmbeddingType), models.py
│   │   ├── api/
│   │   │   ├── deps.py          # ownership checks (404 when not yours)
│   │   │   └── routes/          # auth, recordings, segments, action_items, chat, library, ws
│   │   ├── storage/             # LocalStorage, SupabaseStorage
│   │   └── services/            # audio, registry, transcription, diarization, llm,
│   │                            # embeddings, analysis, translation, chat, exports,
│   │                            # pipeline, worker, live, formatting
│   └── tests/                   # 64 pytest tests with fake AI providers
└── frontend/
    ├── package.json
    ├── next.config.ts
    ├── public/pcm-worklet.js    # AudioWorklet: Float32 mic frames → main thread
    └── src/
        ├── app/
        │   ├── page.tsx         # landing
        │   ├── login, signup    # auth screens
        │   ├── dashboard/       # stats, recent recordings, AI insights
        │   ├── live/            # live recording studio
        │   └── recordings/      # library + [id] details page (6 tabs)
        ├── components/          # AppShell, UploadDialog, AudioPlayer, Waveform…
        │   └── recording/       # Overview, Transcript, Speakers, Summary, Actions, Chat tabs
        └── lib/                 # api.ts, auth.tsx, liveCapture.ts, types.ts, format.ts
```

## 3. Processing pipeline

```
Upload / live stop
      │
      ▼
[queued] ──► worker.enqueue_pipeline(recording_id)   (ThreadPoolExecutor, max 2)
      │
      ▼
[processing]
  1. storage.local_path(key) ─► ffmpeg: mono 16 kHz PCM WAV  (never blocks the event loop;
       │                                                     runs in a worker thread)
  2. ffprobe duration
  3. Speech recognition (Whisper)
       • auto language detection (language=None) or forced code
       • faster-whisper (local) or Whisper API (verbose_json segments)
  4. Speaker diarization (pyannote.audio)
       • turns mapped to "Speaker 1..N" ordered by first appearance
       • failure → single-speaker fallback + warning kept on the recording
       • split timed words by speaker changes, falling back to segment overlap
  5. Persist speakers + transcript_segments (original text + timestamps)
  6. Embeddings per segment (OpenAI or sentence-transformers); failures degrade to
     keyword retrieval instead of failing the recording
  7. Translation (if target_language is set and differs from detected language):
     batched LLM translation stored in translated_text, original_text untouched
  8. Structured analysis (JSON validated by Pydantic) or local highlights
     short_summary, detailed_summary, topics, key_points, decisions, problems,
     open_questions, announcements, suggested_title, category, action_items
       • assigned_to / deadline are null unless explicitly stated in the transcript
       • source_timestamp = transcript line start time (seconds) or null
       • AI title applied only when the user did not provide one
  9. status = completed, progress = 100
     warnings about unavailable providers are stored in recording.error and shown as
     a non-blocking notice in the UI
      │
      ▼
[completed] or [failed] (error stored; user can "Try again" → re-run pipeline)
```

Every step updates `recordings.progress` so the UI shows a live progress bar. Long audio is
processed asynchronously; the API returns immediately after upload.

## 4. Live transcription (no native Whisper streaming)

Whisper is not a streaming model, so VoxAI implements incremental chunked transcription:

1. Browser captures the microphone with `getUserMedia`.
2. An `AudioWorklet` (`public/pcm-worklet.js`) collects Float32 samples in 2048-sample batches.
3. Main thread downsamples to 16 kHz mono and converts to Int16 PCM, then sends binary frames over
   the WebSocket `/api/ws/transcribe?token=…&language=…&sample_rate=16000&window_seconds=4`.
4. `LiveTranscriber` buffers PCM. Every `window_seconds - overlap_seconds` (default 2.8 s) it pops a
   window of `window_seconds` (default 4 s) with `overlap_seconds = 1.2`.
5. An energy gate followed by Silero VAD when available skips silent windows.
6. `asyncio.to_thread` runs Whisper on the window (in-memory PCM for local Whisper). The detected
   language is locked on a confident nonempty window.
7. Timestamps are shifted by the window start (`stream_start + segment.start`). Segments that end
   inside already-committed audio (`committed_until`) are dropped, so overlap segments are not
   duplicated.
8. On `{"type":"finalize"}` the remaining tail is transcribed, then a `done` event is sent.
9. Meanwhile `MediaRecorder` records the whole session. On stop the blob is uploaded through the
   normal upload endpoint, so the saved recording gets the full pipeline (diarization, summary,
   action items, embeddings).

WebSocket auth: JWT in the query string is validated before any audio is processed; invalid tokens
get close code `4401`, rate-limited users `4429`. The client reconnects with backoff on unexpected
drops (up to 5 s) while capture continues. Pause suspends the AudioContext and pauses MediaRecorder.

## 5. RAG chat

`services/chat.py`:

1. Retrieve candidates for the question from that recording's segments:
   - if segment embeddings exist and an embedder is configured → cosine similarity;
   - otherwise → keyword scoring (question tokens + phrase bonus).
   - "What did Speaker 2 say…?" restricts the pool to that speaker's segments when they exist.
2. Build a context block `[MM:SS] Speaker: text` (+ translation when present) and inject the last six
   chat messages as history.
3. System prompt forbids outside knowledge and requires `[MM:SS]` citations; if the answer is not in
   the excerpts the model must say so.
4. The response returns `answer`, `citations` (segment id, start/end, speaker, text) and `used_llm`.
5. Without an LLM key, the endpoint returns the top matching excerpts with a clear notice
   (`used_llm=false`) instead of inventing an answer. Both user and assistant turns are stored in
   `conversation_messages` with citations.

For Supabase Postgres at scale, `supabase/migrations/0001_init.sql` ships an HNSW index and a
`match_transcript_segments(recording_id, query_embedding, match_count)` SQL function. The default
Python cosine search keeps SQLite dev and Postgres production behaviour identical.

## 6. Database design

| Table | Purpose | Key columns |
|---|---|---|
| `users` | account profile (local PBKDF2 or Supabase Auth) | id, email, full_name, password_hash, created_at |
| `folders` | user folders | id, user_id → users, name |
| `recordings` | one audio item | id, user_id, title, audio_url (storage key), duration, language, target_language, status, progress, error, category, folder_id, tags |
| `speakers` | anonymous speaker per recording | id, recording_id, speaker_label, display_name |
| `transcript_segments` | timed text | id, recording_id, speaker_id, segment_index, start_time, end_time, original_text, translated_text, language, embedding |
| `meeting_summaries` | AI analysis | id, recording_id (unique), short_summary, detailed_summary, topics/decisions/key_points/problems/open_questions/announcements (JSON) |
| `action_items` | extracted tasks | id, recording_id, title, description, assigned_to, deadline, priority, status, source_timestamp |
| `conversation_messages` | chat history | id, recording_id, role, content, citations (JSON) |

Foreign keys use `ON DELETE CASCADE` from recordings so deleting a recording removes its transcript,
speakers, summary, tasks and chat. Indexes cover (user_id, created_at), (user_id, status),
(recording_id, start_time), (recording_id, status), (recording_id, created_at).

`EmbeddingType` stores vectors as pgvector `vector(N)` on PostgreSQL and JSON text on SQLite, so the
same models run in both environments.

## 7. Modular AI providers

`services/registry.py` selects concrete providers from settings; every provider is an abstract class
with a tiny interface:

| Capability | Interface | Implementations |
|---|---|---|
| Speech-to-text | `TranscriptionProvider.transcribe` | `FasterWhisperProvider`, `OpenAIWhisperProvider` |
| Diarization | `SpeakerDiarizationProvider.diarize` | `PyannoteDiarizer`, `SingleSpeakerDiarizer` |
| LLM | `LLMProvider.complete` | `OpenAICompatibleLLM` (OpenAI, Groq, OpenRouter, vLLM) |
| Embeddings | `EmbeddingProvider.embed` | `OpenAIEmbeddingProvider`, `SentenceTransformerEmbeddingProvider` |

`PipelineDeps` is injected into `run_pipeline`, which is how tests use deterministic fake providers
without network or model downloads. Adding a new provider means implementing one interface and
registering it in `registry.py`.

Provider fallbacks are explicit, never fake:

- No Hugging Face token / pyannote not installed → one speaker labelled "Speaker 1" + warning.
- Without a configured language model, the Summary tab shows ranked timestamped quotes.
  Existing tasks are kept and chat returns retrieved excerpts.
- Embeddings unavailable → chat uses keyword retrieval.
- Translation needs an LLM; failures become warnings and never lose the original transcript.

## 8. Exports

`services/exports.py` builds files from the stored data:

- **TXT** — header + `[MM:SS] Speaker: text` transcript.
- **SRT** — numbered cues `HH:MM:SS,mmm --> HH:MM:SS,mmm` with speaker prefix.
- **JSON** — recording, speakers, segments (with speaker names), summary and action items.
- **CSV** — action items (title, description, assigned_to, deadline, priority, status, timestamp).
- **DOCX** — python-docx meeting notes: summary sections, action item table, transcript.
- **PDF** — reportlab report with gold accent, summary sections, action item table, transcript and
  page footers.

TXT, SRT, DOCX and PDF can export the translated text instead of the original (`?translated=true`).

## 9. Security and privacy

- Passwords hashed with PBKDF2-HMAC-SHA256 (240k iterations, per-user salt).
- JWT access tokens (HS256, configurable expiry). Supabase Auth JWTs are also accepted when
  `SUPABASE_JWT_SECRET` is set; the profile row is created on first use.
- Every recording, segment, speaker, action item and chat route checks ownership and returns 404
  for other users' data.
- Audio is never public: local storage lives outside `public/`, served only through the
  authenticated `/api/recordings/{id}/audio` route; Supabase uses a private bucket with storage
  policies.
- Upload validation: extension allow-list, MIME allow-list, size limit (default 200 MB), empty file
  rejection, filename sanitisation (server-generated storage keys).
- Sliding-window rate limiter on all API routes and WebSocket sessions (per client/IP/token).
- CORS restricted to configured frontend origins.
- WebSocket auth via token; no audio is accepted before authentication.
- Environment variables only; `.env` is git-ignored; production refuses the default JWT secret.
- Users can delete recordings (audio + all derived data), delete their account, and export every
  record as JSON (`/api/auth/export`).
- UI shows a clear "Recording in progress" banner and browser unload warning; docs and UI ask for
  participant consent. Speaker labels are anonymous clusters — VoxAI does not identify real people.

## 10. Testing strategy

64 backend tests (pytest, SQLite, no network, no model downloads):

- auth & account lifecycle, password hashing, isolation between users
- upload validation, size limit, audio download, folders, search, stats
- full pipeline with fake providers: transcript, speaker assignment, embeddings, translation,
  summary, action items, fallbacks (diarization failure, no LLM, LLM failure, no speech, crash)
- RAG chat: retrieval (keyword, vector, speaker-scoped), history, LLM error fallback, citations
- exports: TXT, SRT, JSON, CSV, PDF (`%PDF`), DOCX (zip), translated variant
- segment/speaker/action-item CRUD and ownership
- live transcription: windowing, overlap reconciliation, VAD gate, flush, WebSocket flow and auth

## 11. Deliberate trade-offs

- **Sync SQLAlchemy with thread-offloaded pipeline** keeps SQLite local development trivial; the
  heavy work (ffmpeg, Whisper, pyannote, HTTP calls) runs in worker threads so FastAPI's event loop
  stays responsive. For very high throughput, move the worker to a queue (Celery/RQ) — `enqueue_pipeline`
  is the single integration point.
- **Python-side vector search** works on SQLite and Postgres without extra extensions; the pgvector
  index + RPC function are provided for scaling the Supabase deployment.
- **In-memory rate limiter** suits a single instance; swap for Redis when you run several replicas.
- **Structured analysis** uses one request for short meetings. Longer inputs use overlapping
  sections and successive batches of complete JSON reports. New tasks are deduplicated by
  title and owner. Existing task statuses and manual edits survive regeneration.
- **Live mode transcribes windows, not the final source of truth**; the stored recording is always
  re-transcribed by the full pipeline on stop, so the library transcript is consistent.
