-- Populærtitel: the user's own short name for a followed case, shown in the sidebar instead of the
-- procedure number. It is personal (one per user and case), at most 22 characters so the sidebar
-- does not wrap, and asked for when the user adds a case. A request that waits for the daily
-- collection keeps the name until it becomes a watch. The official title is unchanged.

alter table public.monitor_watches add column label text
  constraint watch_label check (label is null or (char_length(label) between 1 and 22
    and label = btrim(label) and label !~ '[[:cntrl:]]'));
alter table public.monitor_case_requests add column label text
  constraint request_label check (label is null or (char_length(label) between 1 and 22
    and label = btrim(label) and label !~ '[[:cntrl:]]'));

-- Trimmed, inner whitespace collapsed, empty -> null; over 22 characters is refused, never cut.
create function monitor.case_label(p_label text) returns text
language plpgsql immutable set search_path='' as $$
declare v text := nullif(regexp_replace(btrim(coalesce(p_label,'')), '[[:space:]]+', ' ', 'g'), '');
begin
  if v is not null and (char_length(v) > 22 or v ~ '[[:cntrl:]]') then
    raise exception 'Populærtitlen må højst være 22 tegn' using errcode='22023';
  end if;
  return v;
end $$;
revoke all on function monitor.case_label(text) from public,anon,authenticated;

-- Same rules as monitor_follow_or_request(text) (20261201000100_production.sql), plus the name.
-- A given name replaces the user's earlier one; none keeps it. One function with a default rather
-- than an overload, so a call with only p_identifier (the web app before this change, the
-- acceptance test) still resolves to exactly one function.
drop function public.monitor_follow_or_request(text);
create function public.monitor_follow_or_request(p_identifier text, p_label text default null) returns text
language plpgsql security definer set search_path='' as $$
declare
  owner_id uuid:=auth.uid();
  parsed record;
  matched_case text;
  job record;
  v_label text;
begin
  if owner_id is null then raise exception 'Login påkrævet' using errcode='42501'; end if;
  v_label:=monitor.case_label(p_label);
  select * into parsed from monitor.normalize_identifier(p_identifier);
  if length(parsed.value)>64 then raise exception 'Ugyldigt sagsnummer' using errcode='22023'; end if;
  matched_case:=monitor.verified_case(parsed.value);
  perform pg_advisory_xact_lock(hashtextextended(owner_id::text,312));
  if matched_case is not null then
    insert into public.monitor_watches(user_id,case_id,label) values(owner_id,matched_case,v_label)
      on conflict(user_id,case_id) do update set active=true,
        label=coalesce(excluded.label,monitor_watches.label);
    insert into monitor.case_request_job(identifier,scheme,status,case_id)
      values(parsed.value,parsed.scheme,'ready',matched_case)
      on conflict(identifier) do nothing;
    insert into public.monitor_case_requests(user_id,identifier,scheme,status,case_id,label)
      values(owner_id,parsed.value,parsed.scheme,'ready',matched_case,v_label)
      on conflict(user_id,identifier) do update set status='ready',case_id=matched_case,updated_at=now(),
        label=coalesce(excluded.label,monitor_case_requests.label);
    return 'followed';
  end if;
  select * into job from public.monitor_case_requests where user_id=owner_id and identifier=parsed.value;
  if found and job.status<>'cancelled' then
    if v_label is not null then
      update public.monitor_case_requests set label=v_label
        where user_id=owner_id and identifier=parsed.value;
    end if;
    return job.status;
  end if;
  if (select count(*) from public.monitor_case_requests where user_id=owner_id
      and status in ('pending','identifying','collecting','failed','unidentified'))>=20 then
    raise exception 'Højst 20 åbne sagsanmodninger pr. bruger' using errcode='22023';
  end if;
  insert into monitor.case_request_job(identifier,scheme) values(parsed.value,parsed.scheme)
    on conflict(identifier) do update set
      status=case when case_request_job.status='cancelled' then 'pending' else case_request_job.status end,
      next_attempt=case when case_request_job.status='cancelled' then now() else case_request_job.next_attempt end,
      updated_at=now();
  select * into job from monitor.case_request_job where identifier=parsed.value;
  insert into public.monitor_case_requests(user_id,identifier,scheme,status,case_id,label)
    values(owner_id,parsed.value,parsed.scheme,job.status,job.case_id,v_label)
    on conflict(user_id,identifier) do update set status=excluded.status,case_id=excluded.case_id,
      created_at=now(),updated_at=now(),label=coalesce(excluded.label,monitor_case_requests.label);
  if job.status in ('ready','partial') then
    insert into public.monitor_watches(user_id,case_id,label) values(owner_id,job.case_id,v_label)
      on conflict(user_id,case_id) do update set active=true,
        label=coalesce(excluded.label,monitor_watches.label);
    return 'followed';
  end if;
  return job.status;
