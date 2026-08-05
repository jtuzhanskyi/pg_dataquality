# Research: Drop Stored Lawyer Embeddings and Readable Quality Reports

## R1: Where should per-row embeddings live once removed from `legal.lawyer`?

**Decision**: Create a new sibling table `legal.lawyer_embedding_row` with one row per lawyer
(`lawyer_id BIGINT PRIMARY KEY REFERENCES legal.lawyer(id) ON DELETE CASCADE`), carrying the same
one-vector-column-per-embedded-attribute shape the `*_embedding` columns had on `legal.lawyer`
(`name_embedding`, `firm_name_embedding`, `title_embedding`, …), with the same HNSW cosine-distance
indexes moved over unchanged.

**Rationale**: Constitution Principle V is non-negotiable: semantic checks MUST use pgvector
cosine distance in SQL. Every existing check (`near_duplicate_names`, `embedding_text_consistency`,
`practice_areas_outliers` in `src/quality/similarity_checks.py`, and
`ExpectColumnEmbeddingToMatchReferenceSet` in `src/quality/reference_checks.py`) is a raw SQL
query that either self-joins the batch table on its embedding columns or compares an embedding
column against `legal.lawyer_embedding`. Keeping embeddings queryable via a simple `JOIN ... ON
e.lawyer_id = a.id` preserves every one of those SQL shapes almost unchanged (add one join), fully
preserving Principle V without inventing a new evaluation mechanism (e.g. computing embeddings in
Python at check time, which would abandon SQL-side cosine distance entirely and is explicitly not
what the constitution mandates).

**Alternatives considered**:
- *Compute embeddings on-the-fly in the GX/Python layer at check time, never persisting them.*
  Rejected: contradicts Principle V's requirement that similarity is computed via pgvector cosine
  distance in the database; also expensive to recompute the whole table's embeddings on every
  checkpoint run, and near-duplicate/outlier checks need every row's vector simultaneously
  available to Postgres for the self-join/centroid queries, not just one row at a time.
- *Field_name-bucketed table shaped like `legal.lawyer_embedding` (the reference corpus), with rows
  tagged by `field_name` instead of one column per field.* Rejected: that shape exists specifically
  because the reference corpus is decoupled from individual records (many reference vectors per
  field, no row identity). Per-row embeddings, by contrast, have a natural 1:1 relationship to a
  `legal.lawyer` row, so a wide table keyed by `lawyer_id` (mirroring the removed columns) is the
  smaller diff and keeps `id`-based joins simple (no extra field_name predicate on every join).

## R2: How does `ExpectColumnEmbeddingToMatchReferenceSet` show the real value instead of a vector?

**Decision**: Change the expectation's `column` kwarg to name the *source descriptive column*
(e.g. `"title"`) instead of the `*_embedding` column, and run this expectation against a new view,
`legal.lawyer_with_embeddings` (`legal.lawyer` LEFT JOIN `legal.lawyer_embedding_row` on
`lawyer_id`), which exposes each descriptive column and its `<name>_embedding` counterpart as
plain sibling columns of the same row. The metric provider's SQL condition then references the
sibling embedding column with a bare, unqualified `sa.column(...)` — no join or correlated
subquery needed inside the expectation itself, since both columns already live on the same
underlying row once the batch is defined against the view.

**Rationale**: Confirmed empirically against an existing failing validation result
(`gx/uncommitted/validations/lawyer_batch_suite/__none__/20260805T185942.590965Z/pg_quality-lawyer.json`)
that Great Expectations' `ColumnMapExpectation` renders whatever value is in the `column` the
expectation was declared against as the "Unexpected value" / `partial_unexpected_list` entry — that
result currently shows a raw 384-float array because `column="title_embedding"` today. Since the
embedding columns are being removed from `legal.lawyer` in this same change anyway, `column` can no
longer point at a `*_embedding` column on the batch table at all — it must point at a real
surviving column, with its embedding available as a plain sibling column.

