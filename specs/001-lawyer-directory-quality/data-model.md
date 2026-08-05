# Phase 1 Data Model: Lawyer Directory Data Quality Service

## Entity: Lawyer

Maps to table `legal.lawyer`. One row per attorney profile (spec: Key Entities, FR-001–FR-003).

| Field | Type | Nullability | Validation rule | Source requirement |
|---|---|---|---|---|
| `id` | `BIGSERIAL PK` | not null | auto-generated | — |
| `name` | `TEXT` | **NOT NULL** | non-empty | FR-002 |
| `firm_name` | `TEXT` | **NOT NULL** | non-empty | FR-002 |
| `title` | `TEXT` | **NOT NULL** | one of a known title set (e.g. Partner, Associate, Of Counsel, Counsel) | FR-002 |
| `practice_areas` | `TEXT[]` | NOT NULL, may be empty array | multi-value; each element non-empty | FR-001 |
| `email` | `TEXT` | **NOT NULL, UNIQUE** | matches basic email format regex | FR-002, FR-003 |
| `phone` | `TEXT` | nullable | — | FR-001 |
| `office` | `TEXT` | **NOT NULL** | non-empty (city name) | FR-002 |
| `experience` | `TEXT` | nullable | freeform narrative | FR-001 |
| `representative_matters` | `TEXT` | nullable | freeform narrative | FR-001 |
| `education` | `TEXT` | nullable | freeform | FR-001 |
| `bar_admissions` | `TEXT` | nullable | freeform | FR-001 |
| `recognitions` | `TEXT` | nullable | freeform | FR-001 |
| `publications` | `TEXT` | nullable | freeform | FR-001 |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` | — | — |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` | — | — |

### Embedding columns (semantic representation, FR-007)

One `vector(384)` column per descriptive attribute listed as semantically comparable. Array
field `practice_areas` is joined into a single string (comma-separated) before embedding.

`name_embedding, firm_name_embedding, title_embedding, practice_areas_embedding,
office_embedding, experience_embedding, representative_matters_embedding, education_embedding,
bar_admissions_embedding, recognitions_embedding, publications_embedding`

Each has an `hnsw (... vector_cosine_ops)` index (see research.md → Vector indexing strategy).

**Consistency rule (FR-007, User Story 3 Acceptance Scenario 3)**: for every embedded column
`X`, `X IS NOT NULL` must equal `X_embedding IS NOT NULL` for every row — i.e., a value exists
iff its semantic representation exists.

## Entity: Data Quality Check Run

Not a persisted table — a conceptual entity representing one execution of the Great
Expectations checkpoint (FR-009–FR-011). Produced artifacts:
- Overall pass/fail boolean (checkpoint success).
- Per-expectation result (which of the structural + similarity checks passed/failed, and on
  which rows where applicable).
- A GX Data Docs HTML report as the durable record of the run.

## Entity: Similarity Flag

Not persisted — a derived finding surfaced only within a Data Quality Check Run's results
(FR-008, User Story 3). Conceptually: `(row_a_id, row_b_id, column, cosine_similarity)` for the
near-duplicate check, or `(row_id, column, reason)` for the null-consistency/outlier checks.

## Validation Rules Summary (maps to Great Expectations suite)

**Structural (standard GX expectations)**:
1. `expect_column_values_to_not_be_null` — name, firm_name, title, email, office.
2. `expect_column_values_to_be_unique` — email.
3. `expect_column_values_to_match_regex` — email, basic format.
4. `expect_column_values_to_be_in_set` — title, against the known title set defined in
   `config.py`.
5. `expect_table_row_count_to_be_between` — sanity bound (e.g. 900–1100 for the 1000-row
   default run).

**Similarity-based (custom `UnexpectedRowsExpectation`, cosine distance via pgvector `<=>`)**:
1. **Near-duplicate detection** — pairs of distinct rows with `name_embedding` cosine
   similarity above a threshold (e.g. > 0.95) under the same `firm_name`; expected count below
   an agreed tolerance (spec Assumptions — not necessarily zero on synthetic data).
2. **Embedding/text consistency** — rows where a text column is non-null but its embedding
   column is null, or vice versa, for any of the 11 embedded columns; expected count = 0.
3. **Semantic outlier detection** — rows whose `practice_areas_embedding` cosine distance to
   the table's centroid embedding exceeds a threshold; flags likely malformed/failed
   embeddings.

## Extensibility Contract (Constitution Principle IV, FR-012, SC-005)

Adding a new attribute requires exactly:
1. One new column entry in `src/config.py` (name, SQL type, nullable, `embed: true/false`).
2. One new SQL migration adding the column (and its `_embedding vector(384)` + HNSW index, if
   `embed: true`).
3. No changes to `generate_embeddings.py` or `quality/suite.py` internals — both iterate over
   `config.py`'s column list generically. `generate_synthetic_data.py` needs one small,
   additive change (a value pool for the new column) to populate *realistic* content per
   Constitution Principle I — this never requires touching generation logic for other columns.

Verified in practice: `languages` was added as a 12th attribute (see `sql/002_add_languages_column.sql`
and `quickstart.md` Scenario 6) with exactly this shape of change.
