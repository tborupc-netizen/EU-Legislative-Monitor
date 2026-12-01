-- Phase 7: the first page of each published file, so the web app can show the Council heading
-- (document kind, sender, recipient and subject). Read-only; the existing row-level security on
-- release files and text pages decides what a user can read. No data is changed.
create view public.monitor_first_pages with (security_invoker=true) as
select e.version_id, f.language, f.component, left(p.body, 4000) as body
from monitor.text_page p
join monitor.release_file f on f.file_id=p.file_id and f.active
join monitor.edition e on e.edition_id=f.edition_id
where p.page_no=1;
revoke all on public.monitor_first_pages from public,anon,authenticated;
grant select on public.monitor_first_pages to authenticated;
