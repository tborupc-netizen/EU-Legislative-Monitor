-- ONLY for a disposable test database, after tests/postgres/auth_fixture.sql and before the migrations.
-- Approximates a hosted Supabase project created with automatic Data API grants disabled and
-- automatic RLS enabled. The RLS trigger is stricter than the hosted setting: it enables RLS on
-- every new table in every non-system schema, also on temporary staging tables.
do $$ begin
  if not exists(select from pg_roles where rolname='service_role') then create role service_role nologin bypassrls; end if;
end $$;
grant usage on schema public to anon, authenticated, service_role;

-- No automatic grants on new objects in public for the Data API roles.
alter default privileges in schema public revoke all on tables from anon, authenticated, service_role;
alter default privileges in schema public revoke all on sequences from anon, authenticated, service_role;
alter default privileges in schema public revoke all on functions from anon, authenticated, service_role;

create schema simulation;
create function simulation.enable_rls() returns event_trigger
language plpgsql as $$
declare obj record;
begin
  for obj in select * from pg_event_trigger_ddl_commands()
             where object_type='table' and schema_name not in ('pg_catalog','information_schema','auth','simulation')
  loop
    execute format('alter table %s enable row level security', obj.object_identity);
  end loop;
end $$;
create event trigger simulated_automatic_rls on ddl_command_end
  when tag in ('CREATE TABLE','CREATE TABLE AS','SELECT INTO')
  execute function simulation.enable_rls();
