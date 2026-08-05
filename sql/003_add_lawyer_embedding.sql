-- Standalone reference-embedding corpus (spec 002-reference-embedding-quality-gate).
-- Deliberately has NO foreign key to legal.lawyer.id: this is a frozen reference sample
-- ("what good looked like" per field), not a live per-record mirror, so it survives a
-- TRUNCATE of legal.lawyer by construction (no FK to cascade through).

CREATE TABLE IF NOT EXISTS legal.lawyer_embedding (
    id         BIGSERIAL PRIMARY KEY,
    field_name TEXT NOT NULL,
    embedding  vector(384) NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_field_name
    ON legal.lawyer_embedding (field_name);

CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_embedding_hnsw
    ON legal.lawyer_embedding USING hnsw (embedding vector_cosine_ops);
