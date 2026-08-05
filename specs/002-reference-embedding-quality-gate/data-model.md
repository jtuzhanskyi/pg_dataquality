# Phase 1 Data Model: Reference-Embedding Semantic Quality Gate

## Entity: Reference Embedding Sample

Maps to a new table, `legal.lawyer_embedding`. One row per (baseline record × embedded column)
pair copied in during the corpus build — **not** one row per `legal.lawyer` record; there is no
relationship back to individual lawyer rows at all (spec FR-001, FR-003).

| Field | Type | Nullability | Validation rule | Source requirement |
|---|---|---|---|---|
| `id` | `BIGSERIAL PK` | not null | auto-generated | — |
| `field_name` | `TEXT` | **NOT NULL** | one of `config.EMBEDDED_COLUMNS`' names | FR-001, FR-005 |
| `embedding` | `vector(384)` | **NOT NULL** | a valid 384-dim embedding | FR-001 |

No foreign key to `legal.lawyer.id` — this is the mechanism (not a workaround) that guarantees
`TRUNCATE legal.lawyer` cannot cascade into this table (spec FR-003, SC-002); see `research.md`
→ "Reference corpus shape."

Indexes: `field_name` (plain btree, for the `WHERE field_name = ...` filter every check query
uses) and `embedding` (`hnsw ... vector_cosine_ops`, matching the existing per-column embedding
indexes on `legal.lawyer` in style).

## Entity: Semantic Quality Check Run

Not a persisted table — a conceptual entity representing one execution of the new
`lawyer_batch_checkpoint` (spec FR-004, FR-007, FR-009). Produced artifacts, same shape as the
existing `Data Quality Check Run` entity from `001-lawyer-directory-quality`:
- Overall pass/fail boolean (checkpoint success).
- Per-expectation result: structural checks (reused primitives from the existing suite) plus one
  `expect_column_embedding_to_match_reference_set` result per embedded column.
- A GX Data Docs HTML report — this time with a real per-failure table (row `id` + source text),
  per spec FR-008 / User Story 3, rather than the blank rendering `UnexpectedRowsExpectation`
  produces.

## Validation Rules Summary (maps to the new Great Expectations suite, `build_batch_suite()`)

**Structural** (reused primitives, same as the existing suite): not-null for required columns,
`title` in-set, row count sanity.

**Semantic (new custom `ColumnMapExpectation`, one per embedded column in
`config.EMBEDDED_COLUMNS`)**:
- `expect_column_embedding_to_match_reference_set(column=<col>_embedding, field_name=<col>,
  distance_threshold=0.7)` — flags a row if its `<col>_embedding` value's pgvector cosine
  distance (`<=>`) to *every* reference sample tagged `field_name = <col>` in
  `legal.lawyer_embedding` exceeds `0.7`; i.e. it must be within `0.7` of *at least one* reference
  sample to pass (spec FR-006). Rows where `<col>_embedding IS NULL` are excluded from
  consideration (not flagged) — consistent with `ColumnMapExpectation`'s standard null handling
  and spec's Edge Cases section.
- Result format includes `unexpected_index_column_names: ["id", <col>]` so a failure's report row
  shows the record identifier and the offending attribute's actual text value (spec FR-008).

## Extensibility Contract (Constitution Principle IV)

Because `reference_checks.py` builds its list of expectations by iterating
`config.EMBEDDED_COLUMNS` directly, adding a new embedded attribute to the directory (following
the existing extensibility contract from `001-lawyer-directory-quality`'s `data-model.md`: one
`Column` entry + one migration) automatically gets a matching semantic reference-set check here
too, with **zero changes to any file in this feature** — the one exception being that the new
column's reference samples won't exist in `legal.lawyer_embedding` until
`build_reference_embeddings.py` is re-run, which is an explicit, expected data-maintenance step
rather than a code change.
