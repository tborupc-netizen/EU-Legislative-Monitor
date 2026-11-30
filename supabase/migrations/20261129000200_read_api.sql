create view public.monitor_relations with (security_invoker=true) as
select r.*, latest.decision, latest.observed as reviewed_at,
  case when latest.decision='approved' then 'confirmed'::monitor.confidence else r.automatic_confidence end as confidence,
  latest.decision is distinct from 'rejected'::monitor.review_decision as accepted
from monitor.relation r left join lateral (
  select a.decision,a.observed from monitor.relation_review a where a.relation_id=r.relation_id
  order by a.observed desc limit 1
) latest on true;

create view public.monitor_versions with (security_invoker=true) as
select r.case_id, d.base_id, d.series, d.number, d.year, v.version_id, v.version_label,
  coalesce(v.title,(select e.title from monitor.edition e where e.version_id=v.version_id and e.title is not null
    order by (e.language='en') desc,(e.language='da') desc,e.language limit 1)) as title,
  v.category, v.document_date, v.access, v.access_observed, v.source_url, r.confidence
from public.monitor_relations r join monitor.version v using(version_id) join monitor.document d using(base_id)
where r.kind='case_document' and r.accepted;

create view public.monitor_editions with (security_invoker=true) as
select e.version_id,e.edition_id,e.language,e.title,monitor.effective_access(v.access,e.access) as access,
  e.access as observed_edition_access,e.access_observed,v.access as version_access,
  f.file_id,f.component,f.url,f.release_kind,f.index_status is not null as has_published_file,
  coalesce(f.index_status,'no_verified_release') as index_status,f.byte_count,f.error_detail,f.last_attempt,
  f.attempts
from monitor.edition e join monitor.version v using(version_id)
left join monitor.release_file f on f.edition_id=e.edition_id and f.active and monitor.allowed(v.access,e.access,f.release_kind);
create view public.monitor_documents with (security_invoker=true) as
select case_id,base_id,series,number,year,count(*) as version_count,max(document_date) as latest_document_date,
  array_agg(version_id order by document_date nulls last,version_id) as versions
from public.monitor_versions group by case_id,base_id,series,number,year;

create view public.monitor_meetings with (security_invoker=true) as
select r.case_id,m.*,r.confidence,case when m.status='cancelled' then 'cancelled'
  when m.meeting_date is null then 'undated'
  when m.meeting_date < (now() at time zone 'Europe/Copenhagen')::date then 'past'
  else 'upcoming_or_today' end as timing
from public.monitor_relations r join monitor.meeting m using(meeting_id)
where r.kind='case_meeting' and r.accepted;

create view public.monitor_meeting_documents with (security_invoker=true) as
select m.case_id,m.meeting_id,m.confidence as case_meeting_confidence,v.base_id,v.version_id,
  v.version_label,v.title,v.access,edge.confidence as document_confidence
from public.monitor_meetings m join public.monitor_relations edge on edge.meeting_id=m.meeting_id
  and edge.kind='meeting_document' and edge.accepted
join public.monitor_versions v on v.case_id=m.case_id and v.version_id=edge.version_id;
create view public.monitor_unlinked_versions with (security_invoker=true) as
select v.* from public.monitor_versions v where not exists (
  select 1 from public.monitor_meeting_documents d where d.case_id=v.case_id and d.version_id=v.version_id
);

create view public.monitor_procedure_events with (security_invoker=true) as
select e.*,coalesce((select array_agg(r.version_id order by r.version_id) from public.monitor_relations r
  where r.event_id=e.event_id and r.accepted and r.kind='event_document'),'{}'::text[]) as versions
from monitor.procedure_event e;
create view public.monitor_access_history with (security_invoker=true) as
select coalesce(a.version_id,e.version_id) as version_id,a.edition_id,a.observed,a.source,a.url,a.locator,
  a.basis,a.access,a.strong,a.release_kind from monitor.access_observation a left join monitor.edition e using(edition_id);

create view public.monitor_evidence with (security_invoker=true) as
select kind,entity_key,source,url,locator,observed,basis,relation_id from monitor.source_observation;
create view public.monitor_run_quality with (security_invoker=true) as
select run_id,observed,measurement_day,complete,gaps from monitor.collection_run;
create view public.monitor_source_coverage with (security_invoker=true) as
with checks as (
 select c.case_id,c.source,max(r.observed) as last_attempt,
   max(r.observed) filter(where c.status in ('parsed','indexed','saved_html')) as last_success,
   (array_agg(c.status order by r.observed desc,c.position desc))[1] as latest_outcome,
   max(r.observed) filter(where c.status in ('partial','blocked','failed','download_error','extract_error')) as last_problem
 from monitor.source_check c join monitor.collection_run r using(run_id) group by c.case_id,c.source
), docs as (
 select r.case_id,o.source,count(distinct v.base_id) as bases,count(distinct v.version_id) as versions
 from public.monitor_relations r join monitor.version v using(version_id)
 join monitor.source_observation o using(relation_id) where r.kind='case_document' and r.accepted
 group by r.case_id,o.source
)
select coalesce(c.case_id,d.case_id) as case_id,coalesce(c.source,d.source) as source,
 c.last_attempt,c.last_success,c.latest_outcome,c.last_problem,coalesce(d.bases,0) as observed_bases,
 coalesce(d.versions,0) as observed_versions
