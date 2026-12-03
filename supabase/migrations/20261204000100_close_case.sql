-- "Luk sag": a user stops following a case. When nobody else follows it, collection stops at once and
-- the next production run deletes the case's own data (scripts/backend/closing.py), in the same
-- transaction that publishes the checkpoint without it. Documents and meetings that another case uses
-- are kept. A follow before that run cancels the deletion.

create table monitor.case_closure (
  case_id text primary key check (case_id ~ '^[0-9]{4}/[0-9]{4}\([A-Z]{2,5}\)$'),
  status text not null default 'pending' check (status in ('pending','purged','cancelled')),
  requested_by uuid references auth.users(id) on delete set null,
  requested_at timestamptz not null default now(),
  finished_at timestamptz,
  detail jsonb not null default '{}',
  check ((status='pending')=(finished_at is null))
);
-- No reference to monitor.legislative_case: the record outlives the deleted case.
alter table monitor.case_closure enable row level security;
create policy read_closures on monitor.case_closure for select to authenticated using (true);
create policy collector_all on monitor.case_closure to monitor_collector using (true) with check (true);
revoke all on monitor.case_closure from public, anon, authenticated;
grant select (case_id, status, requested_at, finished_at) on monitor.case_closure to authenticated;
grant select, insert, update, delete on monitor.case_closure to monitor_collector;

create view public.monitor_case_closures with (security_invoker=true) as
select case_id, status, requested_at, finished_at from monitor.case_closure;
revoke all on public.monitor_case_closures from public, anon, authenticated;
grant select on public.monitor_case_closures to authenticated, monitor_collector;

-- The deletion removes the requests that resolved to the case, so the same identifier can be
-- requested again later.
grant delete on public.monitor_case_requests, public.monitor_watches to monitor_collector;

-- The user must type the case number; the database checks it again. Returns 'unfollowed' when others
-- still follow the case (only the user's own watch and requests go), else 'closing'.
create function public.monitor_close_case(p_case text, p_confirmation text) returns text
language plpgsql security definer set search_path='' as $$
declare owner_id uuid := auth.uid();
begin
  if owner_id is null then raise exception 'Login påkrævet' using errcode='42501'; end if;
  if p_case is null or p_confirmation is null or btrim(p_confirmation) <> p_case then
    raise exception 'Skriv sagsnummeret præcist for at bekræfte' using errcode='22023';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_case, 313));
  delete from public.monitor_watches where user_id=owner_id and case_id=p_case;
  if not found then raise exception 'Du følger ikke sagen' using errcode='22023'; end if;
  update public.monitor_case_requests set status='cancelled', updated_at=now()
    where user_id=owner_id and case_id=p_case and status<>'cancelled';
  if exists (select from public.monitor_watches where case_id=p_case)
     or exists (select from public.monitor_case_requests where case_id=p_case and status<>'cancelled') then
    return 'unfollowed';
  end if;
  update monitor.collection_config set active=false where case_id=p_case;
  insert into monitor.case_closure(case_id, requested_by) values (p_case, owner_id)
    on conflict (case_id) do update set status='pending', requested_by=excluded.requested_by,
      requested_at=now(), finished_at=null, detail='{}';
  return 'closing';
end $$;
revoke all on function public.monitor_close_case(text, text) from public, anon, authenticated;
grant execute on function public.monitor_close_case(text, text) to authenticated;

-- Storage for the storage overview: every table of the app (schemas monitor and public.monitor_*),
-- the whole database (schema_name null, table_name 'database'; Supabase's own schemas are only in
-- this total) and the latest durable checkpoint (schema_name 'checkpoint': 'raw' against the
-- collector's limit MAX_CHECKPOINT of 512 MiB, and 'compressed'). Sizes only; no contents.
create function public.monitor_storage_usage()
returns table(schema_name text, table_name text, bytes bigint)
language sql stable security definer set search_path='' as $$
  select n.nspname::text, c.relname::text, pg_catalog.pg_total_relation_size(c.oid)
  from pg_catalog.pg_class c join pg_catalog.pg_namespace n on n.oid=c.relnamespace
  where c.relkind in ('r','m','p')
    and (n.nspname='monitor' or (n.nspname='public' and c.relname like 'monitor\_%'))
  union all
  select null, 'database', pg_catalog.pg_database_size(pg_catalog.current_database())
  union all
  select 'checkpoint', x.name, x.bytes
  from (select byte_count, pg_catalog.octet_length(compressed)::bigint as packed
        from monitor.collector_checkpoint where compressed is not null
        order by sequence desc limit 1) latest
  cross join lateral (values ('raw', latest.byte_count), ('compressed', latest.packed)) as x(name, bytes)
$$;
revoke all on function public.monitor_storage_usage() from public, anon, authenticated;
grant execute on function public.monitor_storage_usage() to authenticated;
