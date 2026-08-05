# Phase 1 Data Model: Reference-Embedding Match Integrity

No schema changes are introduced by this feature. This document describes the existing entities
relevant to the audit, as context for the verification script and audit document — not new
tables or migrations.

## Entities (existing, unmodified)

### `legal.lawyer` (existing)
Descriptive attorney record. Key columns: `id` (PK), plus one column per registered field in
`src/config.COLUMNS` (`name`, `firm_name`, `title`, `email`, `office`, `practice_areas`, `phone`,
`experience`, `representative_matters`, `education`, `bar_admissions`, `recognitions`,
`publications`, `languages`). No embedding columns since `sql/004_move_row_embeddings.sql`.

### `legal.lawyer_embedding_row` (existing)
Per-row embedding table. Key column: `lawyer_id` (PK, FK → `legal.lawyer.id`, `ON DELETE
CASCADE`). One `<column>_embedding` `vector(384)` column per embedded field in
`src/config.EMBEDDED_COLUMNS`. This is the **row-identity** relationship: exactly one row per
`legal.lawyer` row, joined 1:1 by `id`.

### `legal.lawyer_embedding` (existing) — the curated reference corpus
Standalone reference-embedding table. Columns: `id` (PK, surrogate key with no semantic meaning
outside this table), `field_name` (text — one of the values in `EMBEDDED_COLUMNS`), `embedding`
(`vector(384)`). **No FK to `legal.lawyer.id`**, by deliberate design (see migration comment).
Zero-to-many rows per `field_name` — this is the "curated bucket" the spec refers to.

### `legal.lawyer_with_embeddings` (existing, view)
`legal.lawyer LEFT JOIN legal.lawyer_embedding_row ON lawyer_id = id`. Exposes every descriptive
column alongside its own `<column>_embedding` sibling on the same row. This is the batch source
the reference-match GX expectation runs against — the row-identity join happens once, here, so
the expectation logic itself needs no join at all.

## New artifacts introduced by this feature

### `src/quality/verify_reference_integrity.py` (new script, not a schema entity)
A standalone, directly-runnable verification script (see `quickstart.md` for invocation) that:
1. For each column in `EMBEDDED_COLUMNS`, runs the reference-match SQL predicate (the same
   `<=>` cosine-distance comparison used by `ColumnEmbeddingMatchesReferenceSet`) against two
   synthetic probe rows carrying different `id` values but the same embedding vector, and asserts
   identical pass/fail outcomes (SC-002).
2. For a `field_name` with a temporarily-empty reference bucket (scoped to a transaction that is
   rolled back, so no persistent state change — Constitution Principle II), asserts every probe
   row fails the reference-match predicate (SC-004).
3. Exits non-zero if any assertion fails, consistent with the project's CI-gate convention
   (Constitution Principle V).

### `specs/004-reference-embedding-integrity/audit.md` (new document, not a schema entity)
The written classification deliverable required by FR-007/SC-003: one row per reviewed
query/expectation, classifying its `id`/`lawyer_id` usage as row-identity or reference-binding
(see `research.md`'s table for the content this document is built from).

## Relationships summary

```text
legal.lawyer (id PK)
   │ 1:1 row-identity join (lawyer_id = id)
   ▼
legal.lawyer_embedding_row (lawyer_id PK/FK)
   │ exposed together via
   ▼
legal.lawyer_with_embeddings (view)     legal.lawyer_embedding (id PK, field_name, embedding)
   │                                        ▲
   └── reference-match expectation compares ┘  (selected by field_name only — NOT by id)
```

## Validation rules (from spec Functional Requirements, unchanged by this feature)

- FR-001/FR-002: `legal.lawyer_embedding` selection MUST use `field_name` only — enforced by the
  existing `ColumnEmbeddingMatchesReferenceSet` implementation; verified, not modified.
- FR-005: empty bucket for a `field_name` MUST fail every row for that field — verified by the
  new script's assertion (2) above.
- FR-006: every entry in `EMBEDDED_COLUMNS` MUST have a corresponding `REFERENCE_CHECKS` entry —
  already true via the list comprehension in `src/quality/reference_checks.py`; verified by the
  new script iterating the same source list.