from checks c full join docs d using(case_id,source);
create view public.monitor_cases with (security_invoker=true) as
select c.*, (select count(*) from public.monitor_documents d where d.case_id=c.case_id) as document_count,
  (select count(*) from public.monitor_meetings m where m.case_id=c.case_id) as observed_meetings,
  (select max(s.last_success) from public.monitor_source_coverage s where s.case_id=c.case_id) as last_success,
  coalesce((select jsonb_agg(jsonb_build_object('scheme',i.scheme,'value',i.identifier) order by i.scheme,i.identifier)
    from monitor.case_identifier i where i.case_id=c.case_id),'[]'::jsonb) as identifiers
from monitor.legislative_case c;
create view public.monitor_my_cases with (security_invoker=true) as
select c.*,w.active,w.languages,w.event_types from public.monitor_watches w join public.monitor_cases c using(case_id);

create view public.monitor_recent_changes with (security_invoker=true) as
with subjects as (
 select case_id,version_id as subject_key from public.monitor_versions
 union select case_id,base_id from public.monitor_documents
 union select v.case_id,e.edition_id from public.monitor_versions v join monitor.edition e using(version_id)
 union select case_id,meeting_id from public.monitor_meetings
 union select v.case_id,r.relation_id from monitor.relation r join public.monitor_versions v using(version_id)
)
select distinct s.case_id,c.source_row,c.event_type,c.subject_key,c.old_value,c.new_value,r.observed
from subjects s join monitor.change_event c using(subject_key) join monitor.collection_run r using(run_id);

-- Native tsquery precedence is NOT, AND, OR. Stems have weight A. Quoted phrases use
-- contiguous original lexemes with weight B, including stop words, in the same field/page.
create function monitor.compile_query(input text, config regconfig) returns tsquery
language plpgsql immutable strict parallel safe set search_path=pg_catalog as $$
declare token text; expression text := ''; operand tsquery; atom text; expect_term boolean := true;
  depth integer := 0; weight text;
begin
  if length(input)>512 then raise exception 'Search text exceeds 512 characters' using errcode='22023'; end if;
  for token in select m[1] from regexp_matches(input,'"[^"]*"|[()]|[^[:space:]()"]+|"','g') m loop
    if token = '"' then raise exception 'Unclosed quotation mark' using errcode='22023'; end if;
    if upper(token) in ('AND','OR') then
      if expect_term then raise exception 'Missing search operand' using errcode='22023'; end if;
      expression := expression || case upper(token) when 'AND' then ' & ' else ' | ' end;
      expect_term := true;
    elsif token=')' then
      if expect_term or depth=0 then raise exception 'Unexpected closing parenthesis' using errcode='22023'; end if;
      depth := depth-1; expression := expression || ')';
    else
      if not expect_term then expression := expression || ' & '; end if;
      if token='(' then
        depth := depth+1; expression := expression || '('; expect_term := true;
      elsif upper(token)='NOT' then
        expression := expression || '!'; expect_term := true;
      else
        if left(token,1)='"' then
          operand := phraseto_tsquery('simple',substr(token,2,length(token)-2)); weight := 'B';
        else
          operand := plainto_tsquery(config,token); weight := 'A';
          -- Retain standalone stop words through the literal lane.
          if numnode(operand)=0 then operand := plainto_tsquery('simple',token); weight := 'B'; end if;
        end if;
        if numnode(operand)=0 then raise exception 'Empty search term' using errcode='22023'; end if;
        atom := regexp_replace(operand::text, $re$('(?:[^'\\]|''|\\.)*')$re$, E'\\1:'||weight,'g');
        expression := expression || '(' || atom || ')'; expect_term := false;
      end if;
    end if;
  end loop;
  if expect_term or depth<>0 then raise exception 'Incomplete search expression' using errcode='22023'; end if;
  return expression::tsquery;
end $$;

create function public.monitor_search(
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
   and (p_meeting is null or exists(select 1 from public.monitor_meeting_documents d
        where d.version_id=v.version_id and d.case_id=v.case_id and d.meeting_id=p_meeting))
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
  foreach v in array array['monitor_relations','monitor_versions','monitor_editions','monitor_documents',
    'monitor_meetings','monitor_meeting_documents','monitor_unlinked_versions','monitor_source_coverage',
    'monitor_cases','monitor_my_cases','monitor_recent_changes','monitor_evidence','monitor_run_quality',
    'monitor_procedure_events','monitor_access_history'] loop
    execute format('revoke all on public.%I from public,anon,authenticated',v);
    execute format('grant select on public.%I to authenticated',v);
  end loop;
end $$;
revoke all on function public.monitor_search(text,text,text,text,date,date,text,text,integer,integer,integer,text,integer)
  from public,anon,authenticated;
grant execute on function public.monitor_search(text,text,text,text,date,date,text,text,integer,integer,integer,text,integer)
  to authenticated;
