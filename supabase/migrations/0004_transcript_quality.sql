ALTER TABLE public.transcript_segments
    ADD COLUMN IF NOT EXISTS raw_text text,
    ADD COLUMN IF NOT EXISTS confidence double precision,
    ADD COLUMN IF NOT EXISTS correction_source varchar(16);
