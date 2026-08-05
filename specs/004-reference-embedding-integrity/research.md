# Phase 0 Research: Reference-Embedding Match Integrity

There were no `NEEDS CLARIFICATION` markers left in the Technical Context, so this phase records
the findings from reading the existing implementation (the actual "research" for an audit
feature is reading the code under review) rather than resolving unknowns.

## Decision: Treat this as a verification/hardening pass, not a rebuild

**Rationale**: Reading `sql/003_add_lawyer_embedding.sql`, `sql/004_move_row_embeddings.sql`,
`src/build_reference_embeddings.py`, `src/quality/reference_checks.py`, and
`gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py` shows the design the
user asked to verify already exists:

- `legal.lawyer_embedding` (the curated reference table) has columns `id`, `field_name`,
  `embedding` only — no FK to `legal.lawyer.id`, by explicit design comment in the migration.
- `ColumnEmbeddingMatchesReferenceSet._sqlalchemy` (the GX metric backing the reference-match
  expectation) selects candidate reference rows with `WHERE ref.c.field_name == field_name` —
  no join, filter, or subquery touches `lawyer.id`/`lawyer_id` anywhere in that selection.
- `legal.lawyer_embedding_row` (keyed by `lawyer_id`) and the `legal.lawyer_with_embeddings` view
  exist specifically so a row's own embedding is available as a sibling column — this is the
  row-identity join, a different and legitimate use of `id`.

**Alternatives considered**: Rebuilding the reference-match mechanism from scratch was
considered and rejected — there is no design defect to fix, only an unverified invariant (does
the pass/fail outcome actually stay stable across an `id` reload?) and an unverified edge case
(does an empty reference bucket fail closed?). Rebuilding working code to "prove" a property that
can instead be directly tested would violate the project's anti-overengineering guidance.

## Decision: Classify every `id`/`lawyer_id` reference by reading the code, not by pattern-matching column names

**Rationale**: A naive audit could flag every occurrence of the substring `id` in the reviewed
files as suspicious. The correct classification requires understanding *what each query is doing
with it*:

| File | Use of `id`/`lawyer_id` | Classification |
|---|---|---|
| `src/quality/similarity_checks.py` (`NEAR_DUPLICATE_CHECK`) | Joins `{batch} a`/`{batch} b` to `EMBEDDING_ROW_TABLE` `ea`/`eb` on `lawyer_id = a.id` / `= b.id`; also uses `a.id < b.id` to dedupe the self-join pairing | Row-identity (each side of the self-join fetches *that* row's own embedding); `a.id < b.id` is pair-deduplication, not reference-binding |
| `src/quality/similarity_checks.py` (`_consistency_query_for`) | `LEFT JOIN EMBEDDING_ROW_TABLE e ON e.lawyer_id = l.id` | Row-identity |
| `src/quality/similarity_checks.py` (`PRACTICE_AREAS_OUTLIER_CHECK`) | `JOIN EMBEDDING_ROW_TABLE e ON e.lawyer_id = l.id`; centroid subquery has no `id` reference at all | Row-identity; centroid is computed over the whole reference-row table, not scoped by `id` |
| `src/build_reference_embeddings.py` | `JOIN EMBEDDING_ROW_TABLE e ON e.lawyer_id = l.id` when *populating* the reference table from a trusted snapshot | Row-identity, and only at build time — the resulting `legal.lawyer_embedding` rows carry no `id` forward |
| `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py` | None — reference selection is `WHERE ref.c.field_name == field_name` only; the row's own embedding column is read via `legal.lawyer_with_embeddings`, which already carries no `id` filter at the metric level (the batch-level `WHERE` clause, if any, comes from GX's row iteration, not this code) | No reference-binding use found |
| `sql/003_add_lawyer_embedding.sql` | Explicit comment: "Deliberately has NO foreign key to legal.lawyer.id" | Confirmed by schema |

**Alternatives considered**: A purely mechanical grep-based audit (flag every `id` occurrence)
was rejected as insufficiently precise — it would misclassify the legitimate row-identity joins
above as violations. The table above is the audit's method: classify by data flow, not by
substring.

## Decision: Add one standalone verification script, not a pytest suite

**Rationale**: The project has no test framework and no `tests/` directory; every verification
today is a directly-runnable module under `src/` (`src/build_reference_embeddings.py`,
`src/quality/run_checks.py`, `src/quality/run_batch_checks.py`) that prints results and exits
non-zero on failure. Introducing pytest as a side effect of this feature would add a dependency
and a parallel verification convention the rest of the project doesn't use, for a feature whose
job is auditing, not initiating a testing-framework migration.

**Alternatives considered**: pytest was considered (finer-grained assertions, familiar to most
Python reviewers) but rejected for this feature specifically to avoid scope creep beyond what the
spec asks for; it remains a reasonable future improvement outside this feature's scope.

## Decision: Simulate the `id`-reload scenario without actually truncating shared data

**Rationale**: SC-002 requires proving reference-match outcomes are unaffected by `legal.lawyer.id`
changing. Truncating and reloading the real `legal.lawyer` table as part of an automated
verification script would be destructive to whatever data is currently loaded (violates the
"risky/destructive action" guidance). Instead, the verification script proves the same property
directly at the query level: it runs the reference-match condition for a fixed embedding value
under two different synthetic `id` values (e.g. `-1` and `-2`, chosen outside the real serial
range) and asserts the pass/fail outcome is identical — this exercises the exact same SQL
predicate the real expectation uses, without mutating `legal.lawyer`.

**Alternatives considered**: Actually truncating/reloading `legal.lawyer` in a disposable test
database was considered but rejected as unnecessary given the query-level proof achieves the same
verification with no destructive action and no new infrastructure (e.g. a second database).
