# VoxAI

**Every Conversation. Intelligently Understood.**

VoxAI is a real-time voice intelligence platform. It records live conversations or ingests audio
files, transcribes speech, identifies speakers, translates multilingual dialogue, generates
meeting summaries and extracts action items — then lets you ask questions about each recording and
export professional reports.

This is not a thin speech-to-text demo. It is a full-stack application with a FastAPI backend, an
asynchronous AI processing pipeline, a RAG assistant, a relational database with row-level
security, and a premium Next.js dashboard.

---

## Features

| Area | What works |
|---|---|
| **Live transcription** | Browser microphone capture (AudioWorklet), incremental Whisper over WebSocket with overlapping windows and timestamp reconciliation, animated waveform, pause/resume, stop, recording timer, microphone picker, detected-language indicator |
| **Audio upload** | MP3, WAV, M4A, MP4, WebM, OGG, FLAC · validation of type/size · background processing with live progress |
| **Speech recognition** | faster-whisper (local) or Whisper API via `WHISPER_PROVIDER` · auto language detection · segment timestamps · editable transcript |
| **Multilingual** | Detects language (English, Malayalam, Hindi, Tamil and other Whisper languages) · translates transcript into a chosen language via LLM · original text always preserved |
| **Speaker diarization** | pyannote.audio when configured, honest single-speaker fallback otherwise · "Speaker 1..N" labels · rename speakers · reassign segments · per-speaker timeline with clickable blocks |
| **AI summaries** | Short + detailed summary, topics, key points, decisions, problems, open questions, announcements, suggested title, category |
| **Action items** | Task, description, owner and deadline only when explicitly stated, priority, source timestamp, status · edit, delete, complete, add manual tasks |
| **AI chat (RAG)** | Retrieval over transcript segments (vector or keyword), answers with timestamp citations that seek the audio, chat history, honest "excerpts only" mode without an LLM |
| **Library** | Search titles, transcripts and summaries · filter by date, duration, status, folder, tag · sort · rename, delete, download audio · folders and tags |
| **Exports** | TXT transcript, SRT subtitles, JSON data, CSV action items, DOCX meeting notes, PDF meeting report · optional translated-text variant |
| **Dashboard** | Recording hours, transcribed words, meetings processed, pending action items, recent recordings, recent AI insights |
| **Security** | Password hashing, JWT auth, per-user ownership checks, private audio, upload validation, rate limiting (sign-in attempts are limited separately), WebSocket auth, security headers, account export and deletion · privacy and consent page at `/privacy` |

---

## Architecture

```
Browser (Next.js 15 · React 19 · Tailwind v4 · Framer Motion)
   │  REST + WebSocket (JWT)
   ▼
FastAPI backend
   ├── routes: auth · recordings · segments/speakers · action items · chat · stats/folders · ws
   ├── auth: PBKDF2 passwords · VoxAI JWT · Supabase JWT accepted · rate limiter
   ├── pipeline (background thread): ffmpeg → Whisper → diarization → persistence →
   │                                 embeddings → translation → LLM analysis → completed
   ├── providers (swappable): FasterWhisper / OpenAI Whisper · Pyannote / single-speaker ·
   │                          OpenAI-compatible LLM · OpenAI / sentence-transformers embeddings
   ├── RAG chat: retrieve segments → prompt with [MM:SS] context → cited answer
   ├── exports: TXT · SRT · JSON · CSV · DOCX · PDF
   └── storage: private local disk or private Supabase Storage bucket
        │
        ▼
SQLite (local/tests) or Supabase Postgres + pgvector (production) — 8 tables with RLS
```

Full detail, diagrams and trade-offs: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### Repository layout

```
.
├── .env.example              # every variable, documented
├── render.yaml               # Render blueprint for the backend
├── docs/                     # ARCHITECTURE.md · DEPLOYMENT.md
├── supabase/migrations/      # Postgres schema + pgvector + RLS + storage policies
├── backend/                  # FastAPI app, AI providers, pipeline, tests
└── frontend/                 # Next.js app (landing, auth, dashboard, live, library, details)
```

