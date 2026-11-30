-- Phase 4: autonomous collection, case request queue, durable checkpoints and notifications.
-- Requires the earlier monitor migrations. User input remains data: no dynamic SQL uses it.

-- 1. One authoritative identifier parser. scripts/backend/identifiers.py mirrors it for the CLI
--    and the tests compare both parsers on the same table of inputs.
create function monitor.normalize_identifier(p_input text, out scheme text, out value text)
language plpgsql immutable parallel safe set search_path=pg_catalog as $$
declare
  t text := btrim(coalesce(p_input,''));
  m text[];
  types constant text := 'COD|CNS|APP|NLE|SYN|AVC|ACI|BUD|DEC|INI|INL|RSP|DEA|RPS|REG|IMM|COS|DCE|RSO|BUI|INS';
begin
  if length(t)=0 or length(t)>400 then raise exception 'Ugyldigt sagsnummer' using errcode='22023'; end if;
  if t ~* '^[a-z][a-z0-9+.-]*:' and t !~* '^(celex|com|kom|procedure):' then
    m := regexp_match(t,'^https://(eur-lex\.europa\.eu|law-tracker\.europa\.eu)(/[A-Za-z0-9/_.()-]*)(\?[A-Za-z0-9=&%:._()+-]*)?(#[A-Za-z0-9_-]*)?$','i');
    if m is null then raise exception 'Ugyldigt sagsnummer' using errcode='22023'; end if;
    if lower(m[1])='law-tracker.europa.eu' then
      m := regexp_match(m[2],'^/procedure/([0-9]{4})_([0-9]{1,4})/?$');
      if m is null then raise exception 'Ugyldigt sagsnummer' using errcode='22023'; end if;
      scheme := 'procedure_ref'; value := m[1]||'_'||(m[2]::integer)::text; return;
    end if;
    if m[2] ~* '^/procedure/[a-z]{2}/[0-9]{4}_[0-9]{1,4}/?$' then
      m := regexp_match(m[2],'([0-9]{4})_([0-9]{1,4})');
      scheme := 'procedure_ref'; value := m[1]||'_'||(m[2]::integer)::text; return;
    end if;
    if m[2] !~* '^/legal-content/[a-z]{2}/(txt|all|his|auto)/?$' or m[3] is null then
      raise exception 'Ugyldigt sagsnummer' using errcode='22023';
    end if;
    m := regexp_match(m[3],'[?&]uri=([^&]+)','i');
    if m is null then raise exception 'Ugyldigt sagsnummer' using errcode='22023'; end if;
    t := replace(replace(replace(upper(m[1]),'%3A',':'),'%28','('),'%29',')');
  end if;
  t := regexp_replace(upper(t),'[[:space:]]+',' ','g');
  if t ~ '^[0-9]{4}/[0-9]{1,4} ?\([A-Z]{2,5}\)$' then
    m := regexp_match(t,'^([0-9]{4})/([0-9]{1,4}) ?\(([A-Z]{2,5})\)$');
    scheme := 'procedure'; value := m[1]||'/'||lpad(m[2],4,'0')||'('||m[3]||')';
  elsif t ~ ('^('||types||')[ /-]?[0-9]{4}[ /-][0-9]{1,4}$') then
    m := regexp_match(t,'^([A-Z]{3})[ /-]?([0-9]{4})[ /-]([0-9]{1,4})$');
    scheme := 'procedure'; value := m[2]||'/'||lpad(m[3],4,'0')||'('||m[1]||')';
  elsif t ~ ('^[0-9]{4}[ /][0-9]{1,4}[ /]('||types||')$') then
    m := regexp_match(t,'^([0-9]{4})[ /]([0-9]{1,4})[ /]([A-Z]{3})$');
    scheme := 'procedure'; value := m[1]||'/'||lpad(m[2],4,'0')||'('||m[3]||')';
  elsif t ~ '^(PROCEDURE:)?[0-9]{4}_[0-9]{1,4}$' then
    m := regexp_match(t,'([0-9]{4})_([0-9]{1,4})$');
    scheme := 'procedure_ref'; value := m[1]||'_'||(m[2]::integer)::text;
  elsif t ~ '^(COM|KOM) ?\([0-9]{4}\) ?[0-9]{1,6}( (FINAL|ENDELIG|ENDELIGT))?$' then
    m := regexp_match(t,'^(?:COM|KOM) ?\(([0-9]{4})\) ?([0-9]{1,6})');
    scheme := 'COM'; value := 'COM '||(m[2]::integer)::text||'/'||m[1]||' FINAL';
  elsif t ~ '^(COM|KOM)[/:][0-9]{4}[/:][0-9]{1,6}([/:](FIN|FINAL))?$' then
    m := regexp_match(t,'^(?:COM|KOM)[/:]([0-9]{4})[/:]([0-9]{1,6})');
    scheme := 'COM'; value := 'COM '||(m[2]::integer)::text||'/'||m[1]||' FINAL';
  elsif t ~ '^COM [0-9]{1,6}/[0-9]{4} FINAL$' then
    m := regexp_match(t,'^COM ([0-9]{1,6})/([0-9]{4})');
    scheme := 'COM'; value := 'COM '||(m[1]::integer)::text||'/'||m[2]||' FINAL';
  elsif t ~ '^(CELEX: ?)?[0-9]{5}[A-Z]{1,2}[0-9]{4}(\([0-9]{1,2}\))?$' then
    scheme := 'CELEX'; value := regexp_replace(t,'^CELEX: ?','');
  else
    raise exception 'Ugyldigt sagsnummer' using errcode='22023';
  end if;
