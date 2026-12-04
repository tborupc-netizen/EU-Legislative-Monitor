-- Header processing (storage optimisation, December 2026). The collector keeps only the document
-- header of each public file: the first page, at most 4,000 characters (scripts/monitor/pdf.py
-- extract_header). The header is what public.monitor_first_pages serves (left(body, 4000) of page 1)
-- and what the web app shows with each version; it is unchanged here.
--
-- The collector publishes headers only from the same release on (scripts/backend/importer.py), also
-- before this migration is installed: until then it publishes a Danish copy that was not downloaded
-- as 'pending'. Idempotent.

-- 1. Text beyond the document header: pages after the first, and the characters after the first
--    4,000 of the first page. The page guard (check_page) protects new publications; shortening a page
--    publishes nothing new, so it is not run for this update.
delete from monitor.text_page where page_no > 1;
alter table monitor.text_page disable trigger check_page;
update monitor.text_page set body = left(body, 4000) where length(body) > 4000;
alter table monitor.text_page enable trigger check_page;
-- The freed space is returned by 20261204000600_header_text_compact.sql: a table rewrite in this
-- transaction would still have to keep the rows deleted here.

-- 2. A Danish copy that the collector did not download, because the English copy of the same version
--    and component gives the header (scripts/monitor/pdf.py NOT_NEEDED).
alter table monitor.release_file drop constraint if exists release_file_index_status_check;
alter table monitor.release_file add constraint release_file_index_status_check check (index_status in
  ('pending', 'indexed', 'partial_text', 'no_text', 'not_needed', 'download_error', 'extract_error'));
