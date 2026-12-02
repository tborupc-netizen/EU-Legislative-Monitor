-- Phase 6E: one meeting block per case and calendar date, shared by every part of the web app and the
-- notifications, and the state of the historical collection queue. Additive: one replaced function,
-- three new functions, five new views and one new table. No existing row is changed or deleted.
-- Source registrations (monitor.meeting) and their relations stay exactly as collected.

-- 1. Body families also for the German body names of the Austrian EU database and for the
--    "(Poss.)" and "Tbc" prefixes of the Council's meeting feeds. The Coreper part is read before
--    parentheses are removed ("Ausschuss der Ständigen Vertreter (AStV) - 1. Teil").
create or replace function monitor.body_family(p_body text) returns text
language sql immutable parallel safe set search_path=pg_catalog as $$
  select case
    when f ~ '(coreper ?(2|ii)\M|part 2|2\. afdeling|2\.\s*teil)' then 'coreper:2'
    when f ~ '(coreper ?(1|i)\M|part 1|1\. afdeling|1\.\s*teil)' then 'coreper:1'
    when f ~ 'coreper|permanent representatives|ständigen vertreter|\mastv\M' then 'coreper'
    when b ~ '^(working party|wp|arbeitsgruppe|gruppe)$' then 'wp'
    -- German working-party names name no English body: generic, merged into the English name.
    when b ~ '^(gruppe|arbeitsgruppe|ad-hoc-gruppe)\M' then 'wp'
    when b ~ '^(wp|working party|att\.?& ?exp\.? wp|attach[ée]s working party) ' then
      'wp:'||regexp_replace(regexp_replace(b,'^(wp|working party|att\.?& ?exp\.? wp|attach[ée]s working party) (on |meeting on )?',''),'[^a-z]+','','g')
    when b in ('council','rat') then 'council'
    when b ~ '^rat\M' then 'council'
    when b ~ 'ecofin|economic and financial affairs' then 'council:ecofin'
    when b ~ 'council' then 'council:'||regexp_replace(regexp_replace(b,' council.*$',''),'[^a-z]+','','g')
    else 'other:'||regexp_replace(b,'[^a-z]+','','g') end
  from (select f, btrim(regexp_replace(f,'\s*\(.*$','')) as b
        from (select btrim(regexp_replace(lower(btrim(coalesce(p_body,''))),
                '^(\(?\s*(tbc_?)?\s*poss\.?\s*\)?\s*)+','')) as f) y) x
$$;

-- 2. The stable identity of a block: case and calendar date. An undated registration is its own
--    block and is never merged on an uncertain basis.
create function monitor.meeting_block_id(p_case text, p_date date, p_meeting text) returns text
language sql immutable parallel safe set search_path=pg_catalog as $$
  select case when p_date is null then p_case||'@undated:'||p_meeting else p_case||'@'||p_date::text end
$$;

