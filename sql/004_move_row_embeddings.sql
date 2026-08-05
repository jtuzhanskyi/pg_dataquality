-- Move per-row embeddings off legal.lawyer into a sibling table (spec
-- 003-drop-embeddings-readable-reports): legal.lawyer keeps only descriptive attorney data,
-- while legal.lawyer_embedding_row holds the per-row vectors, joined by lawyer_id. This keeps
-- every existing pgvector cosine-distance check (Constitution Principle V) working via a join
-- instead of reading embedding columns directly off legal.lawyer.
--
-- Idempotent: safe to re-run — the CREATE/backfill/drop steps are all guarded.

CREATE TABLE IF NOT EXISTS legal.lawyer_embedding_row (
    lawyer_id                          BIGINT PRIMARY KEY REFERENCES legal.lawyer(id) ON DELETE CASCADE,
    name_embedding                      vector(384),
    firm_name_embedding                 vector(384),
    title_embedding                     vector(384),
    practice_areas_embedding            vector(384),
    office_embedding                    vector(384),
    experience_embedding                vector(384),
    representative_matters_embedding    vector(384),
    education_embedding                 vector(384),
    bar_admissions_embedding            vector(384),
    recognitions_embedding              vector(384),
    publications_embedding              vector(384),
    languages_embedding                 vector(384)
);

CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_name_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (name_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_firm_name_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (firm_name_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_title_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (title_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_practice_areas_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (practice_areas_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_office_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (office_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_experience_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (experience_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_representative_matters_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (representative_matters_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_education_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (education_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_bar_admissions_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (bar_admissions_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_recognitions_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (recognitions_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_publications_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (publications_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_lawyer_embedding_row_languages_embedding_hnsw
    ON legal.lawyer_embedding_row USING hnsw (languages_embedding vector_cosine_ops);

-- Backfill from legal.lawyer before dropping its embedding columns, so no existing embedding is
-- lost. Wrapped in a dynamic-SQL guard (rather than a plain INSERT...SELECT) because on a second
-- run the source columns will already have been dropped below, and a statically-parsed query
-- referencing a dropped column would fail to even compile; ON CONFLICT DO NOTHING additionally
-- makes the insert itself safe to repeat while the source columns still exist.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'legal' AND table_name = 'lawyer' AND column_name = 'name_embedding'
    ) THEN
        INSERT INTO legal.lawyer_embedding_row (
            lawyer_id, name_embedding, firm_name_embedding, title_embedding,
            practice_areas_embedding, office_embedding, experience_embedding,
            representative_matters_embedding, education_embedding, bar_admissions_embedding,
            recognitions_embedding, publications_embedding, languages_embedding
        )
        SELECT
            id, name_embedding, firm_name_embedding, title_embedding, practice_areas_embedding,
            office_embedding, experience_embedding, representative_matters_embedding,
            education_embedding, bar_admissions_embedding, recognitions_embedding,
            publications_embedding, languages_embedding
        FROM legal.lawyer
        ON CONFLICT (lawyer_id) DO NOTHING;
    END IF;
END $$;

-- Drop the now-migrated embedding columns (and their indexes, dropped implicitly) from
-- legal.lawyer. legal.lawyer keeps only descriptive attorney data from this point on.
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS name_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS firm_name_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS title_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS practice_areas_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS office_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS experience_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS representative_matters_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS education_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS bar_admissions_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS recognitions_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS publications_embedding;
ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS languages_embedding;

-- Reporting/quality-check view: reunites each lawyer's descriptive columns with its per-row
-- embeddings as plain sibling columns of the same row, so quality checks that need both a
-- source column (e.g. title) and its embedding (title_embedding) can reference them directly
-- with no join/correlation logic of their own — see
-- gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py.
CREATE OR REPLACE VIEW legal.lawyer_with_embeddings AS
SELECT
    l.*,
    e.name_embedding, e.firm_name_embedding, e.title_embedding, e.practice_areas_embedding,
    e.office_embedding, e.experience_embedding, e.representative_matters_embedding,
    e.education_embedding, e.bar_admissions_embedding, e.recognitions_embedding,
    e.publications_embedding, e.languages_embedding
FROM legal.lawyer l
LEFT JOIN legal.lawyer_embedding_row e ON e.lawyer_id = l.id;
