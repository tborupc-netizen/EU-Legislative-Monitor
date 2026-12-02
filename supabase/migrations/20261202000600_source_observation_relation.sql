-- Phase 6E/7A: evidence lookups per relation.
--
-- Views such as public.monitor_my_cases join monitor.source_observation on the generated column
-- relation_id, which had no index. After the phase 6E acceptance collection (five cases, 50,700
-- observations) the overview's source summary scanned the whole table once per relation and took
-- 18 s for a user with five cases, beyond the authenticated role's 8 s statement timeout. With this
-- index the same query took 3 ms. Additive: one index, no change to data or privileges.
create index if not exists source_observation_relation
  on monitor.source_observation (relation_id)
  where relation_id is not null;