end $$;
revoke all on function monitor.normalize_identifier(text) from public,anon,authenticated;

-- 2. Case request queue. One global job per canonical identifier deduplicates users;
--    every identifier resolves to the canonical procedure, which deduplicates aliases.
create table monitor.case_request_job (
  identifier text primary key,
  scheme text not null check(scheme in ('procedure','procedure_ref','COM','CELEX')),
  status text not null default 'pending'
    check(status in ('pending','identifying','collecting','ready','partial','unidentified','failed','cancelled')),
  case_id text references monitor.legislative_case,
  attempts integer not null default 0 check(attempts>=0),
  user_retries integer not null default 0 check(user_retries>=0),
  next_attempt timestamptz not null default now(),
  last_error text check(length(last_error)<=500),
  detail jsonb not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check((status in ('collecting','ready','partial'))<=(case_id is not null))
);
create index job_queue on monitor.case_request_job(next_attempt) where status in ('pending','failed');

do $$
declare c text;
begin
  for c in select conname from pg_constraint
           where conrelid='public.monitor_case_requests'::regclass and contype='c' loop
    execute format('alter table public.monitor_case_requests drop constraint %I',c);
  end loop;
end $$;
alter table public.monitor_case_requests
  add column scheme text,
  add column updated_at timestamptz not null default now();
update public.monitor_case_requests set status='ready' where status='followed';
update public.monitor_case_requests set scheme=(monitor.normalize_identifier(identifier)).scheme;
insert into monitor.case_request_job(identifier,scheme,status,case_id)
  select identifier,min(scheme),
    case when bool_or(status='pending') or min(case_id) is null then 'pending' else 'ready' end,min(case_id)
  from public.monitor_case_requests group by identifier on conflict do nothing;
alter table public.monitor_case_requests
  alter column scheme set not null,
  add constraint request_status check(status in
    ('pending','identifying','collecting','ready','partial','unidentified','failed','cancelled')),
  add constraint request_case check((status in ('collecting','ready','partial'))<=(case_id is not null)),
  add constraint request_identifier check(length(identifier) between 1 and 64),
  add constraint request_job foreign key(identifier) references monitor.case_request_job(identifier);

