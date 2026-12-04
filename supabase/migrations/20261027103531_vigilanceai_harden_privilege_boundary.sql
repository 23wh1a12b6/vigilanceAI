create or replace function private.prevent_profile_role_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.role is distinct from old.role then
    raise exception 'Profile roles are managed by trusted database operators only';
  end if;
  return new;
end;
$$;
revoke all on function private.prevent_profile_role_change() from public, anon, authenticated;
drop trigger if exists profiles_prevent_role_change on public.profiles;
create trigger profiles_prevent_role_change
before update of role on public.profiles
for each row execute function private.prevent_profile_role_change();

create or replace function private.write_audit_log()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  target_id uuid;
  target_user_id uuid;
begin
  if tg_op = 'DELETE' then target_id := old.id; else target_id := new.id; end if;
  if tg_table_name = 'profiles' then
    if tg_op = 'DELETE' then target_user_id := old.id; else target_user_id := new.id; end if;
    insert into public.audit_logs (actor_id, action, entity_type, entity_id)
    values ((select auth.uid()), lower(tg_op), tg_table_name, target_id);
  else
    insert into public.audit_logs (actor_id, action, entity_type, entity_id)
    values ((select auth.uid()), lower(tg_op), tg_table_name, target_id);
  end if;
  if tg_op = 'DELETE' then return old; else return new; end if;
end;
$$;
revoke all on function private.write_audit_log() from public, anon, authenticated;
drop trigger if exists audit_profiles on public.profiles;
create trigger audit_profiles after insert or update or delete on public.profiles for each row execute function private.write_audit_log();

grant select, insert, update, delete on public.alerts, public.incidents, public.detection_events to authenticated;
drop policy if exists audit_logs_select_admin on public.audit_logs;
create policy audit_logs_select_admin on public.audit_logs for select to authenticated using ((select private.current_role()) = 'administrator');
