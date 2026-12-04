-- VigilanceAI foundation schema for the connected Supabase project.
-- Role changes are restricted to trusted database operators; the initial administrator
-- setup procedure is documented at the end of this migration.

create extension if not exists pgcrypto;
create schema if not exists private;
revoke all on schema private from public;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name text,
  department text,
  role text not null default 'viewer' check (role in ('administrator', 'security_officer', 'viewer')),
  avatar_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.cameras (
  id uuid primary key default gen_random_uuid(),
  camera_id text not null unique,
  name text not null,
  location text not null,
  source_type text not null check (source_type in ('browser', 'upload', 'rtsp', 'ip')),
  status text not null default 'demo' check (status in ('online', 'offline', 'demo')),
  last_seen_at timestamptz,
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.staff (
  id uuid primary key default gen_random_uuid(),
  staff_id text not null unique,
  full_name text not null,
  department text not null,
  role text not null,
  authorization_status text not null default 'pending' check (authorization_status in ('authorized', 'pending', 'revoked')),
  is_active boolean not null default true,
  profile_image_path text,
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.alerts (
  id uuid primary key default gen_random_uuid(),
  alert_id text not null unique,
  title text not null,
  category text not null,
  severity text not null check (severity in ('critical', 'high', 'medium', 'low')),
  status text not null default 'open' check (status in ('open', 'investigating', 'resolved')),
  camera_id uuid references public.cameras(id) on delete set null,
  location text not null,
  detected_at timestamptz not null default now(),
  acknowledged_by uuid references auth.users(id) on delete set null,
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.incidents (
  id uuid primary key default gen_random_uuid(),
  incident_id text not null unique,
  title text not null,
  category text not null,
  severity text not null check (severity in ('critical', 'high', 'medium', 'low')),
  status text not null default 'open' check (status in ('open', 'investigating', 'contained', 'closed')),
  assigned_to text,
  camera_id uuid references public.cameras(id) on delete set null,
  location text not null,
  opened_at timestamptz not null default now(),
  closed_at timestamptz,
  created_by uuid references auth.users(id) on delete set null,
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.incident_notes (
  id uuid primary key default gen_random_uuid(),
  incident_id uuid not null references public.incidents(id) on delete cascade,
  author_id uuid not null references auth.users(id) on delete restrict,
  body text not null check (length(trim(body)) between 1 and 10000),
  created_at timestamptz not null default now()
);

create table if not exists public.detection_events (
  id uuid primary key default gen_random_uuid(),
  camera_id uuid references public.cameras(id) on delete set null,
  category text not null,
  confidence numeric(5,4) check (confidence between 0 and 1),
  detected_at timestamptz not null default now(),
  source text not null default 'ai' check (source in ('ai', 'manual', 'demo')),
  is_demo boolean not null default false,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.restricted_zones (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  camera_id uuid references public.cameras(id) on delete cascade,
  description text,
  configuration jsonb not null default '{}'::jsonb,
  is_active boolean not null default true,
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (camera_id, name)
);

create table if not exists public.audit_logs (
  id uuid primary key default gen_random_uuid(),
  actor_id uuid references auth.users(id) on delete set null,
  action text not null,
  entity_type text not null,
  entity_id uuid,
  occurred_at timestamptz not null default now()
);

create table if not exists public.notification_preferences (
  user_id uuid primary key references auth.users(id) on delete cascade,
  critical_alerts boolean not null default true,
  incident_updates boolean not null default true,
  camera_health boolean not null default true,
  email_digest boolean not null default false,
  updated_at timestamptz not null default now()
);

create index if not exists cameras_status_idx on public.cameras(status);
create index if not exists cameras_location_idx on public.cameras(location);
create index if not exists staff_department_idx on public.staff(department);
create index if not exists staff_authorization_idx on public.staff(authorization_status);
create index if not exists alerts_detected_at_idx on public.alerts(detected_at desc);
create index if not exists alerts_status_severity_idx on public.alerts(status, severity);
create index if not exists incidents_status_opened_idx on public.incidents(status, opened_at desc);
create index if not exists incidents_assigned_to_idx on public.incidents(assigned_to);
create index if not exists incident_notes_incident_created_idx on public.incident_notes(incident_id, created_at desc);
create index if not exists detection_events_detected_at_idx on public.detection_events(detected_at desc);
create index if not exists detection_events_camera_detected_idx on public.detection_events(camera_id, detected_at desc);
create index if not exists restricted_zones_camera_idx on public.restricted_zones(camera_id);
create index if not exists audit_logs_occurred_at_idx on public.audit_logs(occurred_at desc);

create or replace function private.current_role()
returns text
language sql
stable
security definer
set search_path = ''
as $$
  select p.role from public.profiles as p where p.id = (select auth.uid())
$$;

revoke all on function private.current_role() from public, anon;
grant usage on schema private to authenticated;
grant execute on function private.current_role() to authenticated;

create or replace function private.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, full_name)
  values (new.id, nullif(new.raw_user_meta_data ->> 'full_name', ''))
  on conflict (id) do nothing;
  return new;
end;
$$;

revoke all on function private.handle_new_user() from public, anon, authenticated;
drop trigger if exists on_auth_user_created_vigilanceai on auth.users;
create trigger on_auth_user_created_vigilanceai
after insert on auth.users
for each row execute function private.handle_new_user();

create or replace function private.write_audit_log()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  target_id uuid;
begin
  if tg_op = 'DELETE' then target_id := old.id; else target_id := new.id; end if;
  insert into public.audit_logs (actor_id, action, entity_type, entity_id)
  values ((select auth.uid()), lower(tg_op), tg_table_name, target_id);
  if tg_op = 'DELETE' then return old; else return new; end if;
end;
$$;

revoke all on function private.write_audit_log() from public, anon, authenticated;
drop trigger if exists audit_cameras on public.cameras;
create trigger audit_cameras after insert or update or delete on public.cameras for each row execute function private.write_audit_log();
drop trigger if exists audit_staff on public.staff;
create trigger audit_staff after insert or update or delete on public.staff for each row execute function private.write_audit_log();
drop trigger if exists audit_incidents on public.incidents;
create trigger audit_incidents after insert or update or delete on public.incidents for each row execute function private.write_audit_log();
drop trigger if exists audit_alerts on public.alerts;
create trigger audit_alerts after insert or update or delete on public.alerts for each row execute function private.write_audit_log();
drop trigger if exists audit_restricted_zones on public.restricted_zones;
create trigger audit_restricted_zones after insert or update or delete on public.restricted_zones for each row execute function private.write_audit_log();

create or replace function private.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;
revoke all on function private.set_updated_at() from public, anon, authenticated;

create trigger profiles_set_updated_at before update on public.profiles for each row execute function private.set_updated_at();
create trigger cameras_set_updated_at before update on public.cameras for each row execute function private.set_updated_at();
create trigger staff_set_updated_at before update on public.staff for each row execute function private.set_updated_at();
create trigger alerts_set_updated_at before update on public.alerts for each row execute function private.set_updated_at();
create trigger incidents_set_updated_at before update on public.incidents for each row execute function private.set_updated_at();
create trigger restricted_zones_set_updated_at before update on public.restricted_zones for each row execute function private.set_updated_at();
create trigger notification_preferences_set_updated_at before update on public.notification_preferences for each row execute function private.set_updated_at();

alter table public.profiles enable row level security;
alter table public.cameras enable row level security;
alter table public.staff enable row level security;
alter table public.alerts enable row level security;
alter table public.incidents enable row level security;
alter table public.incident_notes enable row level security;
alter table public.detection_events enable row level security;
alter table public.restricted_zones enable row level security;
alter table public.audit_logs enable row level security;
alter table public.notification_preferences enable row level security;

-- Explicit privileges complement RLS and keep profile roles server-managed.
grant select, insert on public.profiles to authenticated;
revoke update on public.profiles from authenticated;
grant update (full_name, department, avatar_url) on public.profiles to authenticated;
grant select, insert, update, delete on public.cameras, public.staff, public.alerts, public.incidents, public.incident_notes, public.detection_events, public.restricted_zones to authenticated;
grant select on public.audit_logs to authenticated;
grant select, insert, update on public.notification_preferences to authenticated;

drop policy if exists profiles_select_scoped on public.profiles;
create policy profiles_select_scoped on public.profiles for select to authenticated
using (id = (select auth.uid()) or (select private.current_role()) = 'administrator');
drop policy if exists profiles_insert_self_viewer on public.profiles;
create policy profiles_insert_self_viewer on public.profiles for insert to authenticated
with check (id = (select auth.uid()) and role = 'viewer');
drop policy if exists profiles_update_self on public.profiles;
create policy profiles_update_self on public.profiles for update to authenticated
using (id = (select auth.uid())) with check (id = (select auth.uid()));

create policy cameras_select_authenticated on public.cameras for select to authenticated using (true);
create policy cameras_insert_admin on public.cameras for insert to authenticated with check ((select private.current_role()) = 'administrator');
create policy cameras_update_admin on public.cameras for update to authenticated using ((select private.current_role()) = 'administrator') with check ((select private.current_role()) = 'administrator');
create policy cameras_delete_admin on public.cameras for delete to authenticated using ((select private.current_role()) = 'administrator');

create policy staff_select_authorized_roles on public.staff for select to authenticated using ((select private.current_role()) in ('administrator', 'security_officer'));
create policy staff_insert_admin on public.staff for insert to authenticated with check ((select private.current_role()) = 'administrator');
create policy staff_update_admin on public.staff for update to authenticated using ((select private.current_role()) = 'administrator') with check ((select private.current_role()) = 'administrator');
create policy staff_delete_admin on public.staff for delete to authenticated using ((select private.current_role()) = 'administrator');

create policy alerts_select_authenticated on public.alerts for select to authenticated using (true);
create policy alerts_insert_response_roles on public.alerts for insert to authenticated with check ((select private.current_role()) in ('administrator', 'security_officer'));
create policy alerts_update_response_roles on public.alerts for update to authenticated using ((select private.current_role()) in ('administrator', 'security_officer')) with check ((select private.current_role()) in ('administrator', 'security_officer'));
create policy alerts_delete_admin on public.alerts for delete to authenticated using ((select private.current_role()) = 'administrator');

create policy incidents_select_authenticated on public.incidents for select to authenticated using (true);
create policy incidents_insert_response_roles on public.incidents for insert to authenticated with check ((select private.current_role()) in ('administrator', 'security_officer'));
create policy incidents_update_response_roles on public.incidents for update to authenticated using ((select private.current_role()) in ('administrator', 'security_officer')) with check ((select private.current_role()) in ('administrator', 'security_officer'));
create policy incidents_delete_admin on public.incidents for delete to authenticated using ((select private.current_role()) = 'administrator');

create policy incident_notes_select_response_roles on public.incident_notes for select to authenticated using ((select private.current_role()) in ('administrator', 'security_officer'));
create policy incident_notes_insert_response_roles on public.incident_notes for insert to authenticated with check (author_id = (select auth.uid()) and (select private.current_role()) in ('administrator', 'security_officer'));
create policy incident_notes_update_author_or_admin on public.incident_notes for update to authenticated using (author_id = (select auth.uid()) or (select private.current_role()) = 'administrator') with check (author_id = (select auth.uid()) or (select private.current_role()) = 'administrator');
create policy incident_notes_delete_admin on public.incident_notes for delete to authenticated using ((select private.current_role()) = 'administrator');

create policy detection_events_select_authenticated on public.detection_events for select to authenticated using (true);
create policy detection_events_insert_response_roles on public.detection_events for insert to authenticated with check ((select private.current_role()) in ('administrator', 'security_officer'));
create policy detection_events_update_admin on public.detection_events for update to authenticated using ((select private.current_role()) = 'administrator') with check ((select private.current_role()) = 'administrator');
create policy detection_events_delete_admin on public.detection_events for delete to authenticated using ((select private.current_role()) = 'administrator');

create policy restricted_zones_select_response_roles on public.restricted_zones for select to authenticated using ((select private.current_role()) in ('administrator', 'security_officer'));
create policy restricted_zones_insert_admin on public.restricted_zones for insert to authenticated with check ((select private.current_role()) = 'administrator');
create policy restricted_zones_update_admin on public.restricted_zones for update to authenticated using ((select private.current_role()) = 'administrator') with check ((select private.current_role()) = 'administrator');
create policy restricted_zones_delete_admin on public.restricted_zones for delete to authenticated using ((select private.current_role()) = 'administrator');

create policy audit_logs_select_admin on public.audit_logs for select to authenticated using ((select private.current_role()) = 'administrator');

create policy notification_preferences_select_own on public.notification_preferences for select to authenticated using (user_id = (select auth.uid()));
create policy notification_preferences_insert_own on public.notification_preferences for insert to authenticated with check (user_id = (select auth.uid()));
create policy notification_preferences_update_own on public.notification_preferences for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('evidence', 'evidence', false, 104857600, array['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm']::text[])
on conflict (id) do update set public = false, file_size_limit = excluded.file_size_limit, allowed_mime_types = excluded.allowed_mime_types;

create policy evidence_read_response_roles on storage.objects for select to authenticated
using (bucket_id = 'evidence' and (select private.current_role()) in ('administrator', 'security_officer'));
create policy evidence_insert_response_roles on storage.objects for insert to authenticated
with check (bucket_id = 'evidence' and (select private.current_role()) in ('administrator', 'security_officer'));
create policy evidence_update_admin on storage.objects for update to authenticated
using (bucket_id = 'evidence' and (select private.current_role()) = 'administrator')
with check (bucket_id = 'evidence' and (select private.current_role()) = 'administrator');
create policy evidence_delete_admin on storage.objects for delete to authenticated
using (bucket_id = 'evidence' and (select private.current_role()) = 'administrator');

-- Safe initial administrator setup (one-time, trusted database operator only):
-- 1. Register the intended administrator through the application and confirm the email.
-- 2. Replace the placeholder below with that exact, verified email and run this statement
--    from the trusted SQL integration/connection. Never expose a service-role key in Vite.
-- update public.profiles as p set role = 'administrator'
-- from auth.users as u where p.id = u.id and lower(u.email) = lower('verified-admin@your-domain.example');
-- 3. Confirm the account in the application. Later role changes are server-managed only.