-- Copy a job's state to every user who has not cancelled their request.
create function monitor.sync_requests(p_identifier text) returns void
language sql security definer set search_path='' as $$
  update public.monitor_case_requests r set status=j.status,case_id=j.case_id,updated_at=now()
  from monitor.case_request_job j
  where j.identifier=p_identifier and r.identifier=j.identifier and r.status<>'cancelled'
    and r.status not in ('ready','partial') and (r.status,r.case_id) is distinct from (j.status,j.case_id);
$$;
revoke all on function monitor.sync_requests(text) from public,anon,authenticated;

-- 3. Personal watches gain notification preferences and a per-user baseline.
alter table public.monitor_watches
  add column email boolean not null default true,
  add column notify_after bigint not null default 0,
  add column created_at timestamptz not null default now(),
  add column updated_at timestamptz not null default now(),
  add constraint watch_event_types check(event_types <@
    array['documents','versions','languages','access','meetings','agenda','relations']);
update public.monitor_watches set notify_after=coalesce((select max(source_row) from monitor.change_event),0);

-- Existing and reactivated watches never receive changes that precede them.
create function monitor.watch_baseline() returns trigger
language plpgsql security definer set search_path='' as $$
declare latest bigint := coalesce((select max(source_row) from monitor.change_event),0);
begin
  if tg_op='INSERT' then
    new.notify_after := latest;
  else
    new.notify_after := case when (new.active and not old.active) or (new.email and not old.email)
                             then latest else old.notify_after end;
    new.created_at := old.created_at;
  end if;
  new.updated_at := now();
  return new;
end $$;
revoke all on function monitor.watch_baseline() from public,anon,authenticated;
create trigger watch_baseline before insert or update on public.monitor_watches
  for each row execute function monitor.watch_baseline();

create table public.monitor_notification_settings (
  user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  email_enabled boolean not null default true,
  updated_at timestamptz not null default now()
);
alter table public.monitor_notification_settings enable row level security;
create policy own_settings on public.monitor_notification_settings to authenticated
  using(user_id=(select auth.uid())) with check(user_id=(select auth.uid()));
revoke all on public.monitor_notification_settings from public,anon,authenticated;
grant select,insert,update on public.monitor_notification_settings to authenticated;

-- 4. Follow a known case or queue a request. No external lookups happen in the database.
create or replace function public.monitor_follow_or_request(p_identifier text) returns text
language plpgsql security definer set search_path='' as $$
declare
  owner_id uuid:=auth.uid();
  parsed record;
  matched_case text;
  job record;
begin
  if owner_id is null then raise exception 'Login påkrævet' using errcode='42501'; end if;
  select * into parsed from monitor.normalize_identifier(p_identifier);
  if length(parsed.value)>64 then raise exception 'Ugyldigt sagsnummer' using errcode='22023'; end if;
  matched_case:=monitor.verified_case(parsed.value);
  perform pg_advisory_xact_lock(hashtextextended(owner_id::text,312));
  if matched_case is not null then
    insert into public.monitor_watches(user_id,case_id) values(owner_id,matched_case)
      on conflict(user_id,case_id) do update set active=true;
    insert into monitor.case_request_job(identifier,scheme,status,case_id)
      values(parsed.value,parsed.scheme,'ready',matched_case)
      on conflict(identifier) do nothing;
    insert into public.monitor_case_requests(user_id,identifier,scheme,status,case_id)
      values(owner_id,parsed.value,parsed.scheme,'ready',matched_case)
      on conflict(user_id,identifier) do update set status='ready',case_id=matched_case,updated_at=now();
    return 'followed';
  end if;
  select * into job from public.monitor_case_requests where user_id=owner_id and identifier=parsed.value;
  if found and job.status<>'cancelled' then return job.status; end if;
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
  insert into public.monitor_case_requests(user_id,identifier,scheme,status,case_id)
    values(owner_id,parsed.value,parsed.scheme,job.status,job.case_id)
    on conflict(user_id,identifier) do update set status=excluded.status,case_id=excluded.case_id,
      created_at=now(),updated_at=now();
  if job.status in ('ready','partial') then
    insert into public.monitor_watches(user_id,case_id) values(owner_id,job.case_id)
      on conflict(user_id,case_id) do update set active=true;
    return 'followed';
  end if;
  return job.status;