end $$;
revoke all on function public.monitor_follow_or_request(text,text) from public,anon,authenticated;
grant execute on function public.monitor_follow_or_request(text,text) to authenticated;

-- A request that becomes a watch brings its name along. An existing watch keeps its own name.
create or replace function monitor.complete_case_requests() returns trigger
language plpgsql security definer set search_path='' as $$
declare job record; verified text;
begin
  insert into monitor.case_activation(case_id,run_id)
    select distinct case_id,new.last_run from monitor.source_check
    where run_id=new.last_run and case_id is not null
    on conflict do nothing;
  insert into monitor.case_activation(case_id,run_id)
    select o.entity_key,new.last_run from monitor.source_observation o
    join monitor.legislative_case c on c.case_id=o.entity_key where o.kind='case'
    on conflict do nothing;
  for job in select * from monitor.case_request_job where status in ('pending','collecting') for update loop
    verified := monitor.verified_case(coalesce(job.case_id,job.identifier));
    if verified is null or (job.case_id is not null and verified<>job.case_id) then continue; end if;
    -- A queued case is complete only after a run that actually attempted to collect it.
    if job.status='collecting' and not exists(select from monitor.source_check
        where run_id=new.last_run and case_id=verified) then continue; end if;
    update monitor.case_request_job set case_id=verified,updated_at=now(),
      status=case when job.status='pending' or monitor.case_collected(verified,new.last_run)
                  then 'ready' else 'partial' end
      where identifier=job.identifier;
    perform monitor.sync_requests(job.identifier);
    insert into public.monitor_watches(user_id,case_id,label)
      select user_id,verified,label from public.monitor_case_requests
      where identifier=job.identifier and status in ('ready','partial')
      on conflict(user_id,case_id) do update set label=excluded.label
        where monitor_watches.label is null and excluded.label is not null;
  end loop;
  return new;
end $$;

-- Appended columns only: the views keep their existing columns and order.
create or replace view public.monitor_my_cases with (security_invoker=true) as
select c.*,w.active,w.languages,w.event_types,w.label
from public.monitor_watches w join public.monitor_cases c using(case_id);

create or replace view public.monitor_my_requests with (security_invoker=true) as
select r.identifier,r.scheme,r.status,r.case_id,r.created_at,r.updated_at,
  c.title as case_title,c.short_title as case_short_title,r.label
from public.monitor_case_requests r left join monitor.legislative_case c using(case_id);

-- Names the owner chose on 4 December 2026 for the cases already followed. Only watches without a
-- name of their own get one.
update public.monitor_watches w set label=v.label
from (values ('2025/0358(COD)','BusinessWallet'),
             ('2022/0155(COD)','CSA-forordningen'),
             ('2026/0013(COD)','Digital Networks Act'),
             ('2026/0286(COD)','Kids-act')) as v(case_id,label)
where w.case_id=v.case_id and w.label is null;