An initial attempt resolved the row's embedding via a correlated subquery against
`legal.lawyer_embedding_row`, keyed by the row's `id` obtained from GX's `_table` kwarg. This
failed empirically: GX's `column_condition_partial` machinery builds the batch's compute-domain
selectable as a bare `SELECT * FROM legal.lawyer` wrapped in an unreflected `Subquery` (columns
`['*']`), so neither `column.table` nor `_table.c.id` exposes a usable `id` column — both raise
`AttributeError`. A follow-up attempt using a bare `sa.literal_column("id")` (relying on SQL scope
resolution to find the outer row's `id`) executed without error but silently resolved to the
*wrong* `id` — `legal.lawyer_embedding` (the reference corpus) also has its own `id` primary key,
and it sits at a nearer nesting level than the intended outer batch row, so the bare identifier
bound to the wrong table. The view-based design sidesteps all of this: it needs no `id` lookup at
metric-computation time at all, because the join happens once, up front, at the SQL level via the
view definition — the same trick GX's own `column` parameter already relies on (a bare,
table-unqualified column reference that Postgres resolves against the query's single FROM clause).

**Alternatives considered**:
- *Keep `column` on the embedding vector (now from the joined table) and post-process the report
  JSON/HTML to substitute the source text after the fact.* Rejected: fragile (would need to
  intercept and rewrite GX's generated Data Docs / validation-result artifacts after every run) and
  duplicates information GX already has natively available if `column` is chosen correctly.
- *Add a custom renderer for this expectation type.* Rejected: much larger surface area than
  necessary; the existing `reference_checks.py` docstring already documents that this project chose
  `ColumnMapExpectation` specifically to get the standard renderer "for free" — swapping `column`
  preserves that design intent rather than reversing it.

## R3: Impact on `generate_embeddings.py` and `build_reference_embeddings.py`

**Decision**: `generate_embeddings.py` first ensures a `legal.lawyer_embedding_row` row exists for
every `legal.lawyer.id` (`INSERT ... ON CONFLICT (lawyer_id) DO NOTHING`), then per embedded
column, selects `id, <column>` from `legal.lawyer` joined to `legal.lawyer_embedding_row` where the
target embedding column `IS NULL` and the source text `IS NOT NULL` (same selection logic as
today, just spanning two tables), and `UPDATE`s `legal.lawyer_embedding_row` by `lawyer_id` instead
of `legal.lawyer` by `id`. `build_reference_embeddings.py`'s `INSERT INTO legal.lawyer_embedding`
source query changes its `FROM {table}` to a join between `legal.lawyer` and
`legal.lawyer_embedding_row` on `id = lawyer_id`, otherwise unchanged.

**Rationale**: Both scripts already operate in an idempotent, `id`-keyed, upsert-safe style
(Constitution Principle II); moving the target/source of the embedding columns to a joined table is
a mechanical, localized change that preserves that behavior rather than requiring a rewrite.

**Alternatives considered**: None materially different — this follows directly from the R1
decision.

## R4: Migration mechanics for dropping the columns

**Decision**: A new migration `sql/004_move_row_embeddings.sql` will (1) create
`legal.lawyer_embedding_row` with its HNSW indexes, (2) backfill it from the current
`legal.lawyer.*_embedding` columns (single `INSERT ... SELECT`), then (3) `ALTER TABLE
legal.lawyer DROP COLUMN` each `*_embedding` column (which implicitly drops the HNSW indexes built
on them).

**Rationale**: Matches the project's existing migration style (`sql/002_...`, `sql/003_...`:
small, additive, idempotent-safe-to-rerun files with `IF NOT EXISTS`/`IF EXISTS` guards) and
satisfies FR-002 (no data loss for descriptive columns) and SC-002 by backfilling before dropping,
never the reverse.

**Alternatives considered**: *Drop-and-regenerate* (drop columns first, then rerun
`generate_embeddings.py` to repopulate `legal.lawyer_embedding_row` from scratch). Rejected as the
default path because it is unnecessarily slow/wasteful (re-embeds everything) when a straight
backfill copy is available and cheaper; still supported as a fallback if a deployment has no prior
embeddings to backfill from.