---

## Quick start (local)

### Prerequisites

- Python 3.11+ (tested on 3.12)
- Node.js 20+ (tested on 24)
- ffmpeg on `PATH` (decodes audio for speech models)

### 1. Backend

```bash
# from the repository root
python -m venv .venv
# Windows:  .venv\Scripts\activate      macOS/Linux:  source .venv/bin/activate
pip install -r backend/requirements.txt -r backend/requirements-dev.txt

# Local speech models (faster-whisper). First run downloads the selected Whisper model.
pip install faster-whisper
# Optional local embeddings:
pip install sentence-transformers
# Optional diarization (needs a Hugging Face token and accepted model terms):
# pip install pyannote.audio

cp .env.example .env        # edit values (see below)
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### Summary settings

With no model credentials, Audix selects up to seven timestamped quotes in the original
language, using sentence similarity and cues for decisions, deadlines and follow-ups.
Open **Summary** and select a timestamp to play the corresponding audio. The first two
top-ranked quotes form the overview. This works without a separate model server or API key.
English keywords from the selected meeting template also affect the ranking. Other languages still use similarity and coverage.

For structured reports, decisions and automatic action items, configure an OpenAI-compatible
service in the private backend environment. Transcript text, speaker names and timestamps
are sent to that provider and usage may incur charges. Keep keys out of the frontend.

```dotenv
SUMMARY_MODE=auto
LLM_PROVIDER=openai
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
LLM_API_KEY=
```

Fill in the key locally. A blank `LLM_API_KEY` disables inheritance. Omit that line if an
existing `OPENAI_API_KEY` should serve the same endpoint. A different provider needs its own
key. Set `SUMMARY_MODE=extractive` to select quotes even when a provider is configured.
To keep other AI features local, also use `LLM_PROVIDER=none`, `EMBEDDING_PROVIDER=none`
and `WHISPER_PROVIDER=faster_whisper`. Storage and authentication have separate settings.

**Upgrading from the previous local model server**. Remove the old `OLLAMA_SUMMARY_*`
lines and choose one of the two modes above. The retired mode maps to local highlights
for privacy. The server reads the repository `.env` and then `backend/.env`, with process
variables taking priority. Restart after changing settings. Check `ai.summary_mode` on
`/api/health` for the selected route, either `provider` or `extractive`. This shows
configuration only and makes no paid request.

Long meetings are processed in overlapping sections and combined in batches of complete
reports. If analysis fails or a claim fails a check, new recordings receive local highlights.
A failed provider refresh preserves the previous report. **Regenerate summary** updates notes
without replacing existing tasks. Review tasks after edits because a renamed item may appear
as a new task. General translation, chat, embeddings and proofreading use separate settings.

API docs: http://127.0.0.1:8000/docs · health: http://127.0.0.1:8000/api/health

### 2. Frontend

```bash
cd frontend
npm install
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev                        # http://localhost:3000
```

Create an account at `/signup`, then use **Start live recording** or **Upload audio**.

### 3. Tests

```bash
cd backend
../.venv/Scripts/python -m pytest        # Windows
# ../.venv/bin/python -m pytest          # macOS/Linux
```

The backend tests cover auth, sign-in throttling, ownership isolation, uploads, the full pipeline,
fallbacks, RAG chat, exports, transcript/speaker/action-item editing, live WebSocket streaming,
library tag pagination, restart recovery, the rate limiter and word error rate scoring. They use fake
AI providers, so they need no network and no model downloads.

Run the browser checks from the repository root with the following commands.

```bash
cd frontend
npm ci
npm run typecheck
npm run build
npx playwright install chromium
npm run test:browser
```

Playwright starts a production server on port 3100 and checks the public pages, recorder layout,
dialog focus and accessibility at phone and desktop widths. The recorder test supplies mock
account and health responses. Set `CHROMIUM_PATH` to use an installed Chromium binary.

---

## Configuration

All settings live in environment variables (see [`.env.example`](.env.example)).

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite file in `backend/data/` | Use `postgresql+psycopg://…` for Supabase Postgres |
| `JWT_SECRET` | random per process in development | Set a strong random value of at least 32 bytes outside development and test. Configure a stable value to keep sessions across restarts or share them between workers. |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | CORS origin |
| `STORAGE_BACKEND` | `local` | `local` or `supabase` |
| `UPLOAD_DIR` | `backend/data/uploads` | Local audio folder |
| `MAX_UPLOAD_MB` | `200` | Upload size limit |
| `RATE_LIMIT_PER_MINUTE` | `120` | API/WS rate limit per client |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `20` | Sign-in and sign-up attempts per client IP |
| `WHISPER_PROVIDER` | `faster_whisper` | `faster_whisper` or `openai` (Whisper API) |
| `WHISPER_MODEL` | `small` | Multilingual uploads |
| `WHISPER_LIVE_MODEL` | `base` | Multilingual microphone windows |
| `WHISPER_LIVE_WINDOW_SECONDS` | 4 | Window duration from 2 to 12 seconds |
| `WHISPER_LANGUAGE` | empty | Detect language when the user selects auto |
| `WHISPER_VOCABULARY` | empty | Shared public terms, comma separated |
| `WHISPER_RETRY_UNCERTAIN` | false | Retry up to four short low-confidence spans locally |
| `AUDIO_ADAPTIVE` | false | Skip dynamic leveling on loud inputs |
| `WHISPER_DEVICE` | `auto` | `auto` (CUDA when usable, else CPU), `cpu` or `cuda`. Set `cuda` on a GPU host |
| `WHISPER_COMPUTE_TYPE` | `int8` | CPU precision. On CUDA, `int8` becomes `float16`; use `float16` or `int8_float16` on a GPU |
| `WHISPER_BEAM_SIZE` / `WHISPER_LIVE_BEAM_SIZE` | `5` / `1` | Beam search for uploaded files (accuracy) and greedy decoding for live windows (speed) |
| `WHISPER_CONDITION_ON_PREVIOUS_TEXT` | `true` | Carry context across segments of uploaded files for steadier wording |
| `WHISPER_CPU_THREADS` | `0` | CPU threads for faster-whisper (`0` = library default) |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | — | LLM, Whisper API and OpenAI embeddings (any OpenAI-compatible endpoint) |
| `LLM_PROVIDER` / `LLM_MODEL` | `openai` / `gpt-4o-mini` | Summary, action items, chat, translation |
| `EMBEDDING_PROVIDER` | `auto` | `auto` → OpenAI if key, else sentence-transformers if installed, else keyword fallback |
| `EMBEDDING_DIMENSIONS` | `1536` | Match the pgvector column when using Postgres |
| `DIARIZATION_PROVIDER` | `pyannote` | `none` = single-speaker fallback |
| `HUGGINGFACE_TOKEN` | — | Pyannote model access |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_STORAGE_BUCKET` | — | Supabase storage + auth |
| `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_WS_URL` | `http://localhost:8000` | Frontend → backend |
| `NEXT_PUBLIC_SITE_URL` | `http://localhost:3000` | Public frontend URL for link previews |

