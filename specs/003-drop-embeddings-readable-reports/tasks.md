---

description: "Task list for feature implementation"
---

# Tasks: Drop Stored Lawyer Embeddings and Readable Quality Reports

**Input**: Design documents from `/specs/003-drop-embeddings-readable-reports/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/schema.md, quickstart.md

**Tests**: No dedicated unit-test suite exists in this project (verified: no `tests/` directory).
Verification instead relies on running the Great Expectations checkpoints against real/corrupted
data, per the project's Development Workflow — those verification tasks are included inline in
each story rather than as a separate "Tests" subsection.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2)
- Include exact file paths in descriptions

## Path Conventions

Single existing Python project — `sql/`, `src/`, `gx/` at repository root (see plan.md Project
Structure).

---

## Phase 1: Setup

**Purpose**: Capture a pre-change baseline so the "no data loss" success criterion (SC-002) can be
verified after the migration.

- [X] T001 Capture a baseline snapshot (row count, and per-descriptive-column non-null counts) of
      `legal.lawyer` by running a `SELECT count(*), count(name), count(firm_name), ...` query
      against the running Postgres instance and saving the output for comparison in T012.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The schema migration and embedding-pipeline rewiring that both user stories build on
— per research.md R1/R3/R4, embeddings move to a new `legal.lawyer_embedding_row` table before
either story's checks can be fixed up.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T002 Create `sql/004_move_row_embeddings.sql`: `CREATE TABLE legal.lawyer_embedding_row
      (lawyer_id BIGINT PRIMARY KEY REFERENCES legal.lawyer(id) ON DELETE CASCADE, <12
      `*_embedding vector(384)` columns mirroring contracts/schema.md>` plus one HNSW
      `vector_cosine_ops` index per embedding column (named `ix_lawyer_embedding_row_<col>_hnsw`),
      an `INSERT INTO legal.lawyer_embedding_row SELECT id, name_embedding, ... FROM legal.lawyer`
      backfill, then `ALTER TABLE legal.lawyer DROP COLUMN IF EXISTS <col>` for all 12
      `*_embedding` columns.
- [X] T003 Add an `EMBEDDING_ROW_TABLE` qualified-name constant (e.g.
      `f"{SCHEMA_NAME}.lawyer_embedding_row"`) to `src/config.py`, next to `QUALIFIED_TABLE`, as
      the single source of truth for the new table's name.
- [X] T004 Apply `sql/004_move_row_embeddings.sql` against the local Postgres instance and confirm
      via `\d legal.lawyer` / `\d legal.lawyer_embedding_row` that the embedding columns moved as
      expected (no code changes — a verification step).
- [X] T005 [P] Update `src/generate_embeddings.py`: before embedding, upsert one
      `legal.lawyer_embedding_row` row per `legal.lawyer.id` (`INSERT ... ON CONFLICT (lawyer_id)
      DO NOTHING`); change `embed_column`'s `SELECT`/`UPDATE` to read source text from
      `legal.lawyer` joined to `legal.lawyer_embedding_row` and write the embedding to
      `legal.lawyer_embedding_row` keyed by `lawyer_id` instead of updating `legal.lawyer` by `id`.
- [X] T006 [P] Update `src/build_reference_embeddings.py`'s `INSERT_SQL_TEMPLATE` source query to
      select `{embed_col}` from a join of `legal.lawyer` and `legal.lawyer_embedding_row` (`ON
      legal.lawyer.id = legal.lawyer_embedding_row.lawyer_id`) instead of directly from
      `{QUALIFIED_TABLE}`.

**Checkpoint**: Schema migrated, embedding-generation and reference-corpus-build pipelines write
to/read from `legal.lawyer_embedding_row` correctly. User story work can now begin.

---

## Phase 3: User Story 1 - Remove stored embedding columns from the lawyer directory (Priority: P1) 🎯 MVP

**Goal**: `legal.lawyer` no longer stores any embedding column, with zero data loss on its
descriptive attributes, and every existing semantic/similarity quality check still runs and still
catches the same categories of problems.

**Independent Test**: Inspect the `legal.lawyer` table definition (no vector/embedding columns
remain, all descriptive columns/data intact) and run the `lawyer_suite` checkpoint against both
clean and deliberately corrupted data to confirm near-duplicate/consistency/outlier checks still
pass/fail correctly.

### Implementation for User Story 1

- [X] T007 [US1] Update `NEAR_DUPLICATE_CHECK` in `src/quality/similarity_checks.py` to join the
      `{batch}` alias(es) to `legal.lawyer_embedding_row` (`JOIN legal.lawyer_embedding_row ea ON
      ea.lawyer_id = a.id` / `eb ON eb.lawyer_id = b.id`) and compare `ea.name_embedding <=>
      eb.name_embedding` instead of reading `name_embedding` directly off `a`/`b`.
- [X] T008 [US1] Update `_consistency_query_for` / `EMBEDDING_CONSISTENCY_CHECK` in
      `src/quality/similarity_checks.py` to `LEFT JOIN legal.lawyer_embedding_row e ON e.lawyer_id
      = <batch alias>.id` and compare `(<column> IS NOT NULL) IS DISTINCT FROM (e.<embed_col> IS
      NOT NULL)` instead of reading the embedding column from the batch table.
- [X] T009 [US1] Update `PRACTICE_AREAS_OUTLIER_CHECK` in `src/quality/similarity_checks.py` to
      join `{batch}` to `legal.lawyer_embedding_row` for `practice_areas_embedding`, and update the
      centroid subquery to compute `avg(practice_areas_embedding)` from `legal.lawyer_embedding_row`
      instead of `legal.QUALIFIED_TABLE`.
- [X] T010 [US1] Regenerate synthetic data and embeddings end-to-end
      (`python -m src.generate_synthetic_data`, `python -m src.generate_embeddings`) and run
      `python -m src.quality.run_checks` to confirm the `lawyer_suite` checkpoint (structural +
      similarity checks) passes on clean data using the new joins.
- [X] T011 [US1] Deliberately corrupt data to re-trigger each similarity check (e.g. duplicate an
      existing row's name within the same firm for near-duplicate detection; null out a source
      text column while leaving its embedding row populated, or vice versa, for the consistency
      check) and re-run `python -m src.quality.run_checks` to confirm each check still fails as
      expected — the constitution-mandated regression test for the checks themselves.
- [X] T012 [US1] Verify SC-001/SC-002: confirm `legal.lawyer` has zero `*_embedding` columns
      (`\d legal.lawyer`) and compare row count / per-column non-null counts against the T001
      baseline to confirm no descriptive data was lost.

**Checkpoint**: User Story 1 is fully functional and independently testable — embeddings are gone
from `legal.lawyer`, and all similarity checks still work via `legal.lawyer_embedding_row`.

---

## Phase 4: User Story 2 - Human-readable "Unexpected value" in quality reports (Priority: P2)

**Goal**: A failing `expect_column_embedding_to_match_reference_set` check shows the real
attorney-data value (e.g. actual title text) in its "Unexpected value" report field instead of a
raw vector array, still correctly tied to the failing row.

**Independent Test**: Deliberately trigger a reference-embedding-match failure and confirm the
generated validation report's "Unexpected value" / `partial_unexpected_list` shows source text, not
a vector, while the row remains identifiable by `id`.

### Implementation for User Story 2

- [X] T013 [US2] Update `ColumnEmbeddingMatchesReferenceSet._sqlalchemy` in
      `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`: resolve the
      row's embedding via a correlated subquery against `legal.lawyer_embedding_row` (matched on
      the batch row's `id`, selecting the `{field_name}_embedding` column) and compare that
      resolved embedding to `legal.lawyer_embedding` via `<=>` and `distance_threshold`, exactly as
      before — `column` will now be bound to a descriptive source column rather than an embedding
      column, per contracts/schema.md.
- [X] T014 [US2] Update `REFERENCE_CHECKS` construction in `src/quality/reference_checks.py`:
      change `column=embedding_column(col.name)` to `column=col.name` for each
      `ExpectColumnEmbeddingToMatchReferenceSet` instance.
- [X] T015 [US2] Regenerate the persisted `lawyer_batch_suite` expectation configuration (rerun the
      suite-building code path that writes `gx/expectations/lawyer_batch_suite.json`) so the
      on-disk suite reflects the new `column` targets from T014.
- [X] T016 [US2] Deliberately corrupt one row's `title` (or another embedded field) to an
      out-of-distribution value, run `python -m src.quality.run_batch_checks`, and inspect the
      resulting validation result / Data Docs HTML for the
      `expect_column_embedding_to_match_reference_set` failure to confirm "Unexpected value" now
      shows the real corrupted text (not a 384-float array) and the row is still identifiable via
      `unexpected_index_list` (FR-005, FR-006, FR-008, SC-004, SC-005).
- [X] T017 [US2] Verify the null/empty-source edge case from spec.md: confirm a row whose embedded
      field is null (e.g. `languages`) does not produce a misleading blank or vector-shaped
      "Unexpected value" if/when it appears in a failure — adjust the expectation's handling if the
      report currently renders nulls ambiguously (FR-007).

**Checkpoint**: User Stories 1 and 2 both work independently — schema is clean and every quality
report a reviewer sees shows real data values.

---

## Phase 5: Polish & Cross-Cutting Concerns

**Purpose**: Bring documentation and remaining validation in line with the new design.

- [X] T018 [P] Update the module docstrings in `src/quality/reference_checks.py` and
      `src/quality/similarity_checks.py` that describe the old "embedding column on the batch
      table" behavior, so they describe the `legal.lawyer_embedding_row` join design instead.
- [X] T019 [P] Update the docstring in `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`
      describing the expectation's `column` semantics to reflect that it now names the source
      descriptive column, not the embedding column.
- [X] T020 Run the full `quickstart.md` validation end-to-end (migration → regenerate embeddings →
      rebuild reference corpus → run both checkpoints → confirm readable "Unexpected value") as a
      final acceptance pass.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — can start immediately.
- **Foundational (Phase 2)**: Depends on Setup completion — BLOCKS both user stories (the schema
  migration and pipeline rewiring in T002–T006 must exist before either story's checks can be
  fixed up).
- **User Story 1 (Phase 3)**: Depends on Foundational phase completion. No dependency on User
  Story 2.
- **User Story 2 (Phase 4)**: Depends on Foundational phase completion (needs
  `legal.lawyer_embedding_row` to exist for T013's correlated join). Does not require User Story
  1's similarity-check updates (T007–T012) to be done first, but in practice both stories land
  together since they modify the same migrated schema.
- **Polish (Phase 5)**: Depends on both user stories being complete.

### Parallel Opportunities

- T005 and T006 (Phase 2) touch different files and can run in parallel once T002–T004 land.
- T007, T008, T009 (Phase 3) all touch `src/quality/similarity_checks.py` — NOT parallel with each
  other (same file), but independent of Phase 4 entirely.
- T013 and T014 (Phase 4) touch different files and can run in parallel.
- T018 and T019 (Phase 5) touch different files and can run in parallel.

---

## Parallel Example: Phase 2 (Foundational)

```bash
# After T002-T004 (migration created and applied), launch pipeline updates together:
Task: "Update src/generate_embeddings.py to upsert into legal.lawyer_embedding_row"
Task: "Update src/build_reference_embeddings.py to source embeddings via join"
```

## Parallel Example: User Story 2

```bash
Task: "Update ColumnEmbeddingMatchesReferenceSet._sqlalchemy in gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py"
Task: "Update REFERENCE_CHECKS construction in src/quality/reference_checks.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (baseline snapshot).
2. Complete Phase 2: Foundational (migration + pipeline rewiring) — CRITICAL, blocks everything.
3. Complete Phase 3: User Story 1 — embedding columns gone, all similarity checks verified working.
4. **STOP and VALIDATE**: Run `lawyer_suite` against clean and corrupted data.
5. This alone satisfies the user's first instruction ("Drop all embedding columns from
   `legal.lawyer`") with no regression to existing checks.

### Incremental Delivery

1. Setup + Foundational → schema and pipelines migrated.
2. Add User Story 1 → verify independently → this is the MVP.
3. Add User Story 2 → verify independently → reports become human-readable.
4. Phase 5 polish → documentation catches up, full quickstart re-run as final acceptance.

---

## Notes

- [P] tasks = different files, no dependencies.
- [Story] label maps task to specific user story for traceability.
- No dedicated automated test suite exists in this repo; "tests" here are the Great Expectations
  checkpoint runs against clean and deliberately corrupted data, per the project's existing
  Development Workflow convention (also used for the `title` value-set check today).
- Commit after each task or logical group.
- Stop at the Phase 3 checkpoint to validate User Story 1 independently before starting Phase 4.
