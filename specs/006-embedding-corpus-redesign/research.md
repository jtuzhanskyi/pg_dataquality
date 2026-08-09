# Phase 0 Research: Wide Embedding Corpus with Validation-Time Encoding

Source material: `docs/vector-data-quality-research.md` (D1–D13) and
`docs/vector-data-quality-alternatives.md` (§1–§13, AN1–AN4). This feature turns four already-taken
acceptance decisions into an implementable design. Five implementation-level unknowns remained
after those decisions; each is resolved below.

## R1 — Shape of the wide reference corpus table

**Decision**: One new table, `legal.lawyer_reference_corpus`, replaces `legal.lawyer_embedding`.
One row = one curated reference profile. For every embedded field in `src.config.COLUMNS`
(`col.embed == True`, currently 12 of them), the table gets a `TEXT` column named after the field
and a paired `vector(384)` column named `<field>_vector` — e.g. `representative_matters` /
`representative_matters_vector`, exactly as named in the acceptance note. Both columns are
nullable per field (a curated profile need not have every field, mirroring real-world sparsity
per the original research doc §5.2). Provenance columns (`curated_by`, `approved_at`) are added
per the alternatives doc §2.3 finding 6 ("no provenance on the corpus").

**Rationale**: The EAV shape `(id, field_name, embedding)` requires a `field_name` filter for
every query and stores no source text (alternatives doc §1, §2.3.6). A wide table gives every
reference vector its source text for free (satisfies FR-001/FR-002) and makes "every field needs
a bucket" (FR-006) a matter of adding one column pair rather than inserting rows tagged with a new
`field_name` value.

**Alternatives considered**:
- Keep the EAV shape and add a `source_text` column to it. Rejected: still requires a
  `field_name` filter per comparison and doesn't match the acceptance note's explicit column
  naming (`representative_matters` / `representative_matters_vector`).
- One table per field. Rejected: 12 tables for what is conceptually one corpus of curated
  profiles adds operational overhead (12 migrations, 12 build-script targets) with no benefit
  over column pairs in one table.

## R2 — How argmin field-assignment classification is computed without HNSW

**Decision**: No vector index is built on the new corpus table. The classification query is a
`CROSS JOIN` between the (small, curated, single-digit-hundreds-of-rows) corpus and the batch of
values under validation, aggregating `MIN(...)` per candidate field — never `ORDER BY ... LIMIT`.

**Rationale**: Directly reuses the finding in alternatives doc §2.4: an ANN index only helps
top-k queries, and cross-bucket argmin classification is a full aggregate over every corpus row,
not a top-k lookup. Building an index here would be dead weight, same conclusion as for the
now-removed 13 HNSW indexes on the old row/reference tables.

**Alternatives considered**: pgvector HNSW with `iterative_scan = relaxed_order` — rejected as
irrelevant per §2.4, since the query shape never does top-k in the first place.

## R3 — How validation-time encoding integrates with Great Expectations

**Decision**: The custom expectation's condition partial (per the documented, verified-working
pattern in alternatives doc §9.4: pull → score in Python → return a primary-key predicate) pulls
each row's raw text directly from `legal.lawyer` for every embedded column, batch-encodes all of
it in one pass with the shared `sentence-transformers` model, and writes the resulting vectors
into a run-scoped scratch table (`lawyer_id, field_name, vector`, created fresh and dropped/
truncated within the same checkpoint run — never persisted across runs). A single SQL query then
cross-joins that scratch table against the wide corpus table's field-vector columns to compute,
per `(lawyer_id, field_name)`, the nearest distance to every candidate field bucket, and returns
the ids where the nearest bucket isn't the field the value is actually stored in.

**Rationale**: Satisfies FR-004/FR-005 — there is no persisted row-vector column to go stale
between runs (User Story 2), because the scratch table is rebuilt from current text every run and
discarded afterward. Writing to a scratch table (rather than inlining thousands of `CAST(:v AS
vector)` literals into one query) is the scaling mitigation the alternatives doc's §9.4 already
names for "larger failure counts."

**Alternatives considered**:
- Pure-SQL comparison against a persisted per-row vector column (the current/prior design).
  Rejected: this is exactly the stale-vector risk User Story 2 exists to eliminate.
- `UnexpectedRowsExpectation` with one dynamically-built SQL string per row, inlining that row's
  vector as a literal. Rejected: doesn't scale past a handful of rows and reintroduces the SQL
  injection/escaping concern already flagged for `literal_column` in alternatives doc §9.2.

## R4 — Minimum reference-example threshold and the "not checkable" outcome

**Decision**: A per-field minimum reference count (`MIN_REFERENCE_EXAMPLES`, starting value **10**,
tunable in `src/config.py` alongside the existing `COLUMNS` list) is checked once per checkpoint
run, before any row-level comparison. Any field whose non-null count in
`legal.lawyer_reference_corpus` falls below that minimum is excluded from the hard-fail
field-assignment predicate for that run and listed separately in the checkpoint's console/Data
Docs output as "not checkable," rather than silently passing or failing.

**Rationale**: Directly implements FR-007 and the original research doc's §8.5 ("thin buckets ...
need a minimum-count rule and a distinct 'not checkable' state"). Ten is a starting value chosen
to be well above the corpus's smallest observed field cardinality risk (the original research
doc measured buckets as sparse as 8 distinct values even at 1000 source rows); it is a config
constant specifically so it can be revised without a code change once the real (non-synthetic)
corpus is curated per D5/AN's single-firm sourcing plan.

**Alternatives considered**: A fixed global "0 tolerance" rule (any field with 0 examples fails
closed, per spec 004's SC-004) with no separate not-checkable state. Rejected: that conflates "no
signal to check against" with "checked and found bad," which is precisely the ambiguity FR-007
requires to be distinct.

## R5 — Disposition of the tables and scripts this feature removes

**Decision**: `legal.lawyer_embedding` (EAV corpus), `legal.lawyer_embedding_row` (persisted
per-row vectors), and `legal.lawyer_with_embeddings` (the join view) are all dropped by the
migration for this feature, once the new corpus table and validation-time-encoding expectation are
in place. `src/generate_embeddings.py` (which populated the now-removed per-row vector table) is
removed; `src/build_reference_embeddings.py` is replaced by a build script targeting the new wide
table. `EMBEDDING_CONSISTENCY_CHECK` in `src/quality/similarity_checks.py` (which only ever
compared NULL-ness between a text column and its now-removed embedding sibling) is removed as
dead code.

**Rationale**: These are exactly the objects AN2/D11 (no join between the lawyer table and a
vector table) and AN3/D12 (no persisted row-vector) require to go away. Leaving them in place
unused would contradict FR-003/FR-005 and re-introduce the join this feature exists to remove.

**Alternatives considered**: Leave the old tables/scripts in place, unused, for a transition
period. Rejected: per the project's constitution (Principle IV, single source of truth), a
migration and its callers move together in one change; there is no dual-write requirement from
any consumer of the old shape, so keeping it around is unjustified complexity, not safety margin.
