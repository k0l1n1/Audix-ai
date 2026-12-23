-- =============================================================================
-- VoxAI — Performance & productivity schema additions (idempotent)
-- =============================================================================

alter table public.recordings
  add column if not exists word_count integer,
  add column if not exists initial_prompt varchar(1000);

create index if not exists ix_recordings_tags_gin
  on public.recordings using gin (tags);

create index if not exists ix_segments_text_fts
  on public.transcript_segments using gin (to_tsvector('simple', coalesce(original_text, '')));
