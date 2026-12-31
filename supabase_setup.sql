-- Run once in Supabase > SQL Editor.
create table if not exists public.users (
  username text primary key,
  salt text not null,
  password_hash text not null,
  zip text not null,
  prefs jsonb not null default '{}'::jsonb
);
create table if not exists public.sessions (
  token_hash text primary key,
  username text not null references public.users(username) on delete cascade,
  expires_at bigint not null
);
-- Row level security with no policies: only your server-side secret key can read these.
alter table public.users enable row level security;
alter table public.sessions enable row level security;
