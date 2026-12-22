-- =============================================================================
-- VoxAI — initial schema for Supabase Postgres
-- Run in Supabase Dashboard -> SQL Editor, or: supabase db push
--
-- Notes:
-- * IDs are application-generated UUID strings (varchar(36)) so the same schema
--   works with SQLite in local development and Postgres in production.
-- * Users created by Supabase Auth share the same id as auth.users.id.
-- * transcript_segments.embedding is a pgvector column (1536 dims by default,
--   matching OPENAI text-embedding-3-small). If you use sentence-transformers
--   (384 dims) change the dimension here AND set EMBEDDING_DIMENSIONS=384.
-- =============================================================================

create extension if not exists "vector";
create extension if not exists "pgcrypto";

-- ---------------------------------------------------------------------------
-- users (profile table linked to auth.users)
-- ---------------------------------------------------------------------------
create table if not exists public.users (
  id varchar(36) primary key,
  email varchar(320) not null unique,
  full_name varchar(200) not null default '',
  password_hash varchar(255),
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- folders
-- ---------------------------------------------------------------------------
create table if not exists public.folders (
  id varchar(36) primary key,
  user_id varchar(36) not null references public.users(id) on delete cascade,
  name varchar(120) not null,
  created_at timestamptz not null default now(),
  unique (user_id, name)
);
create index if not exists ix_folders_user on public.folders(user_id);

-- ---------------------------------------------------------------------------
-- recordings
-- ---------------------------------------------------------------------------
create table if not exists public.recordings (
  id varchar(36) primary key,
  user_id varchar(36) not null references public.users(id) on delete cascade,
  title varchar(300) not null default 'Untitled recording',
  audio_url varchar(500) not null default '',
  original_filename varchar(300),
  mime_type varchar(120),
  size_bytes integer not null default 0,
  duration double precision not null default 0,
  language varchar(16),
  target_language varchar(48),
  status varchar(24) not null default 'queued',
  error text,
  progress integer not null default 0,
  category varchar(80),
  folder_id varchar(36) references public.folders(id) on delete set null,
  tags jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_recordings_user_created on public.recordings(user_id, created_at desc);
create index if not exists ix_recordings_user_status on public.recordings(user_id, status);
create index if not exists ix_recordings_folder on public.recordings(folder_id);

-- ---------------------------------------------------------------------------
-- speakers
-- ---------------------------------------------------------------------------
create table if not exists public.speakers (
  id varchar(36) primary key,
  recording_id varchar(36) not null references public.recordings(id) on delete cascade,
  speaker_label varchar(60) not null,
  display_name varchar(120),
  created_at timestamptz not null default now(),
  unique (recording_id, speaker_label)
);
create index if not exists ix_speakers_recording on public.speakers(recording_id);

-- ---------------------------------------------------------------------------
-- transcript_segments
-- ---------------------------------------------------------------------------
create table if not exists public.transcript_segments (
  id varchar(36) primary key,
  recording_id varchar(36) not null references public.recordings(id) on delete cascade,
  speaker_id varchar(36) references public.speakers(id) on delete set null,
  segment_index integer not null default 0,
  start_time double precision not null default 0,
  end_time double precision not null default 0,
  original_text text not null default '',
  translated_text text,
  language varchar(16),
  embedding vector(1536)
);
create index if not exists ix_segments_recording_start on public.transcript_segments(recording_id, start_time);
create index if not exists ix_segments_speaker on public.transcript_segments(speaker_id);
-- HNSW index for cosine similarity search (pgvector >= 0.5)
create index if not exists ix_segments_embedding_cosine
  on public.transcript_segments using hnsw (embedding vector_cosine_ops);

-- ---------------------------------------------------------------------------
-- meeting_summaries
-- ---------------------------------------------------------------------------
create table if not exists public.meeting_summaries (
  id varchar(36) primary key,
  recording_id varchar(36) not null unique references public.recordings(id) on delete cascade,
  short_summary text not null default '',
  detailed_summary text not null default '',
  topics jsonb not null default '[]'::jsonb,
  decisions jsonb not null default '[]'::jsonb,
  key_points jsonb not null default '[]'::jsonb,
  problems jsonb not null default '[]'::jsonb,
  open_questions jsonb not null default '[]'::jsonb,
  announcements jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- action_items
-- ---------------------------------------------------------------------------
create table if not exists public.action_items (
  id varchar(36) primary key,
  recording_id varchar(36) not null references public.recordings(id) on delete cascade,
  title varchar(300) not null,
  description text not null default '',
  assigned_to varchar(200),
  deadline varchar(120),
  priority varchar(16) not null default 'medium',
  status varchar(16) not null default 'pending',
  source_timestamp double precision,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_action_items_recording_status on public.action_items(recording_id, status);

-- ---------------------------------------------------------------------------
-- conversation_messages
-- ---------------------------------------------------------------------------
create table if not exists public.conversation_messages (
  id varchar(36) primary key,
  recording_id varchar(36) not null references public.recordings(id) on delete cascade,
  role varchar(16) not null,
  content text not null,
  citations jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists ix_messages_recording_created on public.conversation_messages(recording_id, created_at);

-- ---------------------------------------------------------------------------
-- updated_at trigger
-- ---------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists trg_recordings_updated_at on public.recordings;
create trigger trg_recordings_updated_at
  before update on public.recordings
  for each row execute function public.set_updated_at();

drop trigger if exists trg_action_items_updated_at on public.action_items;
create trigger trg_action_items_updated_at
  before update on public.action_items
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- Vector search function (used for larger libraries)
-- ---------------------------------------------------------------------------
create or replace function public.match_transcript_segments(
  p_recording_id varchar,
  p_query_embedding vector(1536),
  p_match_count integer default 6
)
returns table (
  id varchar,
  recording_id varchar,
  speaker_id varchar,
  start_time double precision,
  end_time double precision,
  original_text text,
  translated_text text,
  similarity double precision
)
language sql
stable
security invoker
as $$
  select
    ts.id,
    ts.recording_id,
    ts.speaker_id,
    ts.start_time,
    ts.end_time,
    ts.original_text,
    ts.translated_text,
    1 - (ts.embedding <=> p_query_embedding) as similarity
  from public.transcript_segments ts
  join public.recordings r on r.id = ts.recording_id
  where ts.recording_id = p_recording_id
    and r.user_id = auth.uid()::text
    and ts.embedding is not null
  order by ts.embedding <=> p_query_embedding
  limit p_match_count;
$$;

grant execute on function public.match_transcript_segments(varchar, vector, integer) to authenticated;
