# VoxAI — Deployment Guide

Target deployment: **Vercel** (Next.js frontend) + **Render** (FastAPI backend in Docker) +
**Supabase** (Postgres with pgvector, private Storage, optional Auth).

The app also works fully locally with SQLite and disk storage — see the README quick start.

---

## 1. Supabase (database + storage)

1. Create a project at supabase.com.
2. Open **SQL Editor** and run all migrations in order:
   - `supabase/migrations/0001_init.sql` — tables, indexes, pgvector column, HNSW index,
     `match_transcript_segments` function.
   - `supabase/migrations/0002_rls_and_storage.sql` — Row Level Security on every table, private
     `recordings` bucket and storage policies.
   - `supabase/migrations/0003_performance_indexes.sql` adds recording metadata and indexes.
   - `supabase/migrations/0004_transcript_quality.sql` adds nullable transcript quality fields.
     Apply outstanding migrations before deploying the updated API. Older recordings remain readable.
3. Copy the connection string: **Project Settings → Database → Connection string → URI**
   (use the session pooler URI, port 5432 or 6543). Change the scheme to `postgresql+psycopg://`.
4. Copy keys from **Project Settings → API**:
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY` (server only — never expose to the browser)
   - `SUPABASE_JWT_SECRET` (JWT Settings) if you want to accept Supabase Auth tokens
5. Verify the bucket `recordings` exists and is **private** (created by migration 0002).

Embedding dimension note: the vector column is `vector(1536)` (OpenAI `text-embedding-3-small`).
If you use local `sentence-transformers/all-MiniLM-L6-v2` (384 dims) via `EMBEDDING_PROVIDER=onnx` or
`sentence_transformers`, alter the column to `vector(384)`, rebuild the HNSW index, and set
`EMBEDDING_DIMENSIONS=384`.

## 2. Render (backend)

The repository contains `render.yaml` and `backend/Dockerfile`.

1. Push this repository to GitHub.
2. In Render: **New → Blueprint**, select the repo, apply the blueprint. It creates the
   `voxai-backend` web service from `backend/Dockerfile` with `INSTALL_AI=1` (ffmpeg +
   faster-whisper, Whisper `small` upload model and `base` live model pre-downloaded into the image) and health check `/api/health`.
3. Fill the `sync:false` environment variables in the Render dashboard:

   | Variable | Value |
   |---|---|
   | `FRONTEND_ORIGIN` | your Vercel URL, e.g. `https://voxai.vercel.app` |
   | `DATABASE_URL` | `postgresql+psycopg://postgres.<ref>:<password>@<host>:5432/postgres` |
   | `SUPABASE_URL` | `https://<ref>.supabase.co` |
   | `SUPABASE_SERVICE_ROLE_KEY` | service role key (storage uploads) |
   | `SUPABASE_JWT_SECRET` | JWT secret (accept Supabase Auth tokens) |
   | `SUPABASE_ANON_KEY` | anon key |
   | `OPENAI_API_KEY` | fallback key for Whisper API / OpenAI LLM / OpenAI embeddings |
   | `LLM_API_KEY` / `LLM_BASE_URL` | optional dedicated key + base URL for OpenAI-compatible LLMs (OpenAI, Groq, Gemini, OpenRouter) |
   | `HUGGINGFACE_TOKEN` | for pyannote diarization (or set `DIARIZATION_PROVIDER=none`) |

   `JWT_SECRET` is generated automatically. Add `psycopg[binary]` + `pgvector` to the image by
   installing `requirements-supabase.txt` (the blueprint uses core + AI requirements; add
   `psycopg[binary]` and `pgvector` to `requirements-ai.txt` or your Dockerfile if you deploy on
   Supabase Postgres — or uncomment the install line in the Dockerfile).
4. Deploy and open `https://<service>.onrender.com/api/health` — it should return
   `{"status":"ok", "ai": {...}}`.

Notes:
- `DIARIZATION_PROVIDER=pyannote` requires accepting the model terms on Hugging Face for
  `pyannote/speaker-diarization-3.1` and a `HUGGINGFACE_TOKEN`. Without it the app falls back to
  single-speaker transcripts and says so in the UI.
