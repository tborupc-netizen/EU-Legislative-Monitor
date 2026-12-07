-- Direct links to public multilingual files in the Austrian Parliament's EU database (7 December 2026).
--
-- Migration 20261203000100 exposes the address of the PDF that an item page lists only for a public
-- English copy (language observation {version}@en). A copy that the database gives as "mehrsprachig"
-- (one file in several languages, for example the Council's transmission of a national parliament's
-- opinion, ST 16880/26) has no language observation, so the site linked only to its item page. The
-- Austrian adapter now keeps that address on the version observation of the copy: payload at_file_link
-- with at_file_language 'mul' (ISO 639-2: multiple languages). The collector never requests the file,
-- and it is not a release file, so nothing is downloaded or indexed.
--
-- The generated column file_link is replaced. It is now also set for such a version observation (marked
-- PUBLIC in the same observation), and for both kinds only while the same observation says that the
-- file is shown (at_file_shown). The collector keeps earlier payload values when a later observation
-- omits them, so a file that is later withdrawn would otherwise keep its link. Replacing a stored
-- generated column rewrites monitor.source_observation once, as 20261203000100 did. The column keeps
-- its name and its grant; authenticated still cannot read payload. The view keeps its name, columns and
-- grants; its language is 'en' (latest observation per English copy, as before) or 'mul' (latest
-- observation per version and item page).
drop view public.monitor_source_files;
-- PostgreSQL keeps a dropped column's privileges in pg_attribute; revoked first, so that the schema
-- verification (scripts/supabase_install.py) sees no grant on the dropped column.
revoke select(file_link) on monitor.source_observation from authenticated;
alter table monitor.source_observation drop column file_link;
alter table monitor.source_observation
  add column file_link text generated always as (
    case
      when source = 'parlament_at' and payload->>'access' = 'public' and payload->>'at_file_shown' = 'true'
        and payload->>'at_file_link' ~ '^https://www\.parlament\.gv\.at/dokument/[A-Z]+/EU/[0-9]+/[A-Za-z0-9_.-]+\.pdf$'
        and (
          (kind = 'language' and entity_key like '%@en' and payload->>'language' = 'en')
          or (kind = 'version' and payload->>'at_file_language' = 'mul' and payload->>'at_marking' = 'PUBLIC')
        )
      then payload->>'at_file_link'
    end
  ) stored;
grant select(file_link) on monitor.source_observation to authenticated;

create view public.monitor_source_files with (security_invoker=true) as
select entity_key, split_part(entity_key, '@', 1) as version_id, 'en'::text as language,
  file_link as url, url as source_page, observed
from (
  select distinct on (entity_key) entity_key, file_link, url, observed
  from monitor.source_observation
  where kind = 'language' and source = 'parlament_at' and entity_key like '%@en'
  order by entity_key, observed desc
) english
where file_link is not null
union all
-- A version has a version observation per item page (one per language copy); only the multilingual
-- copy's page can carry the link, so the latest observation is taken per page.
select entity_key, entity_key as version_id, 'mul'::text as language,
  file_link as url, url as source_page, observed
from (
  select distinct on (entity_key, url) entity_key, file_link, url, observed
  from monitor.source_observation
  where kind = 'version' and source = 'parlament_at'
  order by entity_key, url, observed desc
) multilingual
where file_link is not null;

revoke all on public.monitor_source_files from public, anon, authenticated;
grant select on public.monitor_source_files to authenticated;