Secrets are never hard-coded and `.env` files are git-ignored.

### Start the accuracy profile

With the backend and AI requirements installed, stop the old backend and run the following
from the project root on Windows.

```powershell
py backend/scripts/start_accuracy.py
```

This process uses multilingual Turbo int8 for uploads, eight-second live windows with
multilingual base and the summary configuration above. It keeps your existing language
model, embedding, storage and authentication settings. Run with `--check` to inspect settings without downloading models.
See [measurements and limitations](docs/RETEST.md) before using it on a slow CPU.

### Measuring accuracy

Speech accuracy is measured, not guessed. `backend/scripts/eval_wer.py` scores any folder of audio
clips with matching `.txt` reference transcripts by word error rate (WER):

```bash
cd backend
python scripts/eval_wer.py --data-dir path/to/clips --models settings --mode both
```

The defaults support multilingual uploads and live transcription. When upgrading, update
existing environment overrides and apply migrations through `0004_transcript_quality.sql`.
See [accuracy and upgrade notes](docs/ACCURACY.md) for evaluation instructions.

Compare [Turbo and small on 18 clips](docs/TURBO.md) or try the [optional Turbo profile](docs/ACCURACY.md#turbo-for-local-uploads).

Historical English measurements with the previous scorer follow.

- Earlier test set (1 JFK clip + 5 TTS clips, each also mixed with background noise): clean speech
  near 0% WER; noisy speech `small.en` **6.9%** vs `base` **10.8%**.
- Earlier English benchmark (3 TTS clips clean + noisy, 152 words): `small.en` and
  `distil-large-v3` both **2.6%** WER (same two number-formatting substitutions).
- On a 13.3 s real meeting clip both models returned the same words: `distil-large-v3` took 17.4 s
  and `small.en` 3.8 s on CPU (beam 5, `int8`).
- Live windows with `base.en`: keeps up at ~2.85× real time on CPU.

Method, model roles and next steps: [`docs/ACCURACY.md`](docs/ACCURACY.md).

---

## Using Supabase (production database and storage)

1. Run `supabase/migrations/0001_init.sql` through `0004_transcript_quality.sql` in order in the Supabase SQL
   Editor (or `supabase db push`). This creates all tables, indexes, the pgvector column + HNSW
   index, the `match_transcript_segments` function, RLS policies, and the private `recordings`
   bucket with storage policies.
2. Install Postgres drivers: `pip install -r backend/requirements-supabase.txt`.
3. Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `STORAGE_BACKEND=supabase`
   and optionally `SUPABASE_JWT_SECRET` to accept Supabase Auth tokens.
4. Tables are created by the SQL migrations; on SQLite the backend creates them automatically.

Full deployment steps for Vercel + Render + Supabase: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).
A ready `render.yaml` and `backend/Dockerfile` (ffmpeg + Whisper pre-download with
`INSTALL_AI=1`) are included.