end $$;

-- Users can only withdraw their own request before processing starts. The shared job stops
-- only when nobody else is waiting for it.
create function public.monitor_cancel_request(p_identifier text) returns text
language plpgsql security definer set search_path='' as $$
declare owner_id uuid:=auth.uid(); n integer;
begin
  if owner_id is null then raise exception 'Login påkrævet' using errcode='42501'; end if;
  update public.monitor_case_requests set status='cancelled',updated_at=now()
    where user_id=owner_id and identifier=p_identifier and status in ('pending','failed','unidentified');
  get diagnostics n = row_count;
  if n=0 then raise exception 'Anmodningen kan ikke annulleres' using errcode='22023'; end if;
  update monitor.case_request_job j set status='cancelled',updated_at=now()
    where j.identifier=p_identifier and j.status in ('pending','failed','unidentified')
      and not exists(select from public.monitor_case_requests r
                     where r.identifier=j.identifier and r.status<>'cancelled');
  return 'cancelled';
end $$;

-- Controlled retry: only after a final outcome, at most ten user retries and one per hour.
create function public.monitor_retry_request(p_identifier text) returns text
language plpgsql security definer set search_path='' as $$
declare owner_id uuid:=auth.uid(); job record;
begin
  if owner_id is null then raise exception 'Login påkrævet' using errcode='42501'; end if;
  if not exists(select from public.monitor_case_requests where user_id=owner_id and identifier=p_identifier
                and status in ('failed','unidentified','cancelled')) then
    raise exception 'Anmodningen kan ikke genforsøges' using errcode='22023';
  end if;
  select * into job from monitor.case_request_job where identifier=p_identifier for update;
  if job.status in ('failed','unidentified','cancelled') then
    if job.user_retries>=10 or job.updated_at>now()-interval '1 hour' then
      raise exception 'Vent mindst en time mellem genforsøg' using errcode='22023';
    end if;
    update monitor.case_request_job set status='pending',next_attempt=now(),attempts=0,
      user_retries=user_retries+1,updated_at=now() where identifier=p_identifier;
  end if;
  update public.monitor_case_requests r set status=j.status,case_id=j.case_id,updated_at=now()
    from monitor.case_request_job j where r.user_id=owner_id and r.identifier=p_identifier and j.identifier=r.identifier;
  perform monitor.sync_requests(p_identifier);
  return (select status from monitor.case_request_job where identifier=p_identifier);
end $$;
revoke all on function public.monitor_cancel_request(text),public.monitor_retry_request(text) from public,anon,authenticated;
grant execute on function public.monitor_cancel_request(text),public.monitor_retry_request(text) to authenticated;

create view public.monitor_my_requests with (security_invoker=true) as
select r.identifier,r.scheme,r.status,r.case_id,r.created_at,r.updated_at,
  c.title as case_title,c.short_title as case_short_title
from public.monitor_case_requests r left join monitor.legislative_case c using(case_id);
revoke all on public.monitor_my_requests from public,anon,authenticated;
grant select on public.monitor_my_requests to authenticated;

-- 5. Baseline per case: changes from the run that first collected a case are history.
create table monitor.case_activation (
  case_id text primary key references monitor.legislative_case,
  run_id bigint not null references monitor.collection_run,
  activated_at timestamptz not null default now()
);

