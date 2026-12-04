-- Incremental RSS projection (December 2026). The daily run used to read the whole retained RSS
-- archive every day. It now reads only what changed since the run whose checkpoint it continues
-- (scripts/backend/rss_inbox.py). change_xid is the transaction that last changed what the daily run
-- reads from a row. The run stores the snapshot it read with (pg_current_snapshot) in its checkpoint;
-- the next run reads the rows whose change_xid that snapshot did not see. Unlike a timestamp or a
-- sequence number this does not depend on commit order: a poll that started before the snapshot and
-- committed after it is not visible in the snapshot, so its rows are read by the next run.
--
-- Triggers keep the marker, so the poller and any other writer need no changes:
-- - a new appearance or index row gets the inserting transaction;
-- - an index row gets the updating transaction when its subject, link, access or source time
--   changes (a poll that only extends last_seen does not count), and closing an appearance
--   (closed_at) does not count;
-- - when the last retained appearance of a channel and GUID is deleted (365 days after it left the
--   feed), its index rows get the deleting transaction: from then on the daily run reads the item from
--   the compact index.
-- Existing rows get this migration's transaction. The first run after it reads the whole archive
-- once, as before, because its checkpoint has no snapshot yet. Grants and row level security are
-- unchanged; the trigger functions run with the rights of the writer (monitor_collector).

alter table monitor.rss_appearance add column change_xid xid8 not null default pg_current_xact_id();
alter table monitor.rss_document_index add column change_xid xid8 not null default pg_current_xact_id();
-- The daily run finds the changed rows through these indexes instead of reading both tables in full. On
-- a synthetic 2-year archive they took 1.8 MB and 3.3 MB and cut the blocks read for the changes from
-- about 27,600 to 6,100 (docs/storage-optimization.md).
create index rss_appearance_change on monitor.rss_appearance(change_xid);
create index rss_index_change on monitor.rss_document_index(change_xid);
-- When a case gains or loses a base document (most production runs link new documents to cases), the
-- run reads every retained item of that base document. Without this index that lookup read the whole
-- table: on the synthetic 2-year archive 16,780 blocks and 60 ms; with it 16 blocks, for 6.8 MB.
create index rss_index_base on monitor.rss_document_index
  ((split_part(version_key, ' ', 1) || ' ' || split_part(version_key, ' ', 2)));

create function monitor.rss_appearance_marker() returns trigger language plpgsql set search_path='' as $$
begin
  if tg_op = 'INSERT' or new.change_xid is distinct from old.change_xid
     or (new.channel, new.guid, new.first_seen, new.digest)
        is distinct from (old.channel, old.guid, old.first_seen, old.digest) then
    new.change_xid := pg_catalog.pg_current_xact_id();
  end if;
  return new;
end $$;
create trigger rss_appearance_marker before insert or update on monitor.rss_appearance
  for each row execute function monitor.rss_appearance_marker();

create function monitor.rss_index_marker() returns trigger language plpgsql set search_path='' as $$
begin
  if tg_op = 'INSERT' or new.change_xid is distinct from old.change_xid
     or (new.channel, new.guid, new.version_key, new.subject, new.link, new.access, new.source_time, new.first_seen)
        is distinct from
        (old.channel, old.guid, old.version_key, old.subject, old.link, old.access, old.source_time, old.first_seen) then
    new.change_xid := pg_catalog.pg_current_xact_id();
  end if;
  return new;
end $$;
create trigger rss_index_marker before insert or update on monitor.rss_document_index
  for each row execute function monitor.rss_index_marker();

create function monitor.rss_appearance_removed() returns trigger language plpgsql set search_path='' as $$
begin
  update monitor.rss_document_index i set change_xid = pg_catalog.pg_current_xact_id()
  from (select distinct channel, guid from removed) r
  where i.channel = r.channel and i.guid = r.guid
    and not exists (select from monitor.rss_appearance a where a.channel = i.channel and a.guid = i.guid);
  return null;
end $$;
create trigger rss_appearance_removed after delete on monitor.rss_appearance
  referencing old table as removed for each statement execute function monitor.rss_appearance_removed();

-- The review of a new, reopened or changed case against the whole retained archive is spread over
-- runs and published to monitor.collection_queue (source 'rss_archive'), like the Austrian queue. The
-- view keeps its columns and adds the rows read and the rows to read, so Kildestatus can show how far
-- the review has come.
create or replace view public.monitor_history_status with (security_invoker=true) as
select case_id, source, count(*)::integer as tasks,
  count(*) filter (where state='complete')::integer as complete_tasks,
  count(*) filter (where state in ('planned','partial'))::integer as open_searches,
  count(*) filter (where state='results_incomplete')::integer as incomplete_searches,
  count(*) filter (where state='items_pending')::integer as searches_with_open_items,
  coalesce(sum(open_items),0)::integer as open_items, coalesce(sum(failed_items),0)::integer as failed_items,
  (coalesce(sum(open_items),0)=0 and bool_and(state='complete' or (reason='current' and results_complete is not null)))
    as complete,
  max(updated) as updated,
  coalesce(sum(row_count),0)::integer as row_count, sum(total)::integer as total
from monitor.collection_queue group by case_id, source;
