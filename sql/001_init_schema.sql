-- Lawyer directory schema + pgvector embeddings.
-- Idempotent: safe to re-run against a fresh database.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS legal;

CREATE TABLE IF NOT EXISTS legal.lawyer (
    id                      BIGSERIAL PRIMARY KEY,

    -- Required core attributes (FR-002)
    name                    TEXT NOT NULL,
    firm_name               TEXT NOT NULL,
    title                   TEXT NOT NULL,
    email                   TEXT NOT NULL UNIQUE,
    office                  TEXT NOT NULL,

    -- Optional attributes
    practice_areas          TEXT[] NOT NULL DEFAULT '{}',
    phone                   TEXT,
    experience              TEXT,
    representative_matters  TEXT,
    education               TEXT,
    bar_admissions          TEXT,
    recognitions            TEXT,
    publications            TEXT,

    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Per-column semantic embeddings (384-dim: sentence-transformers all-MiniLM-L6-v2)
    name_embedding                    vector(384),
    firm_name_embedding               vector(384),
    title_embedding                   vector(384),
    practice_areas_embedding          vector(384),
    office_embedding                  vector(384),
    experience_embedding              vector(384),
    representative_matters_embedding  vector(384),
    education_embedding               vector(384),
    bar_admissions_embedding          vector(384),
    recognitions_embedding            vector(384),
    publications_embedding            vector(384)
);

CREATE INDEX IF NOT EXISTS ix_lawyer_firm_name ON legal.lawyer (firm_name);

-- HNSW indexes for cosine-distance similarity search (pgvector recommended ANN index type).
CREATE INDEX IF NOT EXISTS ix_lawyer_name_embedding_hnsw
    ON legal.lawyer USING hnsw (name_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_firm_name_embedding_hnsw
    ON legal.lawyer USING hnsw (firm_name_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_title_embedding_hnsw
    ON legal.lawyer USING hnsw (title_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_practice_areas_embedding_hnsw
    ON legal.lawyer USING hnsw (practice_areas_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_office_embedding_hnsw
    ON legal.lawyer USING hnsw (office_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_experience_embedding_hnsw
    ON legal.lawyer USING hnsw (experience_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_representative_matters_embedding_hnsw
    ON legal.lawyer USING hnsw (representative_matters_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_education_embedding_hnsw
    ON legal.lawyer USING hnsw (education_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_bar_admissions_embedding_hnsw
    ON legal.lawyer USING hnsw (bar_admissions_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_recognitions_embedding_hnsw
    ON legal.lawyer USING hnsw (recognitions_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_publications_embedding_hnsw
    ON legal.lawyer USING hnsw (publications_embedding vector_cosine_ops);
