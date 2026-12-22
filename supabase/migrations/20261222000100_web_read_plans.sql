-- Preserve the invoker views and review semantics. The lateral latest-review filter in
-- monitor_relations made the planner estimate one accepted relation, causing millions of
-- rejected nested-loop pairs on large cases. Reuse the accepted relation view already used
-- by monitor_meeting_block_documents and the case edition/header views.
create or replace view public.monitor_versions with (security_invoker=true) as
select r.case_id, d.base_id, d.series, d.number, d.year, v.version_id, v.version_label,
  coalesce(v.title,(select e.title from monitor.edition e where e.version_id=v.version_id and e.title is not null
    order by (e.language='en') desc,(e.language='da') desc,e.language limit 1)) as title,
  v.category, v.document_date, v.access, v.access_observed, v.source_url, r.confidence, v.subject_label,
  v.markings
from monitor.accepted_relations r join monitor.version v using(version_id) join monitor.document d using(base_id)
where r.kind='case_document';

create or replace view public.monitor_meetings with (security_invoker=true) as
select r.case_id,m.*,r.confidence,case when m.status='cancelled' then 'cancelled'
  when m.meeting_date is null then 'undated'
  when m.meeting_date < (now() at time zone 'Europe/Copenhagen')::date then 'past'
  else 'upcoming_or_today' end as timing
from monitor.accepted_relations r join monitor.meeting m using(meeting_id)
where r.kind='case_meeting';

create or replace view public.monitor_meeting_registrations with (security_invoker=true) as
select m.case_id, m.meeting_id, m.meeting_date,
  case when m.details->>'end_date' ~ '^\d{4}-\d{2}-\d{2}$' then (m.details->>'end_date')::date end as end_date,
  coalesce(nullif(btrim(m.body),''),m.title) as body_name,
  normalized.body_family,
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
from public.monitor_meetings m
cross join lateral (
  -- Keep the normalizer out of the parent window partition and aggregate expressions. This also
  -- lets PostgreSQL memoize the result for registrations sharing a body name.
  select monitor.body_family(coalesce(nullif(btrim(m.body),''),m.title)) as body_family
  offset 0
) normalized;

