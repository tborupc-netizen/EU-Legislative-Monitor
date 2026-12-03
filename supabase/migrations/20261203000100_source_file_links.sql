-- Phase 7A: direct links to public English files in the Austrian Parliament's EU database.
--
-- The Austrian adapter keeps, for a public English copy only, the address of the PDF that the item
-- page lists (payload field at_file_link of a language observation). The file is never requested by
-- the collector and is not a release file, so nothing is downloaded or indexed. The site links to it.
--
-- The authenticated role may read only selected columns of monitor.source_observation, not payload.
-- A generated column therefore exposes exactly the checked link and nothing else of the payload: it is
-- set only for a parlament_at language observation of an English copy marked public whose address is a
-- PDF under https://www.parlament.gv.at/dokument/. German copies and every other source give null.
alter table monitor.source_observation
  add column file_link text generated always as (
    case
      when kind = 'language' and source = 'parlament_at' and entity_key like '%@en'
        and payload->>'language' = 'en' and payload->>'access' = 'public'
        and payload->>'at_file_link' ~ '^https://www\.parlament\.gv\.at/dokument/[A-Z]+/EU/[0-9]+/[A-Za-z0-9_.-]+\.pdf$'
      then payload->>'at_file_link'
    end
  ) stored;
grant select(file_link) on monitor.source_observation to authenticated;

-- The link of the latest observation per English copy: a copy whose latest observation carries no
-- link (no longer public, no longer listed) has none. One row per version.
create view public.monitor_source_files with (security_invoker=true) as
select entity_key, split_part(entity_key, '@', 1) as version_id, 'en'::text as language,
  file_link as url, url as source_page, observed
from (
  select distinct on (entity_key) entity_key, file_link, url, observed
  from monitor.source_observation
  where kind = 'language' and source = 'parlament_at' and entity_key like '%@en'
  order by entity_key, observed desc
) latest
where file_link is not null;

revoke all on public.monitor_source_files from public, anon, authenticated;
grant select on public.monitor_source_files to authenticated;
