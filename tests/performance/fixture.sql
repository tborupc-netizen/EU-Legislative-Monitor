-- Additional synthetic metadata for the phase 6E load case. Run after tests/phase3/load_fixture.sql
-- on a disposable database only. It adds plausible edition fan-out and header sizes without PDFs.
insert into monitor.edition(edition_id, version_id, language, access)
select v.version_id || '@' || lang, v.version_id, lang, v.access
from monitor.version v join monitor.document d using(base_id)
cross join unnest(array['da','en','de','fr']) lang
where d.year=2099
on conflict do nothing;

insert into monitor.release_file(file_id,edition_id,language,component,url,release_kind,active,index_status)
select edition_id || ':main', edition_id, e.language, 'main',
       'https://data.consilium.europa.eu/doc/document/ST-' || d.number || '-2099-INIT/' || e.language || '/pdf',
       'full', true, 'indexed'
from monitor.edition e join monitor.version v using(version_id) join monitor.document d using(base_id)
where d.year=2099 and e.access='public' and e.language in ('da','en') and d.number % 5 <> 0
on conflict do nothing;

insert into monitor.text_page(file_id,language,page_no,body)
select f.file_id,f.language,1,'From: Synthetic team' || chr(10) || 'To: Synthetic members' || chr(10)
  || 'Subject: Syntetisk dagsorden' || chr(10) || repeat(' Syntetisk testtekst.',140)
from monitor.release_file f join monitor.edition e using(edition_id)
join monitor.version v using(version_id) join monitor.document d using(base_id)
where d.year=2099
on conflict do nothing;

insert into monitor.source_observation(kind,entity_key,source,url,locator,observed,basis,payload)
select 'version',v.version_id,'parlament_at','https://www.parlament.gv.at/gegenstand/XXVIII/EU/' || d.number,
  'synthetic',now(),'Synthetic document metadata','{}'::jsonb
from monitor.version v join monitor.document d using(base_id)
where d.year=2099 and v.access='public' and d.number % 5 = 0
on conflict do nothing;

-- Multiple cards and per-user settings on the menu routes, without taking dependencies on artifacts.
insert into monitor.legislative_case(case_id,title,short_title)
select '2098/' || lpad(n::text,4,'0') || '(COD)', 'Syntetisk testsag ' || n, 'Testsag ' || n
from generate_series(1,9) n on conflict do nothing;

analyze monitor.legislative_case, monitor.relation, monitor.meeting, monitor.version, monitor.document,
  monitor.release_file, monitor.edition, monitor.text_page, monitor.source_observation;
