-- Return the space freed by 20261204000400_remove_search.sql and 20261204000500_header_text.sql to the
-- database now, instead of leaving it for later rows. `supabase db push` runs each migration in its own
-- transaction, so their deletions and dropped columns are committed when this one starts. VACUUM FULL
-- is not allowed in a migration's transaction; CLUSTER on a named table is. It rewrites the table, its
-- TOAST table and its indexes under a brief exclusive lock; both tables are small. Rows that an older,
-- still open transaction can see are kept and freed by autovacuum later. Idempotent.
cluster monitor.text_page using text_page_pkey;
-- The dropped column monitor.version.metadata stays in the rows until they are rewritten.
cluster monitor.version using version_pkey;
