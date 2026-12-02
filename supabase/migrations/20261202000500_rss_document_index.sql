-- Phase 6E: compact long-term RSS document metadata. The phase 6C archive keeps full feed items for
-- 365 days after they leave a feed. This index keeps one small row per channel, GUID and version
-- (subject, link, access, source time, first and last observation) without expiry, so that a case
-- added years later can still be matched against older Council documents. Private like the archive.
CREATE TABLE monitor.rss_document_index (
    channel text NOT NULL,
    guid text NOT NULL,
    version_key text NOT NULL,
    subject text CHECK (length(subject) <= 600),
    link text CHECK (length(link) <= 400),
    access text,
    source_time text,
    first_seen timestamptz NOT NULL,
    last_seen timestamptz NOT NULL CHECK (last_seen >= first_seen),
    PRIMARY KEY (channel, guid, version_key)
);
CREATE INDEX rss_index_version ON monitor.rss_document_index(version_key);
ALTER TABLE monitor.rss_document_index ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON monitor.rss_document_index FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON monitor.rss_document_index TO monitor_collector;
CREATE POLICY collector_all ON monitor.rss_document_index FOR ALL TO monitor_collector USING (true) WITH CHECK (true);
-- Existing archive items are copied once, so the index starts with everything already retained.
INSERT INTO monitor.rss_document_index
SELECT a.channel, a.guid, p.item->>'version', left(coalesce(p.item->'fields'->'description'->>0, ''), 600),
       left(coalesce(p.item->'fields'->'link'->>0, ''), 400), p.item->>'access', p.item->>'source_time',
       min(a.first_seen), max(coalesce(a.closed_at, a.first_seen))
FROM monitor.rss_appearance a JOIN monitor.rss_payload p USING(digest)
WHERE coalesce(p.item->>'version','') <> ''
GROUP BY 1,2,3,4,5,6,7
ON CONFLICT DO NOTHING;