create function monitor.case_collected(p_case text,p_run bigint) returns boolean
language sql stable set search_path='' as $$
  select exists(select from monitor.source_check c where c.run_id=p_run and c.case_id=p_case
                and c.source='tracker' and c.status='parsed')
     and exists(select from monitor.source_check c where c.run_id=p_run and c.case_id=p_case
                and c.source='cellar' and c.status='parsed' and c.detail->>'query'='identity')
$$;

-- A successful publication resolves requests and records baselines in the same transaction.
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
    insert into public.monitor_watches(user_id,case_id)
      select distinct user_id,verified from public.monitor_case_requests
      where identifier=job.identifier and status in ('ready','partial')
      on conflict(user_id,case_id) do nothing;
  end loop;
  return new;
end $$;

-- 6. Durable collector history inside the same database as the published data.
create table monitor.collector_lineage (
  singleton boolean primary key default true check(singleton),
  lineage_id uuid not null,
  created_at timestamptz not null default now(),
  baseline_digest text not null,
  baseline_source text not null,
  baseline_last_run bigint not null
);
create table monitor.collector_checkpoint (
  sequence bigserial primary key,
  lineage_id uuid not null,
  digest text not null unique check(digest ~ '^[0-9a-f]{64}$'),
  last_run bigint not null references monitor.collection_run,
  byte_count bigint not null check(byte_count>0),
  compressed bytea,
  compressed_sha256 text,
  compression text not null default 'gzip' check(compression='gzip'),
  created_at timestamptz not null default now(),
  production_run bigint
);
create index checkpoint_latest on monitor.collector_checkpoint(sequence desc) where compressed is not null;

create table monitor.production_run (
  production_run_id bigserial primary key,
  started_at timestamptz not null default clock_timestamp(),
  finished_at timestamptz,
  local_day date not null,
  trigger text not null check(trigger in ('schedule','manual','test')),
  status text not null check(status in ('running','succeeded','partial','failed','skipped','interrupted')),
  collection_run bigint references monitor.collection_run,
  checkpoint_digest text,
  automation_run text check(automation_run ~ '^[0-9]{1,20}(-[0-9]{1,6})?$'),
  summary jsonb not null default '{}',
  error text check(length(error)<=2000)
);
create index production_by_day on monitor.production_run(local_day,status);
alter table monitor.production_run enable row level security;
create policy read_production on monitor.production_run for select to authenticated using(true);
grant select(production_run_id,started_at,finished_at,local_day,trigger,status,collection_run,summary)
  on monitor.production_run to authenticated;
create view public.monitor_collection_status with (security_invoker=true) as
select production_run_id,started_at,finished_at,local_day,status,collection_run,
  coalesce((summary->>'cases')::integer,0) as cases,
  coalesce((summary->>'problems')::integer,0) as problems,
  coalesce(summary->'gaps','[]'::jsonb) as gaps,
  coalesce(summary->'requests','{}'::jsonb) as requests
from monitor.production_run where status<>'skipped';
revoke all on public.monitor_collection_status from public,anon,authenticated;
grant select on public.monitor_collection_status to authenticated;

-- 7. Notification outbox. Items make each change reach a user at most once.
create table monitor.notification (
  notification_id bigserial primary key,
  user_id uuid references auth.users(id) on delete cascade,
  kind text not null check(kind in ('digest','alert')),
  digest_day date not null,
  idempotency_key text not null unique check(length(idempotency_key) between 1 and 256),
  recipient text not null check(recipient ~ '^[^@[:space:]]+@[^@[:space:]]+$'),
  subject text not null,
  html text not null,
  body_text text not null,
  status text not null check(status in ('pending','sending','sent','ambiguous','failed','dry_run')),
  attempts integer not null default 0,
  provider_id text,
  last_error text check(length(last_error)<=1000),
  created_at timestamptz not null default clock_timestamp(),
  last_attempt timestamptz,
  sent_at timestamptz,
  production_run bigint references monitor.production_run,
  check((kind='digest')=(user_id is not null))
);
create unique index one_digest_per_day on monitor.notification(user_id,digest_day) where kind='digest';
-- notification_id is NULL for a change the user's filters excluded: handled, but never mailed.
create table monitor.notification_item (
  notification_id bigint references monitor.notification on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  case_id text not null references monitor.legislative_case,
  change_row bigint not null references monitor.change_event,
  primary key(user_id,case_id,change_row)
);
create table monitor.operational_alert (
  signature text primary key,
  summary text not null check(length(summary)<=1000),
  first_seen timestamptz not null,
  last_seen timestamptz not null,
  occurrences integer not null default 1,
  last_notified timestamptz,
  resolved_at timestamptz
);
alter table monitor.notification enable row level security;
create policy own_notifications on monitor.notification for select to authenticated
  using(user_id=(select auth.uid()));
