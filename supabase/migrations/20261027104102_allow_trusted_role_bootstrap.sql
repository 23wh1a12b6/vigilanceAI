-- Allow trusted SQL operators to perform the documented initial administrator assignment.
-- Authenticated application sessions still cannot change profile roles.
create or replace function private.prevent_profile_role_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if (select auth.uid()) is not null and new.role is distinct from old.role then
    raise exception 'Profile roles are managed by trusted database operators only';
  end if;
  return new;
end;
$$;
revoke all on function private.prevent_profile_role_change() from public, anon, authenticated;