-- 3. Every accepted case-meeting registration with its normalized body and source families. A
--    registration from EU Law Tracker or CELLAR events is a procedure event: it documents the
--    Council's treatment on that date, not a meeting page, number or agenda.
create view public.monitor_meeting_registrations with (security_invoker=true) as
select m.case_id, m.meeting_id, m.meeting_date,
  case when m.details->>'end_date' ~ '^\d{4}-\d{2}-\d{2}$' then (m.details->>'end_date')::date end as end_date,
  coalesce(nullif(btrim(m.body),''),m.title) as body_name,
  monitor.body_family(coalesce(nullif(btrim(m.body),''),m.title)) as body_family,
  m.title, m.status, m.timing, m.confidence, m.source_url, m.meeting_number, m.event_id,
  monitor.meeting_block_id(m.case_id,m.meeting_date,m.meeting_id) as block_id,
  case when m.meeting_id like 'event:%' then 'procedure_event' else 'meeting' end as evidence_kind,
  coalesce((select array_agg(distinct o.source order by o.source) from monitor.source_observation o
    where o.kind='meeting' and o.entity_key=m.meeting_id),'{}'::text[]) as sources,
  coalesce((select array_agg(distinct c.old_value#>>'{}' order by c.old_value#>>'{}') from monitor.change_event c
    where c.subject_key=m.meeting_id and c.event_type='meeting_moved' and c.old_value is not null),'{}'::text[])
    as moved_from,
  coalesce((select array_agg(x order by x) from jsonb_array_elements_text(
    case when jsonb_typeof(m.details->'agenda')='array' then m.details->'agenda' else '[]'::jsonb end) x),
    '{}'::text[]) as agenda
from public.monitor_meetings m;

-- 4. One block per case and date. Within a block a generic body ("Working party", "Council") is
--    merged into the one specific body of the same kind on that date; different bodies stay
--    separate entries with their own registrations and confidence. Block confidence is the
--    strongest registration's; the registrations keep their own.
create view public.monitor_meeting_blocks with (security_invoker=true) as
with reg as (
  select r.*, split_part(r.body_family,':',1) as kind,
    -- One specific body of the same kind on the date: the generic name merges into it.
    min(case when r.body_family like '%:%' then r.body_family end)
      over (partition by r.case_id, r.block_id, split_part(r.body_family,':',1)) as min_spec,
    max(case when r.body_family like '%:%' then r.body_family end)
      over (partition by r.case_id, r.block_id, split_part(r.body_family,':',1)) as max_spec,
    array_agg(r.meeting_id) over (partition by r.case_id, r.block_id order by r.meeting_id
      rows between unbounded preceding and unbounded following) as block_meetings
  from public.monitor_meeting_registrations r
), resolved as (
  select reg.*, case when body_family in ('wp','coreper','council') and min_spec is not null and min_spec=max_spec
    then min_spec else body_family end as body_key
  from reg
), bodies as (
  select case_id, block_id, body_key, min(meeting_date) as meeting_date,
    max(coalesce(end_date,meeting_date)) as end_date, min(confidence) as confidence,
    bool_and(status is not distinct from 'cancelled') as cancelled,
    bool_or(evidence_kind='meeting') as meeting_evidence,
    (array_agg(body_name order by (body_family=body_key) desc, (evidence_kind='meeting') desc,
      length(body_name) desc, meeting_id))[1] as name,
    jsonb_agg(jsonb_build_object('meeting_id',meeting_id,'body',body_name,'confidence',confidence,
      'status',status,'kind',evidence_kind,'sources',sources,'source_url',source_url,
      'meeting_number',meeting_number,'title',title,'event_id',event_id,'end_date',end_date,
      'moved_from',moved_from,'agenda',agenda) order by confidence, meeting_id) as registrations,
    count(*) as n, min(block_meetings) as meeting_ids
  from resolved
  group by case_id, block_id, body_key
)
select case_id, block_id, min(meeting_date) as meeting_date, max(end_date) as end_date,
  min(confidence) as confidence,
  case when bool_and(cancelled) then 'cancelled'
    when min(meeting_date) is null then 'undated'
    when min(meeting_date) < (now() at time zone 'Europe/Copenhagen')::date then 'past'
    else 'upcoming_or_today' end as timing,
  bool_or(cancelled) as has_cancelled,
  bool_or(meeting_evidence) as meeting_evidence,
  sum(n)::integer as registration_count,
  count(*)::integer as body_count,
  min(meeting_ids) as meeting_ids,
  jsonb_agg(jsonb_build_object('key',body_key,'name',name,'confidence',confidence,'cancelled',cancelled,
    'meeting_evidence',meeting_evidence,'end_date',end_date,'registrations',registrations)
    order by confidence, (body_key like 'council%') desc, (body_key like 'coreper%') desc, body_key) as bodies
from bodies group by case_id, block_id;

-- The next confirmed meeting date of each case: one row per case, read in one request by the case
-- cards and the case header.
create view public.monitor_next_meetings with (security_invoker=true) as
select distinct on (case_id) case_id, block_id, meeting_date, end_date, bodies, meeting_evidence
from public.monitor_meeting_blocks
where confidence='confirmed' and timing='upcoming_or_today'
order by case_id, meeting_date, block_id;

-- 5. The documents of a block: each version once, with its strongest document relation and the
--    registrations that list it. No version of any registration is lost. Built on the base tables
--    with one review lookup: the security-invoker views with a lateral review lookup per relation
--    are estimated at one row and joined in nested loops (26 s for 3,000 relations in the phase 6E
--    load test). monitor.accepted_relations is the same rule as public.monitor_relations.
create view monitor.accepted_relations with (security_invoker=true) as
select r.relation_id, r.kind, r.case_id, r.meeting_id, r.version_id,
  case when exists(select from monitor.relation_review a where a.relation_id=r.relation_id and a.decision='approved'
         and not exists(select from monitor.relation_review b where b.relation_id=a.relation_id and b.observed>a.observed))
    then 'confirmed'::monitor.confidence else r.automatic_confidence end as confidence
from monitor.relation r
where not exists(select from monitor.relation_review a where a.relation_id=r.relation_id and a.decision='rejected'
  and not exists(select from monitor.relation_review b where b.relation_id=a.relation_id and b.observed>a.observed));

create view public.monitor_meeting_block_documents with (security_invoker=true) as
select cm.case_id, monitor.meeting_block_id(cm.case_id,m.meeting_date,m.meeting_id) as block_id,
  m.meeting_date, d.base_id, ver.version_id, ver.version_label,
  coalesce(ver.title,(select e.title from monitor.edition e where e.version_id=ver.version_id and e.title is not null
    order by (e.language='en') desc,(e.language='da') desc,e.language limit 1)) as title,
  ver.access, min(md.confidence) as document_confidence, min(cm.confidence) as meeting_confidence,
  array_agg(distinct m.meeting_id order by m.meeting_id) as meeting_ids
from monitor.accepted_relations cm
join monitor.meeting m on m.meeting_id=cm.meeting_id
join monitor.accepted_relations md on md.kind='meeting_document' and md.meeting_id=cm.meeting_id
join monitor.accepted_relations cd on cd.kind='case_document' and cd.case_id=cm.case_id and cd.version_id=md.version_id
join monitor.version ver on ver.version_id=md.version_id
join monitor.document d on d.base_id=ver.base_id
where cm.kind='case_meeting'
group by cm.case_id, monitor.meeting_block_id(cm.case_id,m.meeting_date,m.meeting_id), m.meeting_date,
  d.base_id, ver.version_id, ver.version_label, ver.title, ver.access;

-- The same rows as before for the existing meeting-document view, without the nested loops.
create or replace view public.monitor_meeting_documents with (security_invoker=true) as
select cm.case_id, cm.meeting_id, cm.confidence as case_meeting_confidence, ver.base_id, ver.version_id,
  ver.version_label,
  coalesce(ver.title,(select e.title from monitor.edition e where e.version_id=ver.version_id and e.title is not null
    order by (e.language='en') desc,(e.language='da') desc,e.language limit 1)) as title,
  ver.access, md.confidence as document_confidence
from monitor.accepted_relations cm
join monitor.meeting m on m.meeting_id=cm.meeting_id
join monitor.accepted_relations md on md.kind='meeting_document' and md.meeting_id=cm.meeting_id
join monitor.accepted_relations cd on cd.kind='case_document' and cd.case_id=cm.case_id and cd.version_id=md.version_id
join monitor.version ver on ver.version_id=md.version_id
where cm.kind='case_meeting';

-- Editions and first pages of a case's documents, filtered by case: a case with thousands of
-- versions is read in a few pages instead of hundreds of key chunks (phase 6E load test).
create view public.monitor_case_editions with (security_invoker=true) as
select a.case_id, e.version_id, e.language, e.index_status, e.component, e.has_published_file, e.url, e.release_kind
from monitor.accepted_relations a join public.monitor_editions e using(version_id)
where a.kind='case_document';
create view public.monitor_case_first_pages with (security_invoker=true) as
select a.case_id, p.version_id, p.language, p.component, p.body
from monitor.accepted_relations a join public.monitor_first_pages p using(version_id)
where a.kind='case_document';

-- Distribution markings (LIMITE, RESTREINT) per version, kept apart from the access status. A
-- marking says how the Council distributed the document; it is not a statement about disclosure.
alter table monitor.version add column markings text[] not null default '{}';
create or replace view public.monitor_versions with (security_invoker=true) as
select r.case_id, d.base_id, d.series, d.number, d.year, v.version_id, v.version_label,
  coalesce(v.title,(select e.title from monitor.edition e where e.version_id=v.version_id and e.title is not null
    order by (e.language='en') desc,(e.language='da') desc,e.language limit 1)) as title,
  v.category, v.document_date, v.access, v.access_observed, v.source_url, r.confidence, v.subject_label,
  v.markings
from public.monitor_relations r join monitor.version v using(version_id) join monitor.document d using(base_id)
where r.kind='case_document' and r.accepted;

-- 6. Phase 6E collection queue (the Austrian EU database). The collector publishes it from the
--    checkpoint in the import transaction. A case's history is complete only without open work.
create table monitor.collection_queue (
  case_id text not null references monitor.legislative_case, source text not null, task text not null,
  kind text not null, reason text not null,
  state text not null check (state in ('planned','partial','results_incomplete','items_pending','items_done','complete')),
  total integer, row_count integer not null default 0, open_items integer not null default 0,
  failed_items integer not null default 0, attempts integer not null default 0, last_error text,
  updated timestamptz, results_complete timestamptz, completed timestamptz, due timestamptz,
  primary key (case_id, source, task)
);
alter table monitor.collection_queue enable row level security;
create policy read_queue on monitor.collection_queue for select to authenticated using (true);
create policy collector_all on monitor.collection_queue to monitor_collector using (true) with check (true);
revoke all on monitor.collection_queue from public, anon, authenticated;
grant select on monitor.collection_queue to authenticated;
grant select, insert, update, delete on monitor.collection_queue to monitor_collector;

create view public.monitor_history_status with (security_invoker=true) as
select case_id, source, count(*)::integer as tasks,
  count(*) filter (where state='complete')::integer as complete_tasks,
  count(*) filter (where state in ('planned','partial'))::integer as open_searches,
  count(*) filter (where state='results_incomplete')::integer as incomplete_searches,
  count(*) filter (where state='items_pending')::integer as searches_with_open_items,
  coalesce(sum(open_items),0)::integer as open_items, coalesce(sum(failed_items),0)::integer as failed_items,
  (coalesce(sum(open_items),0)=0 and bool_and(state='complete' or (reason='current' and results_complete is not null)))
    as complete,
  max(updated) as updated
from monitor.collection_queue group by case_id, source;

-- 7. The search's meeting filter accepts a block (case@date) as well as a single registration, so the
--    filter list can show one entry per case and date. Unchanged otherwise.
create or replace function public.monitor_search(
  p_query text, p_case text default null, p_language text default null, p_document_type text default null,
  p_date_from date default null, p_date_to date default null, p_access text default null,
  p_meeting text default null, p_limit integer default 20, p_offset integer default 0,
  p_hits_per_document integer default 10, p_base_id text default null, p_hit_offset integer default 0
) returns table(base_id text, hit_count bigint, hits jsonb)
language sql stable security invoker set search_path=pg_catalog as $$
with queries as materialized (
 select lang,monitor.compile_query(p_query,monitor.lang_config(lang)) as q from (values ('da'),('en'),('')) t(lang)
), eligible as materialized (
 select v.base_id,v.version_id,v.version_label,v.title,v.access,v.source_url,
   array_agg(distinct v.case_id order by v.case_id) as cases
 from public.monitor_versions v
 where (p_case is null or v.case_id=p_case) and (p_base_id is null or v.base_id=p_base_id)
   and (p_document_type is null or upper(v.series)=upper(p_document_type) or lower(v.category)=lower(p_document_type))
   and (p_date_from is null or v.document_date>=p_date_from) and (p_date_to is null or v.document_date<=p_date_to)
   and (p_meeting is null or exists(select 1 from public.monitor_meeting_block_documents d
        where d.version_id=v.version_id and d.case_id=v.case_id
          and (d.block_id=p_meeting or p_meeting=any(d.meeting_ids))))
 group by v.base_id,v.version_id,v.version_label,v.title,v.access,v.source_url
), page_matches as (
 select p.file_id,p.page_no,p.language,ts_rank_cd(p.search_vector,q.q) as score
 from monitor.text_page p cross join (select q from queries where lang='da') q
 where p.language='da' and (p_language is null or p_language='da') and p.search_vector @@ q.q
 union all
 select p.file_id,p.page_no,p.language,ts_rank_cd(p.search_vector,q.q)
 from monitor.text_page p cross join (select q from queries where lang='en') q
 where p.language='en' and (p_language is null or p_language='en') and p.search_vector @@ q.q
), candidates as materialized (
 select m.version_id,m.language,null::text as file_id,null::integer as page_no,e.access as edition_access,
   ts_rank_cd(m.search_vector,q.q) as score
 from monitor.search_metadata m join queries q on q.lang=m.language
 left join monitor.edition e on e.version_id=m.version_id and e.language=m.language
 where (p_language is null or m.language=p_language) and m.search_vector @@ q.q
 union all
 select e.version_id,p.language,p.file_id,p.page_no,e.access,p.score
 from page_matches p join monitor.release_file f using(file_id) join monitor.edition e using(edition_id)
 join monitor.version v using(version_id)
 where f.active and monitor.allowed(v.access,e.access,f.release_kind)
), ranked as materialized (
 select v.*,h.language,h.file_id,h.page_no,h.score,monitor.effective_access(v.access,h.edition_access) as hit_access,
   row_number() over(partition by v.base_id order by h.score desc,h.version_id,h.language,h.file_id nulls first,h.page_no) as seq
 from candidates h join eligible v using(version_id)
 where p_access is null or monitor.effective_access(v.access,h.edition_access)::text=p_access
), groups as (
 select r.base_id,count(*) as n,max(score) as best from ranked r group by r.base_id
 order by best desc,r.base_id limit greatest(1,least(coalesce(p_limit,20),100)) offset greatest(0,coalesce(p_offset,0))
)
select g.base_id,g.n,jsonb_agg(jsonb_build_object(
  'version_id',h.version_id,'version',h.version_label,'cases',h.cases,'title',h.title,'access',h.hit_access,'version_access',h.access,
  'language',nullif(h.language,''),'component',f.component,'page',h.page_no,
  'match',case when h.file_id is null then 'metadata' else 'page' end,
  'url',coalesce(f.url,published.url,h.source_url),
  'url_kind',case when coalesce(f.url,published.url) is not null then 'file' else 'source' end,
  'excerpt',ts_headline(monitor.lang_config(h.language),coalesce(p.body,m.body),q.q,
     'StartSel=[[ , StopSel=]], MaxWords=24, MinWords=8, MaxFragments=1')
 ) order by h.seq)
from groups g join ranked h on h.base_id=g.base_id
  and h.seq>greatest(0,coalesce(p_hit_offset,0))
  and h.seq<=greatest(0,coalesce(p_hit_offset,0))::bigint+greatest(1,least(coalesce(p_hits_per_document,10),100))
join queries q on q.lang=h.language left join monitor.release_file f on f.file_id=h.file_id
left join lateral (
  select item.url from monitor.edition e join monitor.release_file item using(edition_id)
  where h.file_id is null and e.version_id=h.version_id and (h.language='' or e.language=h.language)
    and item.active and monitor.allowed(h.access,e.access,item.release_kind)
  order by (e.language='en') desc,(item.component='main') desc,item.component,item.file_id limit 1
) published on h.file_id is null
left join monitor.text_page p on p.file_id=h.file_id and p.page_no=h.page_no
left join monitor.search_metadata m on h.file_id is null and m.version_id=h.version_id and m.language=h.language
group by g.base_id,g.n,g.best order by g.best desc,g.base_id
$$;

-- Supabase may grant default privileges on new public objects, so explicitly narrow them.
do $$
declare v text;
begin
  foreach v in array array['monitor_meeting_registrations','monitor_meeting_blocks',
    'monitor_meeting_block_documents','monitor_history_status','monitor_case_editions',
    'monitor_case_first_pages','monitor_next_meetings'] loop
    execute format('revoke all on public.%I from public,anon,authenticated',v);
    execute format('grant select on public.%I to authenticated',v);
    execute format('grant select on public.%I to monitor_collector',v);
  end loop;
end $$;
revoke all on monitor.accepted_relations from public, anon, authenticated;
grant select on monitor.accepted_relations to authenticated, monitor_collector;
revoke all on function monitor.meeting_block_id(text,date,text) from public, anon;
grant execute on function monitor.meeting_block_id(text,date,text) to authenticated, monitor_collector;