---

## How the core flows work

### Live recording

1. The browser opens the microphone and an AudioWorklet streams 16 kHz PCM16 frames over
   `/api/ws/transcribe?token=…`.
2. The server buffers frames, runs Whisper on overlapping 4 s windows (1.2 s overlap by default) in a worker
   thread, shifts timestamps to stream time and drops segments inside already-shown audio.
3. An energy gate and optional Silero voice detector skip silent windows. Pause suspends capture; the UI shows a clear recording
   banner and asks for participant consent.
4. Meanwhile MediaRecorder records the session. On stop the blob is uploaded and the recording page
   runs the full pipeline (diarization, summary, action items, embeddings) in the background.

### Uploaded audio pipeline

`upload → queued → processing → completed | failed`

Speech recognition (auto language) → speaker diarization → store speakers & segments → embeddings →
optional LLM translation → LLM summary + action-item extraction (strict JSON validated with
Pydantic) → status completed. Warnings about unavailable models are shown without hiding
the transcript. Failures store a readable error and can be retried from the UI.

### Action-item honesty rules

The analysis prompt requires `assigned_to` and `deadline` to be `null` unless a person or date is
explicitly stated in the transcript. Placeholder values such as "not mentioned" or "N/A" are cleaned
to `null` before saving. Every item keeps the transcript timestamp where it was mentioned.

### AI chat (RAG)

