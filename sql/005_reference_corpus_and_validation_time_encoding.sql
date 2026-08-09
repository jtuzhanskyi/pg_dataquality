-- Replace the EAV reference-embedding corpus with a wide table, and remove the persisted
-- per-row vector table and join view (spec 006-embedding-corpus-redesign).
--
-- legal.lawyer_reference_corpus: one row = one curated reference profile. For every embedded
-- field in src.config.COLUMNS, a `<field>` TEXT column and a paired `<field>_vector` vector(384)
-- column, computed once at corpus-build time (src/build_reference_corpus.py). No FK to
-- legal.lawyer.id — deliberately decoupled, same rationale as legal.lawyer_embedding, the table
-- this replaces.
--
-- legal.lawyer_validation_vectors: a run-scoped scratch table (never persisted across runs) that
-- holds the just-computed encoding of every row/field under validation, per checkpoint run
-- (src/quality/encode_batch.py). No FK — truncated and repopulated on every run.
--
-- legal.lawyer_embedding, legal.lawyer_embedding_row, and legal.lawyer_with_embeddings are
-- dropped: no persisted per-row vector remains anywhere, and legal.lawyer is validated directly
-- with no join to a separate vector table (FR-003/FR-005).
--
-- Idempotent: safe to re-run — every step is guarded (CREATE ... IF NOT EXISTS / DROP ... IF
-- EXISTS), matching the style of sql/004_move_row_embeddings.sql.

CREATE TABLE IF NOT EXISTS legal.lawyer_reference_corpus (
    id                                  BIGSERIAL PRIMARY KEY,
    name                                TEXT,
    name_vector                         vector(384),
    firm_name                           TEXT,
    firm_name_vector                    vector(384),
    title                               TEXT,
    title_vector                        vector(384),
    office                              TEXT,
    office_vector                       vector(384),
    practice_areas                      TEXT,
    practice_areas_vector               vector(384),
    experience                          TEXT,
    experience_vector                   vector(384),
    representative_matters              TEXT,
    representative_matters_vector       vector(384),
    education                           TEXT,
    education_vector                    vector(384),
    bar_admissions                      TEXT,
    bar_admissions_vector               vector(384),
    recognitions                        TEXT,
    recognitions_vector                 vector(384),
    publications                        TEXT,
    publications_vector                 vector(384),
    languages                           TEXT,
    languages_vector                    vector(384),
    curated_by                          TEXT NOT NULL,
    approved_at                         TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Deliberately no vector index (research.md R2 — argmin classification is a full aggregate over
-- every corpus row, never a top-k lookup) and no FK to legal.lawyer.id.

CREATE TABLE IF NOT EXISTS legal.lawyer_validation_vectors (
    lawyer_id   BIGINT NOT NULL,
    field_name  TEXT NOT NULL,
    vector      vector(384) NOT NULL
);
-- No FK, no primary key: this is a scratch table, truncated and repopulated within a single
-- checkpoint run (src/quality/encode_batch.py) and never relied upon across runs.

DROP VIEW IF EXISTS legal.lawyer_with_embeddings;
DROP TABLE IF EXISTS legal.lawyer_embedding_row;
DROP TABLE IF EXISTS legal.lawyer_embedding;
