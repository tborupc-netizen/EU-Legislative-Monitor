-- Requires PostgreSQL 15+ and Supabase Auth roles. No writes to auth.users.
create schema monitor;
revoke all on schema monitor from public, anon, authenticated;
create type monitor.disclosure as enum ('public','partial','not_public','unknown');
create type monitor.confidence as enum ('confirmed','probable','possible');
create type monitor.review_decision as enum ('approved','rejected','reset');

create table monitor.legislative_case (
  case_id text primary key check (case_id ~ '^[0-9]{4}/[0-9]{4}\([A-Z]{2,5}\)$'),
  title text, short_title text, details jsonb not null default '{}'
);
create table monitor.case_identifier (
  case_id text references monitor.legislative_case, scheme text not null, identifier text not null,
  primary key (case_id,scheme,identifier)
);
create index case_identifier_lookup on monitor.case_identifier(scheme,identifier);
-- Collector configuration is operator-owned. Individual subscriptions never start a collector.
create table monitor.collection_config (
  case_id text primary key references monitor.legislative_case,
  celex text, com_reference text, keywords text[] not null default '{}',
  bodies text[] not null default '{}', active boolean not null default true
);
create table monitor.document (
  base_id text primary key, institution text not null, series text not null,
  number integer not null check (number>0), year integer not null check (year between 1900 and 2999),
  unique(institution,series,number,year)
);
create table monitor.version (
  version_id text primary key, base_id text not null references monitor.document,
  version_label text not null, title text, category text, document_date date,
  metadata text not null default '', source_url text,
  access monitor.disclosure not null, access_observed timestamptz,
  strong_evidence boolean not null default false, withdrawal_at timestamptz,
  unique(base_id,version_label)
);
create index version_date on monitor.version(document_date,base_id);
create table monitor.edition (
  edition_id text primary key, version_id text not null references monitor.version,
  language text not null check(language ~ '^[a-z]{2,3}(-[A-Za-z0-9]+)*$'), title text,
  access monitor.disclosure not null, access_observed timestamptz,
  strong_evidence boolean not null default false, withdrawal_at timestamptz,
  unique(version_id,language), unique(edition_id,language)
);
create table monitor.release_file (
  file_id text primary key, edition_id text not null, language text not null,
  component text not null, url text not null check (url like 'https://%'),
  release_kind text not null check (release_kind in ('full','partial')),
  release_epoch timestamptz, active boolean not null, index_status text not null
    check(index_status in ('pending','indexed','partial_text','no_text','download_error','extract_error')),
  sha256 text, byte_count bigint check(byte_count>=0), error_detail text,
  last_attempt timestamptz, attempts integer not null default 0 check(attempts>=0),
  foreign key (edition_id,language) references monitor.edition(edition_id,language),
  unique(file_id,language)
);
create index release_by_edition on monitor.release_file(edition_id);
create function monitor.search_vector(config regconfig, body text) returns tsvector
language sql immutable strict parallel safe set search_path = pg_catalog as $$
  select setweight(to_tsvector(config,body),'A') || setweight(to_tsvector('simple',body),'B')
$$;
create function monitor.lang_config(lang text) returns regconfig
language sql immutable strict parallel safe set search_path = pg_catalog as $$
  select case lang when 'da' then 'danish'::regconfig when 'en' then 'english'::regconfig else 'simple'::regconfig end
