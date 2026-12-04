-- The web app no longer has a global full-text search (storage optimisation, December 2026). This
-- migration removes the search function and the objects that only it used. Nothing else reads them:
-- the case pages, document and topic filters, version views and titles use other views, and
-- public.monitor_first_pages reads monitor.text_page.body, which stays.
--
-- Roll-out: merge the code first (the web app without the search page, and the collector that no
-- longer writes monitor.search_metadata), then install this migration. The collector before this
-- change writes monitor.search_metadata and is not compatible with it; see
-- docs/storage-optimization.md for the order and the rollback. Idempotent.
drop function if exists public.monitor_search(text, text, text, text, date, date, text, text, integer, integer,
  integer, text, integer);
drop function if exists monitor.compile_query(text, regconfig);
drop table if exists monitor.search_metadata;
-- The generated tsvector column carries the two GIN indexes page_da_fts and page_en_fts.
alter table monitor.text_page drop column if exists search_vector;
drop function if exists monitor.search_vector(regconfig, text);
drop function if exists monitor.lang_config(text);
-- The search terms per version (identifiers, title, category, register fields). Only the search read
-- them; the version's own columns keep every value.
alter table monitor.version drop column if exists metadata;
