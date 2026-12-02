-- SYNTHETIC load fixture for disposable test databases only (phase 6E/7A acceptance, section 13.1).
-- One invented case, 2099/0001(COD), with 1,000 base documents, 3,000 versions, 1,500 meeting
-- registrations on 600 dates and 3,000 meeting-document relations. Every title says "Syntetisk".
-- Numbers and dates are invented; nothing here describes a real document or meeting.
do $$
declare c text := '2099/0001(COD)';
begin
  if exists(select from monitor.legislative_case where case_id=c) then return; end if;
  insert into monitor.legislative_case(case_id,title,short_title,details)
    values (c,'Syntetisk belastningssag (testdata)','Syntetisk belastning','{"synthetic":true}');
  insert into monitor.case_identifier values (c,'procedure',c);
  insert into monitor.council_body values ('Working Party on Synthetic Load'),('Coreper I') on conflict do nothing;
  -- 1,000 base documents: 600 WK, 300 ST, 100 CM.
  insert into monitor.document(base_id,institution,series,number,year)
  select s||' '||(90000+n)||'/2099','Council',s,90000+n,2099
  from generate_series(1,1000) n, lateral (select case when n<=600 then 'WK' when n<=900 then 'ST' else 'CM' end s) x;
  -- Three versions each: INIT, REV 1 and REV 1 ADD 1.
  insert into monitor.version(version_id,base_id,version_label,title,document_date,access)
  select d.base_id||' '||l,d.base_id,l,'Syntetisk dokument '||d.number||' '||l,
         date '2099-01-01' + ((d.number*7) % 700),
         (case when d.series='ST' and l='INIT' then 'public' else 'unknown' end)::monitor.disclosure
  from monitor.document d, unnest(array['INIT','REV 1','REV 1 ADD 1']) l where d.year=2099;
  insert into monitor.relation(relation_id,kind,case_id,version_id,automatic_confidence)
  select json_build_array('case_document',c,v.version_id)::text,'case_document',c,v.version_id,
         (case when d.series='WK' and d.number % 5=0 then 'probable' else 'confirmed' end)::monitor.confidence
  from monitor.version v join monitor.document d using(base_id) where d.year=2099;
  -- 1,500 registrations on 600 dates: every date has a working-party registration, every second date
  -- a second source for the same treatment and every fourth date a Coreper registration.
  insert into monitor.meeting(meeting_id,body,meeting_date,title,status,meeting_number,details)
  select 'synthetic:'||n,
         case when n<=900 then 'Working Party on Synthetic Load' else 'Coreper I' end,
         date '2099-01-05' + (case when n<=600 then n when n<=900 then (n-600)*2 else (n-900)*4 end),
         case when n<=600 then 'Working Party on Synthetic Load' when n<=900 then 'WP on Synthetic Load'
              else 'Coreper 1 - Permanent Representatives Committee' end,
         null, null, '{"synthetic":true}'::jsonb
  from generate_series(1,1500) n;
  insert into monitor.relation(relation_id,kind,case_id,meeting_id,automatic_confidence)
  select json_build_array('case_meeting',c,m.meeting_id)::text,'case_meeting',c,m.meeting_id,
         (case when split_part(m.meeting_id,':',2)::int between 601 and 900 then 'possible' else 'confirmed' end)::monitor.confidence
  from monitor.meeting m where m.meeting_id like 'synthetic:%';
  insert into monitor.source_observation(kind,entity_key,source,url,locator,observed,basis,payload)
  select 'meeting',m.meeting_id,case when split_part(m.meeting_id,':',2)::int<=600 then 'meeting' else 'rss' end,
         'https://example.invalid/synthetic','x',now(),'Synthetic registration','{}'::jsonb
  from monitor.meeting m where m.meeting_id like 'synthetic:%';
  -- 3,000 meeting-document relations: two versions on every registration of the first 1,500.
  insert into monitor.relation(relation_id,kind,meeting_id,version_id,automatic_confidence)
  select distinct on (m.meeting_id,v.version_id)
         json_build_array('meeting_document',m.meeting_id,v.version_id)::text,'meeting_document',m.meeting_id,v.version_id,'confirmed'
  from generate_series(1,1500) n
  join monitor.meeting m on m.meeting_id='synthetic:'||n
  cross join lateral (values ('WK '||(90000+((n*3) % 600)+1)||'/2099 INIT'),
                             ('ST '||(90000+((n*7) % 300)+601)||'/2099 REV 1')) v(version_id)
  on conflict do nothing;
end $$;
