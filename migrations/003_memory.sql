CREATE TABLE IF NOT EXISTS memory (
    id              BIGSERIAL PRIMARY KEY,
    conversation_id TEXT,
    user_text       TEXT NOT NULL,
    reply_text      TEXT NOT NULL,
    summary         TEXT NOT NULL,
    embedding       vector(384),
    tools_used      JSONB,
    project_tags    TEXT[],
    correlation_id  TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS memory_conv_created_idx
    ON memory (conversation_id, created_at DESC);

CREATE INDEX IF NOT EXISTS memory_summary_trgm_idx
    ON memory USING gin (summary gin_trgm_ops);

CREATE INDEX IF NOT EXISTS memory_project_tags_idx
    ON memory USING gin (project_tags);

-- pgvector index: HNSW tốt cho dataset nhỏ-trung, không cần build trước.
-- Comment lại đến khi có >1000 row vì sequential scan đủ nhanh cho personal.
-- CREATE INDEX memory_embedding_hnsw_idx
--     ON memory USING hnsw (embedding vector_cosine_ops);
