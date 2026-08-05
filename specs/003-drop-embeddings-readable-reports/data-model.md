# Data Model: Drop Stored Lawyer Embeddings and Readable Quality Reports

## Entity: `legal.lawyer` (existing, modified)

Descriptive attorney record. All non-embedding columns are unchanged by this feature.

| Column | Type | Notes |
|---|---|---|
| id | BIGSERIAL PK | unchanged |
| name | TEXT NOT NULL | unchanged |
| firm_name | TEXT NOT NULL | unchanged |
| title | TEXT NOT NULL | unchanged |
| email | TEXT NOT NULL UNIQUE | unchanged |
| office | TEXT NOT NULL | unchanged |
| practice_areas | TEXT[] NOT NULL | unchanged |
| phone | TEXT | unchanged |
| experience | TEXT | unchanged |
| representative_matters | TEXT | unchanged |
| education | TEXT | unchanged |
| bar_admissions | TEXT | unchanged |
| recognitions | TEXT | unchanged |
| publications | TEXT | unchanged |
| languages | TEXT | unchanged |
| created_at / updated_at | TIMESTAMPTZ | unchanged |
| ~~name_embedding~~ … ~~languages_embedding~~ | ~~vector(384)~~ | **REMOVED** (11 columns, moved to `legal.lawyer_embedding_row`) |

Removed columns (and their HNSW indexes), all `vector(384)`: `name_embedding`,
`firm_name_embedding`, `title_embedding`, `practice_areas_embedding`, `office_embedding`,
`experience_embedding`, `representative_matters_embedding`, `education_embedding`,
`bar_admissions_embedding`, `recognitions_embedding`, `publications_embedding`,
`languages_embedding`.

## Entity: `legal.lawyer_embedding_row` (new)

Per-row vector embeddings, one row per attorney, decoupled from the descriptive table so
`legal.lawyer` holds only source-of-record attorney data. Populated/maintained by the same
embedding-generation pipeline that previously wrote directly onto `legal.lawyer`.

| Column | Type | Notes |
|---|---|---|
| lawyer_id | BIGINT PRIMARY KEY REFERENCES legal.lawyer(id) ON DELETE CASCADE | 1:1 with a `legal.lawyer` row; cascades on delete so no orphaned embeddings |
| name_embedding | vector(384) | mirrors removed `legal.lawyer.name_embedding` |
| firm_name_embedding | vector(384) | mirrors removed column |
| title_embedding | vector(384) | mirrors removed column |
| practice_areas_embedding | vector(384) | mirrors removed column |
| office_embedding | vector(384) | mirrors removed column |
| experience_embedding | vector(384) | mirrors removed column |
| representative_matters_embedding | vector(384) | mirrors removed column |
| education_embedding | vector(384) | mirrors removed column |
| bar_admissions_embedding | vector(384) | mirrors removed column |
| recognitions_embedding | vector(384) | mirrors removed column |
| publications_embedding | vector(384) | mirrors removed column |
| languages_embedding | vector(384) | mirrors removed column |

**Indexes**: one HNSW cosine-distance index per `*_embedding` column (moved verbatim from
`legal.lawyer`), e.g. `ix_lawyer_embedding_row_name_embedding_hnsw ON legal.lawyer_embedding_row
USING hnsw (name_embedding vector_cosine_ops)`.

**Validation rules**: A column here is only ever non-null when the corresponding source column on
the joined `legal.lawyer` row is non-null (this is exactly what `embedding_text_consistency`
continues to check, now via a join instead of a same-table comparison).

**Relationships**: One `legal.lawyer` row ↔ at most one `legal.lawyer_embedding_row` row (1:1 via
`lawyer_id`). Not present for a lawyer until at least one of its embedded fields has been
generated; `ON DELETE CASCADE` means deleting a `legal.lawyer` row cleans up its embeddings
automatically.

## Entity: `legal.lawyer_embedding` (existing, unaffected)

The standalone reference corpus ("what good looked like" per field), unchanged by this feature.
Continues to be the comparison baseline `ExpectColumnEmbeddingToMatchReferenceSet` checks against;
only the *source* of the row-side embedding it compares changes (now read via
`legal.lawyer_embedding_row` instead of a `legal.lawyer.*_embedding` column).

## Entity: `legal.lawyer_with_embeddings` (new, view)

```sql
CREATE OR REPLACE VIEW legal.lawyer_with_embeddings AS
SELECT l.*, e.name_embedding, e.firm_name_embedding, ..., e.languages_embedding
FROM legal.lawyer l
LEFT JOIN legal.lawyer_embedding_row e ON e.lawyer_id = l.id;
```

A read-only view reuniting each `legal.lawyer` row with its `legal.lawyer_embedding_row` row, so
every descriptive column (e.g. `title`) and its embedding counterpart (`title_embedding`) are
plain sibling columns of the same result row. This is the batch source for
`lawyer_batch_suite`/`ExpectColumnEmbeddingToMatchReferenceSet` (`src/quality/run_batch_checks.py`)
— it lets that expectation's SQL condition reference the embedding column with a bare,
unqualified column reference (no join/correlated-subquery logic needed in the expectation
itself), while `column` stays bound to the real descriptive value for reporting purposes.
`LEFT JOIN` (not `INNER JOIN`) so a lawyer row is still visible even before any embedding for it
has been generated — needed for the structural checks (not-null, in-set, row count) that also run
against this same view.

## Entity: Quality Report / Validation Result (conceptual, GX-generated)

Not a stored table — the JSON/HTML output of a Great Expectations checkpoint run. Each failing
expectation result carries an `unexpected_index_list` (row identifiers, via
`unexpected_index_column_names = ["id", ...descriptive columns]`, unchanged) and, for
`ColumnMapExpectation`-based checks, a `partial_unexpected_list` of the literal values GX read from
the expectation's `column`.

**Change**: for `ExpectColumnEmbeddingToMatchReferenceSet`, `column` now names a descriptive text
column (e.g. `title`) instead of a `*_embedding` column, so `partial_unexpected_list` entries become
real text values (e.g. `"Definitely Not A Real Title"`-style strings) instead of 384-float vector
arrays — satisfying FR-005/FR-006/FR-007 without any change to how GX assembles the report itself.