$$;
create table monitor.text_page (
  file_id text, language text not null check(language in ('da','en')), page_no integer check(page_no>0),
  body text not null,
  search_vector tsvector generated always as (monitor.search_vector(monitor.lang_config(language),body)) stored,
  primary key(file_id,page_no), foreign key(file_id,language) references monitor.release_file(file_id,language) on delete cascade
);
create index page_da_fts on monitor.text_page using gin(search_vector) where language='da';
create index page_en_fts on monitor.text_page using gin(search_vector) where language='en';
-- One metadata search row per version/language ('' denotes metadata without a translation).
create table monitor.search_metadata (
  version_id text references monitor.version, language text not null, body text not null,
  search_vector tsvector generated always as (monitor.search_vector(monitor.lang_config(language),body)) stored,
  primary key(version_id,language)
);
create index metadata_fts on monitor.search_metadata using gin(search_vector);
create table monitor.council_body (name text primary key);
create table monitor.procedure_event (
  event_id text primary key, case_id text not null references monitor.legislative_case,
  event_type text, event_date date, title text, details jsonb not null
);
create index event_by_case on monitor.procedure_event(case_id,event_date);
create table monitor.meeting (
  meeting_id text primary key, body text references monitor.council_body, meeting_date date,
  title text, status text, source_url text, meeting_number text, guid text,
  event_id text references monitor.procedure_event, details jsonb not null
);
create index meeting_calendar on monitor.meeting(meeting_date,body);
create table monitor.milestone (
  milestone_id text primary key, case_id text not null references monitor.legislative_case,
  milestone_date date, title text, source_url text, details jsonb not null
);
-- Typed endpoints: other proposals and external acts do not become cases merely by being mentioned.
create table monitor.relation (
  relation_id text primary key, kind text not null,
  case_id text references monitor.legislative_case, meeting_id text references monitor.meeting,
  event_id text references monitor.procedure_event, version_id text references monitor.version,
  related_version text references monitor.version, target_uri text,
  automatic_confidence monitor.confidence not null,
  constraint relation_shape check (case kind
    when 'case_document' then case_id is not null and version_id is not null and num_nonnulls(meeting_id,event_id,related_version,target_uri)=0
    when 'case_meeting' then case_id is not null and meeting_id is not null and num_nonnulls(version_id,event_id,related_version,target_uri)=0
    when 'meeting_document' then meeting_id is not null and version_id is not null and num_nonnulls(case_id,event_id,related_version,target_uri)=0
    when 'event_document' then event_id is not null and version_id is not null and num_nonnulls(case_id,meeting_id,related_version,target_uri)=0
    when 'published_extract_of' then version_id is not null and related_version is not null and version_id<>related_version and num_nonnulls(case_id,event_id,meeting_id,target_uri)=0
    when 'proposes_to_amend' then version_id is not null and target_uri is not null and num_nonnulls(case_id,event_id,meeting_id,related_version)=0
    else false end),
  unique nulls not distinct(kind,case_id,meeting_id,event_id,version_id,related_version,target_uri)
);
create index relation_case on monitor.relation(case_id,kind);
create index relation_version on monitor.relation(version_id,kind);
create index relation_meeting on monitor.relation(meeting_id,kind);
create table monitor.relation_review (
  relation_id text references monitor.relation, observed timestamptz, decision monitor.review_decision not null,
  reviewer text not null check(btrim(reviewer)<>''), reason text not null check(btrim(reason)<>''),
  primary key(relation_id,observed)
);
create table monitor.source_observation (
  kind text, entity_key text, source text, url text, locator text, observed timestamptz,
  basis text not null, payload jsonb not null,
  relation_id text generated always as (case when kind='relation' then entity_key end) stored references monitor.relation,
  primary key(kind,entity_key,source,url,locator,observed)
);
create table monitor.access_observation (
  version_id text references monitor.version, edition_id text references monitor.edition,
  source text not null, url text not null, locator text not null, basis text not null, observed timestamptz not null,
  access monitor.disclosure not null, file_url text not null, release_kind text not null, strong boolean not null,
  check(num_nonnulls(version_id,edition_id)=1),
  unique nulls not distinct(version_id,edition_id,source,url,locator,observed,access,file_url)
);
create index access_version_latest on monitor.access_observation(version_id,observed desc);
create index access_edition_latest on monitor.access_observation(edition_id,observed desc);
create table monitor.collection_run (
  run_id bigint primary key, observed timestamptz not null,
  measurement_day date, complete boolean, gaps text[] not null default '{}', summary jsonb
);
create table monitor.source_check (
  run_id bigint references monitor.collection_run, position integer check(position>=0),
  case_id text references monitor.legislative_case, source text not null, status text not null,
  url text, detail jsonb not null, primary key(run_id,position)
);
create index check_by_case on monitor.source_check(case_id,source,run_id desc);
create table monitor.change_event (
  source_row bigint primary key, run_id bigint not null references monitor.collection_run,
  event_type text not null, subject_key text not null, old_value jsonb, new_value jsonb
);
create index change_by_subject on monitor.change_event(subject_key,run_id desc);
create table monitor.feed_window (
  feed text, observed timestamptz, entry_count integer not null check(entry_count>=0),
  valid boolean not null, primary key(feed,observed)
);
create table monitor.feed_member (
  feed text, observed timestamptz, position integer check(position>=0), guid text, base_key text,
  version_key text, access monitor.disclosure, source_updated text,
  primary key(feed,observed,position), foreign key(feed,observed) references monitor.feed_window
);
create index feed_guid_history on monitor.feed_member(feed,guid,observed);
create table monitor.feed_sample (
  run_id bigint references monitor.collection_run, feed text, observed timestamptz not null,
  primary key(run_id,feed), foreign key(feed,observed) references monitor.feed_window
);
create table monitor.import_receipt (
  digest text primary key, last_run bigint references monitor.collection_run,
  imported_at timestamptz not null default now()
);
create table public.monitor_watches (
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  case_id text references monitor.legislative_case, active boolean not null default true,
  languages text[] not null default array['da','en'] check(languages <@ array['da','en'] and cardinality(languages)>0),
  event_types text[] not null default '{}', primary key(user_id,case_id)
);
alter table public.monitor_watches enable row level security;
create policy own_watches on public.monitor_watches to authenticated
  using(user_id=(select auth.uid())) with check(user_id=(select auth.uid()));
