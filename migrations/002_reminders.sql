CREATE TABLE IF NOT EXISTS reminder (
    id          BIGSERIAL PRIMARY KEY,
    task_id     BIGINT REFERENCES task(id) ON DELETE CASCADE,
    fire_at     TIMESTAMPTZ NOT NULL,
    fired_at    TIMESTAMPTZ,
    message     TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS reminder_pending_idx
    ON reminder (fire_at)
    WHERE fired_at IS NULL;

CREATE INDEX IF NOT EXISTS reminder_task_idx ON reminder (task_id);
