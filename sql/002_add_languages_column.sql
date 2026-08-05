-- Extensibility proof (FR-012 / SC-005 / Constitution Principle IV): adding one attribute
-- requires exactly one config.py entry (already added: "languages") + this one migration.
-- No changes to generate_embeddings.py or quality/suite.py were needed for this addition.

ALTER TABLE legal.lawyer ADD COLUMN IF NOT EXISTS languages TEXT;
ALTER TABLE legal.lawyer ADD COLUMN IF NOT EXISTS languages_embedding vector(384);

CREATE INDEX IF NOT EXISTS ix_lawyer_languages_embedding_hnsw
    ON legal.lawyer USING hnsw (languages_embedding vector_cosine_ops);