- GPU host: Render's standard plans have no GPU. To run `large-v3`, deploy the same image on a
  CUDA 12 GPU host and set `WHISPER_MODEL=large-v3`, `WHISPER_DEVICE=cuda` and
  `WHISPER_COMPUTE_TYPE=float16` (or `int8_float16` on a 4 GB GPU). Resource needs and the full
  checklist are in [ACCURACY.md](ACCURACY.md#switching-to-large-v3-on-a-gpu-host).
- LLM settings accept any OpenAI-compatible endpoint via `LLM_BASE_URL` + `LLM_API_KEY` (or
  `OPENAI_BASE_URL` + `OPENAI_API_KEY`): e.g. `https://api.groq.com/openai/v1`, OpenRouter, Gemini,
  or `http://<ollama>:11434/v1`. Setting custom LLM endpoints will not break `EMBEDDING_PROVIDER=auto`;
  for zero-PyTorch local semantic search, set `EMBEDDING_PROVIDER=onnx`.
- long audio runs in background threads (2 workers per instance). Increase workers / move to a job
  queue for heavier load.

## 3. Vercel (frontend)

1. **Add New → Project**, import the repository, set **Root Directory** to `frontend`.
2. Framework preset: Next.js (auto-detected). Build: `npm run build`. Install: `npm install`.
3. Environment variables:
   - `NEXT_PUBLIC_API_URL=https://<your-render-service>.onrender.com`
   - `NEXT_PUBLIC_WS_URL=wss://<your-render-service>.onrender.com`
4. Deploy, then set Render's `FRONTEND_ORIGIN` to the Vercel production URL and redeploy the backend
   so CORS allows it.

Live recording needs microphone access, which browsers only allow on HTTPS (Vercel gives HTTPS by
default). Local development works on `http://localhost`.

## 4. Optional: Supabase Auth

The backend ships its own email/password auth (PBKDF2 + JWT) so the app works without extra setup.
To use Supabase Auth instead:

1. Enable the Email provider in Supabase Auth.
2. Sign up users through the Supabase JS client (or Dashboard) and send the Supabase access token as
   `Authorization: Bearer <token>` to the API.
3. Set `SUPABASE_JWT_SECRET` on the backend. Tokens with `aud=authenticated` are verified with that
   secret, and a matching `public.users` profile row is created on first request.

## 5. Post-deploy checklist

- [ ] `GET /api/health` returns 200 and shows the expected AI providers.
- [ ] Register + login work from the Vercel URL (CORS OK).
- [ ] Upload an audio file → status moves queued → processing → completed.
- [ ] Transcript, speakers, summary and action items appear; exports download.
- [ ] Live recording works over HTTPS in Chrome/Edge (microphone permission prompt, live text,
      stop → redirected to the recording page).
- [ ] Cross-user check: a second account cannot open the first account's recording (`404`).
- [ ] Recording audio is not reachable without a token.
- [ ] `.env` files are not committed.

## 6. Environment variable reference

See `.env.example` in the repository root for every variable with defaults and comments.
For a GPU host, switch Whisper to `large-v3`: set `WHISPER_MODEL=large-v3`, `WHISPER_DEVICE=cuda`
and `WHISPER_COMPUTE_TYPE=float16` (see [ACCURACY.md](ACCURACY.md#switching-to-large-v3-on-a-gpu-host)).

| Group | Variables |
|---|---|
| Core | `ENVIRONMENT`, `FRONTEND_ORIGIN`, `JWT_SECRET`, `ACCESS_TOKEN_EXPIRE_MINUTES` |
| Limits | `RATE_LIMIT_PER_MINUTE`, `AUTH_RATE_LIMIT_PER_MINUTE` |
| Database | `DATABASE_URL` |
| Storage | `STORAGE_BACKEND`, `UPLOAD_DIR`, `MAX_UPLOAD_MB` |
| Supabase | `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, `SUPABASE_STORAGE_BUCKET` |
| Speech | `WHISPER_PROVIDER`, `WHISPER_MODEL`, `WHISPER_LIVE_MODEL`, `WHISPER_LANGUAGE`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`, `WHISPER_BEAM_SIZE`, `WHISPER_LIVE_BEAM_SIZE`, `WHISPER_CONDITION_ON_PREVIOUS_TEXT`, `WHISPER_CPU_THREADS`, `TRANSCRIPTION_MODEL`, `WHISPER_LIVE_WINDOW_SECONDS`, `WHISPER_RETRY_UNCERTAIN`, `WHISPER_VOCABULARY` |
| LLM | `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TEMPERATURE` |
| Embeddings | `EMBEDDING_PROVIDER` (`auto` / `openai` / `onnx` / `sentence_transformers` / `none`), `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, `ONNX_EMBEDDING_MODEL`, `SENTENCE_TRANSFORMER_MODEL` |
| Diarization | `DIARIZATION_PROVIDER`, `HUGGINGFACE_TOKEN`, `PYANNOTE_MODEL`, `MAX_SPEAKERS`, `PARALLEL_DIARIZATION` |
| Processing | `AUDIO_ADAPTIVE`, `AUDIO_PREPROCESS`, `AUDIO_DENOISE`, `ENABLE_LLM_PROOFREAD`, `SYNC_PROCESSING` (tests only) |
| Frontend | `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_WS_URL`, `NEXT_PUBLIC_SITE_URL` |