Each question retrieves the most relevant transcript segments for that recording (vector cosine
similarity when embeddings exist, otherwise keyword scoring; questions about "Speaker N" search only
that speaker's segments). The answer must come from those excerpts and cites `[MM:SS]` timestamps
that seek the audio player when clicked. Without an LLM key the endpoint returns the retrieved
excerpts and says the AI model is not configured. Chat history is stored per recording.

---

## API summary

All routes are under `/api` and require `Authorization: Bearer <token>` unless noted.

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register`, `/auth/login` | Create account / sign in (public) |
| GET | `/auth/me` | Current user |
| GET | `/auth/export` | Download every record of the account (JSON) |
| DELETE | `/auth/account` | Delete account, recordings and audio |
| GET | `/health` | Status + AI provider info (public) |
| GET | `/stats` | Dashboard statistics and recent insights |
| GET/POST | `/folders` · DELETE `/folders/{id}` | Folder management |
| GET | `/recordings` | Search/filter/sort library (`q`, `date_from`, `date_to`, `min_duration`, `max_duration`, `folder_id`, `tag`, `status`, `sort`) |
| POST | `/recordings` | Upload audio (multipart: `file`, `title`, `language`, `target_language`, `folder_id`) |
| GET/PATCH/DELETE | `/recordings/{id}` | Details / rename, folder, tags, target language / delete |
| POST | `/recordings/{id}/process` | Re-run the pipeline |
| GET | `/recordings/{id}/audio` | Stream/download private audio (header or `?token=`, `?download=true`) |
| GET/POST | `/recordings/{id}/segments` | List / add transcript segments |
| PATCH/DELETE | `/segments/{id}` | Edit text, translation, speaker, times / delete |
| POST | `/recordings/{id}/speakers` · PATCH/DELETE `/speakers/{id}` | Speaker management |
| POST | `/recordings/{id}/translate` | Translate transcript with the LLM |
| GET/POST | `/recordings/{id}/action-items` · PATCH/DELETE `/action-items/{id}` | Task management |
| GET | `/recordings/{id}/summary` | Meeting summary |
| POST/GET/DELETE | `/recordings/{id}/chat` | Ask a question / history / clear |
| GET | `/recordings/{id}/export?format=txt\|pdf\|docx\|srt\|json\|csv` | Export (optional `&translated=true`) |
| WS | `/ws/transcribe?token=…` | Live transcription |

---

## Privacy, consent and known limitations

- Audio is private by default. Recordings are served only through authenticated endpoints; VoxAI
  never makes them publicly accessible.
- The audio player, event stream and live WebSocket use credentials in URLs. Use HTTPS and
  WSS, and exclude query strings from proxy logs and monitoring. Uvicorn request logs omit queries.
- Live recovery audio is stored in this browser by account. Earlier unscoped backups have no
  recorded owner and stay in browser storage until site data is cleared. Clearing site data
  removes all unsaved backups on that browser profile.
- The dashboard exports account data as JSON. Download audio separately from each recording.
  If storage fails partway through account deletion, some audio may already be gone. Retry
  deletion to remove the remaining files and account records.
- The public page `/privacy` explains what is stored, who processes it and the controls you have.
- The live screen clearly states when recording is active and asks users to get consent from every
  participant. The browser also warns before leaving an active session.
- Speaker diarization labels anonymous clusters only (Speaker 1, Speaker 2…). It does not identify
  real people.
- Language detection and code-switching are not perfect — every transcript segment, translation and
  speaker assignment can be edited in the UI.
- Diarization needs pyannote.audio + a Hugging Face token. Without them VoxAI uses a single-speaker
  fallback and tells you in the recording.
- Structured reports, task extraction, translation and generative chat use an OpenAI-compatible
  provider. Without one, summaries and chat show transcript excerpts.
- Live text is generated from overlapping windows and may refine wording; the saved recording is
  processed again in full when you stop.
- The built-in rate limiter is in-memory (single instance) and removes stale client keys. Use Redis
  for multi-instance deployments.
- Recordings left queued or processing by a server restart are requeued automatically when the backend
  starts.

---

## License

See [LICENSE](LICENSE).
