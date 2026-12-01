-- Phase 6A: the coverage views (monitor_source_coverage, and through it monitor_cases and
-- monitor_my_cases) join monitor.source_observation on relation_id for every case relation.
-- Without an index each relation scanned the whole table, which grows with every collection run.
-- Measured on the phase 1B checkpoint: 32-37 ms per query before, 2-3 ms after.
create index source_observation_relation on monitor.source_observation(relation_id)
  where relation_id is not null;
