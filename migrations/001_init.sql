CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS task (
    id           BIGSERIAL PRIMARY KEY,
    title        TEXT NOT NULL,
    description  TEXT,
    status       TEXT NOT NULL DEFAULT 'todo',
    priority     TEXT NOT NULL DEFAULT 'med',
    deadline     TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    project      TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS task_status_idx   ON task (status);
CREATE INDEX IF NOT EXISTS task_deadline_idx ON task (deadline) WHERE deadline IS NOT NULL;
CREATE INDEX IF NOT EXISTS task_project_idx  ON task (project)  WHERE project  IS NOT NULL;

CREATE TABLE IF NOT EXISTS note (
    id         BIGSERIAL PRIMARY KEY,
    task_id    BIGINT REFERENCES task(id) ON DELETE CASCADE,
    content    TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS note_task_idx ON note (task_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id              BIGSERIAL PRIMARY KEY,
    tool            TEXT NOT NULL,
    args_json       JSONB,
    result_json     JSONB,
    error_message   TEXT,
    duration_ms     INTEGER,
    correlation_id  TEXT,
    source          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS audit_tool_created_idx ON audit_log (tool, created_at DESC);
CREATE INDEX IF NOT EXISTS audit_corr_idx         ON audit_log (correlation_id);

CREATE OR REPLACE FUNCTION touch_updated_at() RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS task_touch_updated_at ON task;
CREATE TRIGGER task_touch_updated_at
    BEFORE UPDATE ON task
    FOR EACH ROW
    EXECUTE FUNCTION touch_updated_at();