revoke all on public.monitor_watches from public,anon,authenticated;
grant select,insert,update,delete on public.monitor_watches to authenticated;

create function monitor.effective_access(v monitor.disclosure,e monitor.disclosure) returns monitor.disclosure
language sql immutable parallel safe set search_path=pg_catalog as $$
  select case when v='not_public' or (v='partial' and e is distinct from 'not_public'::monitor.disclosure)
    then v else coalesce(e,v) end
$$;
create function monitor.allowed(v monitor.disclosure,e monitor.disclosure,k text) returns boolean
language sql immutable strict parallel safe set search_path = pg_catalog as $$
  select (k='full' and v in ('public','unknown') and e='public')
      or (k='partial' and v<>'not_public' and e='partial')
$$;
-- A withdrawal made directly in PostgreSQL survives stale collector checkpoints.
-- Only newer authoritative evidence can relax it. Keep the cut-off for cached page bytes.
create function monitor.protect_disclosure() returns trigger language plpgsql set search_path='' as $$
begin
  if current_setting('monitor.importing',true)='on' then
    if old.withdrawal_at is not null and old.access in ('not_public','partial','unknown')
       and (new.access='unknown' or (new.access<>old.access and new.access<>'not_public'
         and (not new.strong_evidence or new.access_observed is null
              or new.access_observed<=greatest(old.withdrawal_at,old.access_observed)))) then
      new.access:=old.access;
      new.access_observed:=old.access_observed;
      new.strong_evidence:=old.strong_evidence;
    elsif new.access=old.access and new.access_observed<old.withdrawal_at then
      new.access_observed:=greatest(old.access_observed,old.withdrawal_at);
    end if;
  elsif old.access is distinct from new.access then
    if new.access_observed is not distinct from old.access_observed then
      new.access_observed:=statement_timestamp();
    end if;
    if new.access in ('not_public','partial','unknown') then
      new.withdrawal_at:=greatest(old.withdrawal_at,new.access_observed,statement_timestamp());
    end if;
  end if;
  return new;
end $$;
create trigger protect_version before update of access on monitor.version
  for each row execute function monitor.protect_disclosure();
create trigger protect_edition before update of access on monitor.edition
  for each row execute function monitor.protect_disclosure();

