-- =============================================================================
-- VoxAI — Row Level Security and private storage policies
-- Every table is private to its owner. The backend talks to Postgres with the
-- service role (bypasses RLS) or as the signed-in Supabase user.
-- =============================================================================

alter table public.users enable row level security;
alter table public.folders enable row level security;
alter table public.recordings enable row level security;
alter table public.speakers enable row level security;
alter table public.transcript_segments enable row level security;
alter table public.meeting_summaries enable row level security;
alter table public.action_items enable row level security;
alter table public.conversation_messages enable row level security;

-- Helper: does the signed-in user own this recording?
create or replace function public.owns_recording(p_recording_id varchar)
returns boolean
language sql
stable
security invoker
as $$
  select exists (
    select 1 from public.recordings r
    where r.id = p_recording_id
      and r.user_id = auth.uid()::text
  );
$$;
grant execute on function public.owns_recording(varchar) to authenticated;

-- ---------------------------------------------------------------------------
-- users: a user can read, create and update only their own profile row
-- ---------------------------------------------------------------------------
drop policy if exists users_select_own on public.users;
create policy users_select_own on public.users
  for select to authenticated using (id = auth.uid()::text);

drop policy if exists users_insert_own on public.users;
create policy users_insert_own on public.users
  for insert to authenticated with check (id = auth.uid()::text);

drop policy if exists users_update_own on public.users;
create policy users_update_own on public.users
  for update to authenticated using (id = auth.uid()::text) with check (id = auth.uid()::text);

-- ---------------------------------------------------------------------------
-- folders
-- ---------------------------------------------------------------------------
drop policy if exists folders_all_own on public.folders;
create policy folders_all_own on public.folders
  for all to authenticated
  using (user_id = auth.uid()::text)
  with check (user_id = auth.uid()::text);

-- ---------------------------------------------------------------------------
-- recordings
-- ---------------------------------------------------------------------------
drop policy if exists recordings_select_own on public.recordings;
create policy recordings_select_own on public.recordings
  for select to authenticated using (user_id = auth.uid()::text);

drop policy if exists recordings_insert_own on public.recordings;
create policy recordings_insert_own on public.recordings
  for insert to authenticated with check (user_id = auth.uid()::text);

drop policy if exists recordings_update_own on public.recordings;
create policy recordings_update_own on public.recordings
  for update to authenticated using (user_id = auth.uid()::text) with check (user_id = auth.uid()::text);

drop policy if exists recordings_delete_own on public.recordings;
create policy recordings_delete_own on public.recordings
  for delete to authenticated using (user_id = auth.uid()::text);

-- ---------------------------------------------------------------------------
-- Child tables: access only through an owned recording
-- ---------------------------------------------------------------------------
drop policy if exists speakers_all_owned on public.speakers;
create policy speakers_all_owned on public.speakers
  for all to authenticated
  using (public.owns_recording(recording_id))
  with check (public.owns_recording(recording_id));

drop policy if exists segments_all_owned on public.transcript_segments;
create policy segments_all_owned on public.transcript_segments
  for all to authenticated
  using (public.owns_recording(recording_id))
  with check (public.owns_recording(recording_id));

drop policy if exists summaries_all_owned on public.meeting_summaries;
create policy summaries_all_owned on public.meeting_summaries
  for all to authenticated
  using (public.owns_recording(recording_id))
  with check (public.owns_recording(recording_id));

drop policy if exists action_items_all_owned on public.action_items;
create policy action_items_all_owned on public.action_items
  for all to authenticated
  using (public.owns_recording(recording_id))
  with check (public.owns_recording(recording_id));

drop policy if exists messages_all_owned on public.conversation_messages;
create policy messages_all_owned on public.conversation_messages
  for all to authenticated
  using (public.owns_recording(recording_id))
  with check (public.owns_recording(recording_id));

-- ---------------------------------------------------------------------------
-- Private storage bucket for audio
-- Recordings are never public. The backend uploads with the service role key
-- under the key format: <user_id>/<recording_id>/original.<ext>
-- ---------------------------------------------------------------------------
insert into storage.buckets (id, name, public)
values ('recordings', 'recordings', false)
on conflict (id) do nothing;

drop policy if exists "voxai recordings read own" on storage.objects;
create policy "voxai recordings read own" on storage.objects
  for select to authenticated
  using (bucket_id = 'recordings' and (storage.foldername(name))[1] = auth.uid()::text);

drop policy if exists "voxai recordings insert own" on storage.objects;
create policy "voxai recordings insert own" on storage.objects
  for insert to authenticated
  with check (bucket_id = 'recordings' and (storage.foldername(name))[1] = auth.uid()::text);

drop policy if exists "voxai recordings delete own" on storage.objects;
create policy "voxai recordings delete own" on storage.objects
  for delete to authenticated
  using (bucket_id = 'recordings' and (storage.foldername(name))[1] = auth.uid()::text);
