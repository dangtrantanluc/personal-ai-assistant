CREATE TABLE IF NOT EXISTS google_creds (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    refresh_token   TEXT NOT NULL,
    access_token    TEXT,
    token_expiry    TIMESTAMPTZ,
    email           TEXT,
    scopes          TEXT[],
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS google_creds_touch_updated_at ON google_creds;
CREATE TRIGGER google_creds_touch_updated_at
    BEFORE UPDATE ON google_creds
    FOR EACH ROW
    EXECUTE FUNCTION touch_updated_at();
