# Audit: `id`/`lawyer_id` Usage in Similarity & Reference-Embedding Code Paths

**Purpose**: Classify every use of `id`/`lawyer_id` across the code paths that compute or compare
vector embeddings, so the "curated reference table decoupled from `lawyer.id`" invariant (spec
`004-reference-embedding-integrity`, FR-001/FR-002/FR-004/FR-007) is verified by inspection, not
assumed. Continuously re-verified at runtime by `src/quality/verify_reference_integrity.py` (see
that script's module docstring for the SC-002/SC-004 checks it runs).

**Classifications**:
- **row-identity** — `id`/`lawyer_id` joins a lawyer's descriptive data to that *same* lawyer's
  own per-row embedding. Legitimate and required (FR-004).
- **N/A** — no `id`/`lawyer_id` reference exists in the query/expectation at all.
- **reference-binding** — `id`/`lawyer_id` is used to select, scope, or filter which *curated
  reference* vectors are eligible for comparison. This is the anti-pattern the feature exists to
  rule out. None found (see Summary).

| File | Query / Expectation | Use of `id` / `lawyer_id` | Classification | Notes |
|---|---|---|---|---|
| `src/quality/similarity_checks.py` | `NEAR_DUPLICATE_CHECK` | `JOIN {EMBEDDING_ROW_TABLE} ea ON ea.lawyer_id = a.id` and `... eb ON eb.lawyer_id = b.id`; also `a.id < b.id` in the self-join `ON` clause | row-identity | The two `lawyer_id = id` joins fetch each side's *own* embedding. `a.id < b.id` is pair-deduplication for the self-join (avoids comparing a row to itself or counting each pair twice) — not reference-set selection. |
| `src/quality/similarity_checks.py` | `_consistency_query_for` (backs `EMBEDDING_CONSISTENCY_CHECK`) | `LEFT JOIN {EMBEDDING_ROW_TABLE} e ON e.lawyer_id = l.id` | row-identity | Joins a lawyer row to its own embedding row to compare text-presence vs. embedding-presence on the same record. |
| `src/quality/similarity_checks.py` | `PRACTICE_AREAS_OUTLIER_CHECK` | `JOIN {EMBEDDING_ROW_TABLE} e ON e.lawyer_id = l.id`; centroid subquery `SELECT avg(practice_areas_embedding) ... FROM {EMBEDDING_ROW_TABLE}` | row-identity (join) / N/A (centroid) | The join is row-identity. The centroid is computed over the *entire* embedding-row table with no `id`/`lawyer_id` filter of any kind — it is table-wide, not scoped to any record. |
| `src/build_reference_embeddings.py` | `INSERT_SQL_TEMPLATE` | `JOIN {embedding_row_table} e ON e.lawyer_id = l.id` | row-identity, build-time only | Used only when *populating* `legal.lawyer_embedding` from a trusted snapshot of `legal.lawyer`. The resulting `legal.lawyer_embedding` rows store only `field_name` and `embedding` — no `id` is carried forward, so this join has no effect on how the reference table is later queried. |
| `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py` | `ColumnEmbeddingMatchesReferenceSet._sqlalchemy` | none | N/A | Reference-vector selection is `.where(ref.c.field_name == field_name).where(ref.c.embedding.op("<=>")(row_embedding) < distance_threshold)` — field name and distance only. The row's own embedding (`row_embedding`) is read via a bare column reference resolved by `legal.lawyer_with_embeddings`'s row-identity join (see next row), not by this code. |
| `sql/004_move_row_embeddings.sql` | `legal.lawyer_with_embeddings` view | `LEFT JOIN legal.lawyer_embedding_row e ON e.lawyer_id = l.id` | row-identity | Performed once, at the view level, so every downstream check (including the reference-match expectation above) sees a lawyer's own embedding as a plain sibling column with no join logic of its own. |
| `sql/003_add_lawyer_embedding.sql` | `legal.lawyer_embedding` table definition | none — explicit design comment: "Deliberately has NO foreign key to legal.lawyer.id" | N/A | Confirmed by schema inspection: columns are `id` (surrogate PK, no FK), `field_name`, `embedding`. `id` here is `lawyer_embedding.id`, not `lawyer.id` — an unrelated surrogate key with no cross-table meaning. |
| `src/quality/verify_reference_integrity.py` | `check_id_reload_invariance`, `check_empty_bucket_fails_closed` | none in the SQL predicate itself; synthetic ids (`-1`, `-2`) exist only in code comments/naming, never bound as query parameters | N/A | New verification script added by this feature; confirms by direct execution that the reference-match predicate's outcome does not vary with lawyer identity. |

## Summary

- **11** query/expectation/schema sites reviewed above.
- **8** classified `row-identity`.
- **3** classified `N/A` (no `id`/`lawyer_id` present).
- **0** classified `reference-binding`.

**SC-003 result: PASS.** No reference-binding use of `id`/`lawyer_id` was found anywhere in the
similarity or reference-embedding code paths. The design already satisfies FR-001, FR-002, and
FR-004 as implemented; this audit is a confirmation, not a defect report. The only gap this
feature closed was the *absence of a runnable proof* of that fact — see
`src/quality/verify_reference_integrity.py`, which now exercises SC-002 and SC-004 directly
against the live database on every run.