grant select(notification_id,kind,digest_day,subject,status,created_at,sent_at) on monitor.notification to authenticated;
create view public.monitor_my_notifications with (security_invoker=true) as
select notification_id,digest_day,subject,status,created_at,sent_at from monitor.notification where kind='digest';
revoke all on public.monitor_my_notifications from public,anon,authenticated;
grant select on public.monitor_my_notifications to authenticated;

-- Only the server-side collector resolves recipients. The web client never sees other addresses.
create function monitor.recipient_email(p_user uuid) returns text
language sql stable security definer set search_path='' as $$
  select email::text from auth.users where id=p_user
$$;
revoke all on function monitor.recipient_email(uuid) from public,anon,authenticated;

-- Changes mapped to cases. Relation keys are JSON arrays [kind,left,right].
create view monitor.case_change as
with subjects as (
  select r.case_id,r.version_id as subject_key from monitor.relation r where r.kind='case_document'
  union select r.case_id,v.base_id from monitor.relation r join monitor.version v using(version_id) where r.kind='case_document'
  union select r.case_id,e.edition_id from monitor.relation r join monitor.edition e using(version_id) where r.kind='case_document'
  union select r.case_id,r.meeting_id from monitor.relation r where r.kind='case_meeting'
  union select r.case_id,x.relation_id from monitor.relation r join monitor.relation x
    on x.kind='meeting_document' and x.meeting_id=r.meeting_id where r.kind='case_meeting'
  union select r.case_id,r.relation_id from monitor.relation r where r.kind in ('case_document','case_meeting')
)
select s.case_id,c.source_row,c.run_id,c.event_type,c.subject_key,c.old_value,c.new_value,
  c.run_id<=coalesce(a.run_id,9223372036854775807) as baseline
from subjects s join monitor.change_event c using(subject_key)
left join monitor.case_activation a on a.case_id=s.case_id;

-- 8. Verified subject labels from the source that listed the version, e.g. "Provisional agenda".
alter table monitor.version add column subject_label text;
create or replace view public.monitor_versions with (security_invoker=true) as
select r.case_id, d.base_id, d.series, d.number, d.year, v.version_id, v.version_label,
  coalesce(v.title,(select e.title from monitor.edition e where e.version_id=v.version_id and e.title is not null
    order by (e.language='en') desc,(e.language='da') desc,e.language limit 1)) as title,
  v.category, v.document_date, v.access, v.access_observed, v.source_url, r.confidence, v.subject_label
from public.monitor_relations r join monitor.version v using(version_id) join monitor.document d using(base_id)
where r.kind='case_document' and r.accepted;

