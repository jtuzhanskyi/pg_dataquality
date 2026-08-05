---
description: "Task list for Lawyer Directory Data Quality Service"
---

# Tasks: Lawyer Directory Data Quality Service

**Input**: Design documents from `/specs/001-lawyer-directory-quality/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, quickstart.md

**Tests**: Not explicitly requested as TDD in the spec. Instead, each story's "Independent Test"
is validated by running the relevant `quickstart.md` scenario against the real database —
these are called out as the last task in each phase rather than as separate unit-test tasks.

**Organization**: Tasks are grouped by user story (US1/US2/US3, priorities from spec.md) to
enable independent implementation and testing of each.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)

## Path Conventions

Single project at repository root, per plan.md's Project Structure.

---

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Create project directory skeleton: `src/`, `src/quality/`, `sql/`, `reference/`
- [X] T002 [P] Write `requirements.txt` (psycopg2-binary, sqlalchemy, faker,
  sentence-transformers, great_expectations, numpy)
- [X] T003 [P] Write `.env.example` (POSTGRES_HOST/PORT/USER/PASSWORD/DB, EMBEDDING_MODEL)
- [X] T004 [P] Save the fetched Kirkland & Ellis reference profile to
  `reference/kirkland_dagg_sample.json`
- [X] T005 Write `docker-compose.yml` using image `pgvector/pgvector:pg16`, a named volume,
  and env vars sourced from `.env`

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T006 Write `sql/001_init_schema.sql`: `CREATE EXTENSION vector`; `CREATE SCHEMA legal`;
  `CREATE TABLE legal.lawyer` with all columns from `data-model.md` (id, name, firm_name,
  title, practice_areas, email, phone, office, experience, representative_matters, education,
  bar_admissions, recognitions, publications, created_at, updated_at) plus the 11
  `vector(384)` embedding columns, each with an `hnsw (... vector_cosine_ops)` index
- [X] T007 Write `src/config.py`: the single source of truth — column list (name, SQL type,
  nullable, `embed: bool`) mirroring `data-model.md`, `EMBEDDING_MODEL_NAME`/`EMBEDDING_DIM`
  constants, and curated synthetic-data pools (firms, titles, practice areas, offices) derived
  from `reference/kirkland_dagg_sample.json` and public big-law naming conventions
- [X] T008 [P] Write `src/db.py`: SQLAlchemy engine/session factory reading the DSN from
  environment variables
- [X] T009 Bring up the stack and verify: `docker compose up -d`, apply
  `sql/001_init_schema.sql`, confirm via `psql \d legal.lawyer` that all columns, vector
  columns, and HNSW indexes exist (depends on T005, T006)

**Checkpoint**: Foundation ready — user story implementation can now begin.

---

## Phase 3: User Story 1 - Populate a realistic lawyer directory (Priority: P1) 🎯 MVP

**Goal**: Generate 1000 reproducible, realistic synthetic lawyer records satisfying all
required-field constraints.

**Independent Test**: Run the generator once, confirm `count(*) = 1000` with every required
field populated; re-run with the same seed and confirm an identical dataset.

### Implementation for User Story 1

- [X] T010 [US1] Implement `src/generate_synthetic_data.py`: Faker + `config.py` pools, CLI
  flags `--count` (default 1000), `--seed`, `--truncate`, batched inserts via `src/db.py`
  (depends on T007, T008, T009)
- [X] T011 [US1] Seed all randomness (Faker + pool selection) from the `--seed` argument so
  identical seeds produce identical datasets, in `src/generate_synthetic_data.py`
- [X] T012 [US1] Implement safe re-run semantics in `src/generate_synthetic_data.py`:
  `TRUNCATE legal.lawyer` when `--truncate` is passed, otherwise upsert on `email` conflict
- [X] T013 [US1] Run `quickstart.md` Scenario 1 to validate: 1000 rows generated in one run,
  all required fields populated, re-run with the same seed is reproducible

**Checkpoint**: User Story 1 is fully functional and independently testable — directory
populated.

---

## Phase 4: User Story 2 - Detect broken or incomplete records (Priority: P2)

**Goal**: A repeatable Great Expectations checkpoint that catches missing required fields and
duplicate emails, with a clear pass/fail result and non-zero exit on failure.

**Independent Test**: Null out a required field on one row, run the checkpoint, confirm that
row/expectation is reported as a failure and the process exits non-zero; a clean directory
passes with exit 0.

### Implementation for User Story 2

- [X] T014 [US2] Write `src/quality/suite.py`: build a GX `ExpectationSuite` from
  `config.py`'s required-column list — `expect_column_values_to_not_be_null` (name, firm_name,
  title, email, office), `expect_column_values_to_be_unique` (email),
  `expect_column_values_to_match_regex` (email format),
  `expect_column_values_to_be_in_set` (title), `expect_table_row_count_to_be_between`
  (depends on T007)
- [X] T015 [US2] Write `src/quality/run_checks.py`: initialize a GX `FileDataContext` +
  Postgres/SQLAlchemy datasource against `legal.lawyer`, build a Checkpoint from
  `suite.py`'s suite, run it, print a pass/fail summary per expectation, exit non-zero on any
  failure, and write the Data Docs HTML report (depends on T008, T014)
- [X] T016 [US2] Run `quickstart.md` Scenario 3 (clean run passes, exit 0) and Scenario 4
  (null out `email` on one row, confirm the failure is reported and exit is non-zero)

**Checkpoint**: User Stories 1 and 2 both work independently — directory populated and
structurally validated.

---

## Phase 5: User Story 3 - Detect near-duplicate or semantically inconsistent records (Priority: P3)

**Goal**: Per-column embeddings plus similarity-based checks (near-duplicate, embedding/text
consistency, semantic outliers) layered onto the same checkpoint used by User Story 2.

**Independent Test**: Insert and embed a near-duplicate row, run the checkpoint, confirm the
near-duplicate check flags the pair; confirm the embedding/text consistency check passes on
clean data.

### Implementation for User Story 3

- [X] T017 [US3] Implement `src/generate_embeddings.py`: load `sentence-transformers`
  `all-MiniLM-L6-v2` once; for each `embed: true` column in `config.py`, batch-encode rows
  whose embedding column is still NULL (joining `practice_areas` into a string first), and
  `UPDATE` the corresponding `vector(384)` column (depends on T007, T008, T013)
- [X] T018 [US3] Write `src/quality/similarity_checks.py`: SQL "bad rows" queries using
  pgvector's `<=>` operator — (a) near-duplicate pairs (same `firm_name`, `name_embedding`
  cosine similarity above threshold), (b) embedding/text null-consistency across all 11
  embedded columns, (c) `practice_areas_embedding` outliers vs. the table's centroid embedding
  (depends on T017)
- [X] T019 [US3] Extend `src/quality/suite.py` to add the three checks from T018 as
  `UnexpectedRowsExpectation` entries in the same suite used by User Story 2 — additive only,
  no changes to the structural expectations from T014 (depends on T014, T018)
- [X] T020 [US3] Run `quickstart.md` Scenario 2 (zero rows with a NULL embedding where the
  source text is non-null) and Scenario 5 (insert + embed a near-duplicate row, confirm the
  checkpoint flags it)

**Checkpoint**: All three user stories are independently functional; the full checkpoint
covers both structural and semantic data quality.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T021 [P] Make `src/generate_embeddings.py` idempotent: re-running it only embeds rows
  whose embedding column is still NULL, rather than re-encoding the whole table
- [X] T022 Run `quickstart.md` Scenario 6 end-to-end: add one new column (one `config.py`
  entry + one migration) and confirm it is generated, embedded, and covered by the
  null-consistency check without modifying existing generator/embedder/suite logic for other
  columns
- [X] T023 Full run-through per `quickstart.md`: `docker compose up -d` → apply migration →
  `generate_synthetic_data.py --count 1000 --seed 42` → `generate_embeddings.py` →
  `quality/run_checks.py`, confirm exit code 0 end-to-end

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately.
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories.
- **User Story 1 (Phase 3)**: Depends on Foundational only.
- **User Story 2 (Phase 4)**: Depends on Foundational only (does not require US1's generator
  to have run, but needs at least one row to demonstrate a meaningful pass/fail — use US1's
  output when validating).
- **User Story 3 (Phase 5)**: Depends on Foundational, and functionally on US1 (needs
  populated rows to embed) and reuses US2's suite object (T019 extends T014) — so in practice
  implement in priority order P1 → P2 → P3, even though US2 and US3 touch different files.
- **Polish (Phase 6)**: Depends on all three user stories being complete.

### Parallel Opportunities

- T002, T003, T004 (Phase 1) can run in parallel.
- T008 can run in parallel with T006/T007 (Phase 2) — different files.
- Within Phase 5, T017 and T018 touch different files and can be developed in parallel before
  T019 integrates them.

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup.
2. Complete Phase 2: Foundational.
3. Complete Phase 3: User Story 1 — a populated, reproducible 1000-row directory is already a
   demonstrable MVP.
4. **STOP and VALIDATE**: run `quickstart.md` Scenario 1 independently.

### Incremental Delivery

1. Setup + Foundational → foundation ready.
2. User Story 1 → populated directory (MVP).
3. User Story 2 → structural data-quality gate added.
4. User Story 3 → semantic/similarity data-quality gate added, completing the full service.
5. Polish → idempotent embedding, extensibility proof, full run-through.
