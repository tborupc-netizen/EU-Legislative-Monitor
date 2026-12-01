-- Private RSS inbox. Only the daily publisher writes production checkpoints.
CREATE TABLE monitor.rss_payload (
    digest text PRIMARY KEY CHECK (length(digest) = 64),
    item jsonb NOT NULL CHECK (jsonb_typeof(item) = 'object')
);
CREATE TABLE monitor.rss_window (
    channel text PRIMARY KEY,
    observed timestamptz NOT NULL,
    members jsonb NOT NULL CHECK (jsonb_typeof(members) = 'object')
);
CREATE TABLE monitor.rss_appearance (
    channel text NOT NULL,
    guid text NOT NULL,
    first_seen timestamptz NOT NULL,
    closed_at timestamptz CHECK (closed_at >= first_seen),
    digest text NOT NULL REFERENCES monitor.rss_payload,
    PRIMARY KEY (channel, guid, first_seen)
);
CREATE UNIQUE INDEX rss_open ON monitor.rss_appearance(channel, guid) WHERE closed_at IS NULL;
CREATE INDEX rss_appearance_digest ON monitor.rss_appearance(digest);
CREATE INDEX rss_closed ON monitor.rss_appearance(closed_at) WHERE closed_at IS NOT NULL;
CREATE TABLE monitor.rss_poll (
    channel text NOT NULL,
    observed timestamptz NOT NULL,
    entries integer CHECK (entries >= 0),
    overlap integer CHECK (overlap >= 0),
    changed integer CHECK (changed >= 0),
    issue text,
    PRIMARY KEY (channel, observed)
);
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['rss_payload','rss_window','rss_appearance','rss_poll'] LOOP
        EXECUTE format('ALTER TABLE monitor.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('REVOKE ALL ON monitor.%I FROM PUBLIC, anon, authenticated', t);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON monitor.%I TO monitor_collector', t);
        EXECUTE format('CREATE POLICY collector_all ON monitor.%I FOR ALL TO monitor_collector USING (true) WITH CHECK (true)', t);
    END LOOP;
END $$;