-- 9. Possible duplicate meetings across source families. They are never merged automatically.
create function monitor.body_family(p_body text) returns text
language sql immutable parallel safe set search_path=pg_catalog as $$
  select case
    when b ~ '(coreper ?(2|ii)\M|part 2|2\. afdeling)' then 'coreper:2'
    when b ~ '(coreper ?(1|i)\M|part 1|1\. afdeling)' then 'coreper:1'
    when b ~ 'coreper|permanent representatives' then 'coreper'
    when b ~ '^(working party|wp)$' then 'wp'
    when b ~ '^(wp|working party|att\.?& ?exp\.? wp|attach[ée]s working party) ' then
      'wp:'||regexp_replace(regexp_replace(b,'^(wp|working party|att\.?& ?exp\.? wp|attach[ée]s working party) (on |meeting on )?',''),'[^a-z]+','','g')
    when b in ('council') then 'council'
    when b ~ 'ecofin|economic and financial affairs' then 'council:ecofin'
    when b ~ 'council' then 'council:'||regexp_replace(regexp_replace(b,' council.*$',''),'[^a-z]+','','g')
    else 'other:'||regexp_replace(b,'[^a-z]+','','g') end
  from (select lower(regexp_replace(btrim(coalesce(p_body,'')),'\s*\(.*$','')) as b) x
$$;
create view public.monitor_meeting_duplicates with (security_invoker=true) as
select a.case_id,a.meeting_id,b.meeting_id as duplicate_id,
  case when exists(
    select from public.monitor_relations x join public.monitor_relations y using(version_id)
    where x.kind='meeting_document' and y.kind='meeting_document' and x.accepted and y.accepted
      and x.meeting_id=a.meeting_id and y.meeting_id=b.meeting_id) then 'shared_document'
  else 'same_date_and_body' end as basis
from public.monitor_meetings a join public.monitor_meetings b
  on a.case_id=b.case_id and a.meeting_id<>b.meeting_id and a.meeting_date=b.meeting_date
 and a.event_id is not null and (b.event_id is null or a.meeting_id<b.meeting_id)
 and a.timing<>'cancelled' and b.timing<>'cancelled'
where monitor.body_family(coalesce(a.body,a.title))=monitor.body_family(coalesce(b.body,b.title))
   or (monitor.body_family(coalesce(a.body,a.title)) in ('coreper','wp','council')
       and monitor.body_family(coalesce(b.body,b.title)) like monitor.body_family(coalesce(a.body,a.title))||':%')
   or (monitor.body_family(coalesce(a.body,a.title))='council'
       and monitor.body_family(coalesce(b.body,b.title))='council:ecofin');
revoke all on public.monitor_meeting_duplicates from public,anon,authenticated;
grant select on public.monitor_meeting_duplicates to authenticated;
grant execute on function monitor.body_family(text) to authenticated;
revoke all on public.monitor_versions from public,anon,authenticated;
grant select on public.monitor_versions to authenticated;
create index notification_item_message on monitor.notification_item(notification_id);

-- 10. Least-privilege collector. Create a LOGIN role that is a member of this role outside
--     migrations, so no password is stored in the repository.
do $$ begin
  if not exists(select from pg_roles where rolname='monitor_collector') then
    create role monitor_collector nologin;
  end if;
end $$;
grant usage on schema monitor, public to monitor_collector;
grant select,insert,update,delete on all tables in schema monitor to monitor_collector;
grant usage,select on all sequences in schema monitor to monitor_collector;
grant select,insert,update on public.monitor_watches,public.monitor_case_requests,
  public.monitor_notification_settings to monitor_collector;
revoke all on function monitor.case_collected(text,bigint) from public,anon,authenticated;
grant execute on function monitor.recipient_email(uuid),monitor.sync_requests(text),
  monitor.normalize_identifier(text),monitor.verified_case(text),monitor.case_collected(text,bigint)
  to monitor_collector;
do $$
declare t record;
begin
  for t in select viewname from pg_views where schemaname='public' and viewname like 'monitor\_%' loop
    execute format('grant select on public.%I to monitor_collector',t.viewname);
  end loop;
  for t in select n.nspname,c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace
           where c.relkind='r' and c.relrowsecurity
             and (n.nspname='monitor' or (n.nspname='public' and c.relname like 'monitor\_%')) loop
    execute format('create policy collector_all on %I.%I to monitor_collector using(true) with check(true)',
                   t.nspname,t.relname);
  end loop;
end $$;