-- Invalidate old files even if the newly published extract uses the same URL.
create function monitor.invalidate_access() returns trigger language plpgsql set search_path='' as $$
begin
  if tg_table_name='version' then
    update monitor.release_file f set active=false from monitor.edition e
      where e.version_id=new.version_id and f.edition_id=e.edition_id and f.active;
  else
    update monitor.release_file set active=false where edition_id=new.edition_id and active;
  end if;
  return new;
end $$;
create trigger version_disclosure after update of access on monitor.version
  for each row when (old.access is distinct from new.access) execute function monitor.invalidate_access();
create trigger edition_disclosure after update of access,version_id on monitor.edition
  for each row when ((old.access,old.version_id) is distinct from (new.access,new.version_id)) execute function monitor.invalidate_access();
create function monitor.clear_pages() returns trigger language plpgsql set search_path='' as $$
begin
  delete from monitor.text_page where file_id=old.file_id;
  return new;
end $$;
create trigger file_changed after update on monitor.release_file for each row
  when (not new.active or (old.edition_id,old.url,old.release_kind,old.release_epoch,old.sha256)
          is distinct from (new.edition_id,new.url,new.release_kind,new.release_epoch,new.sha256))
  execute function monitor.clear_pages();
create function monitor.guard_page() returns trigger language plpgsql set search_path='' as $$
begin
  perform 1 from monitor.release_file f join monitor.edition e using(edition_id)
    join monitor.version v using(version_id) where f.file_id=new.file_id and f.active
    and monitor.allowed(v.access,e.access,f.release_kind) for share of f,e,v;
  if not found then raise exception 'No current publication for page' using errcode='23514'; end if;
  return new;
end $$;
create trigger check_page before insert or update on monitor.text_page
  for each row execute function monitor.guard_page();

-- Corpus metadata is shared by authenticated users. Raw logs and collector configuration stay private.
revoke all on all tables in schema monitor from public,anon,authenticated;
grant usage on schema monitor to authenticated;
do $$
declare t text;
begin
  foreach t in array array['legislative_case','case_identifier','document','version','edition',
      'council_body','procedure_event','meeting','milestone','relation','search_metadata','change_event'] loop
    execute format('alter table monitor.%I enable row level security',t);
    execute format('create policy corpus_read on monitor.%I for select to authenticated using (true)',t);
    execute format('grant select on monitor.%I to authenticated',t);
  end loop;
end $$;
alter table monitor.release_file enable row level security;
create policy published_file on monitor.release_file for select to authenticated using(active and exists(
  select 1 from monitor.edition e join monitor.version v using(version_id)
  where e.edition_id=release_file.edition_id and monitor.allowed(v.access,e.access,release_file.release_kind)
));
alter table monitor.text_page enable row level security;
create policy published_page on monitor.text_page for select to authenticated using(exists(
  select 1 from monitor.release_file f where f.file_id=text_page.file_id
));
grant select on monitor.release_file,monitor.text_page to authenticated;
-- Expose only the fields needed by security-invoker read views.
alter table monitor.relation_review enable row level security;
create policy read_decisions on monitor.relation_review for select to authenticated using(true);
grant select(relation_id,observed,decision) on monitor.relation_review to authenticated;
alter table monitor.source_check enable row level security;
create policy read_checks on monitor.source_check for select to authenticated using(true);
grant select(run_id,position,case_id,source,status,url) on monitor.source_check to authenticated;
alter table monitor.collection_run enable row level security;
create policy read_runs on monitor.collection_run for select to authenticated using(true);
grant select(run_id,observed,measurement_day,complete,gaps) on monitor.collection_run to authenticated;

alter table monitor.source_observation enable row level security;
create policy read_evidence on monitor.source_observation for select to authenticated using(true);
grant select(kind,entity_key,source,url,locator,observed,basis,relation_id) on monitor.source_observation to authenticated;

alter table monitor.access_observation enable row level security;
create policy read_access on monitor.access_observation for select to authenticated using(true);
grant select(version_id,edition_id,source,url,locator,basis,observed,access,release_kind,strong)
  on monitor.access_observation to authenticated;
