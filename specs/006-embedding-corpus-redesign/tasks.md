# Tasks: Wide Embedding Corpus with Validation-Time Encoding

**Input**: Design documents from `/specs/006-embedding-corpus-redesign/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md (all present)

**Tests**: Not requested. This project has no pytest suite (see plan.md Technical Context) —
verification is the manual `quickstart.md` scenarios plus the checkpoint's own pass/fail exit
code, both referenced as validation steps within each story below rather than as a separate test
phase.

**Organization**: Tasks are grouped by user story per spec.md's priorities (US1: P1, US2: P1,
US3: P2).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Every task includes an exact file path

## Path Conventions

Single project (per plan.md Structure Decision) — `sql/`, `src/`, `gx/plugins/` at repository
root. No `tests/` directory exists or is introduced by this feature.

---

## Phase 1: Setup

**Purpose**: Confirm the environment this feature builds on; no new dependency is added
(plan.md Technical Context — `sentence-transformers`, `great_expectations`, `SQLAlchemy` are
already pinned in `requirements.txt`).

- [X] T001 Confirm local Postgres is running (`docker-compose up -d`) and `legal.lawyer` is
  populated (`python -m src.generate_synthetic_data`), per quickstart.md prerequisites — no file
  changes, this is an environment check before schema work begins

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The new corpus table, the shared validation-time encoding mechanism, and the
corpus-build script that every user story depends on.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T002 Write `sql/005_reference_corpus_and_validation_time_encoding.sql`: create
  `legal.lawyer_reference_corpus` with one `(<field>, <field>_vector)` column pair per entry in
  `src.config.COLUMNS` where `embed=True`, plus `curated_by`/`approved_at` (per
  contracts/reference_corpus_schema.md); create `legal.lawyer_validation_vectors
  (lawyer_id BIGINT, field_name TEXT, vector vector(384))` with no FK (the run-scoped scratch
  table from data-model.md `ValidationVector`); drop `legal.lawyer_embedding`,
  `legal.lawyer_embedding_row`, `legal.lawyer_with_embeddings`. Make every step idempotent
  (guarded `CREATE`/`DROP ... IF EXISTS`), matching the style of `sql/004_move_row_embeddings.sql`
- [X] T003 [P] Update `src/config.py`: add `REFERENCE_CORPUS_TABLE_NAME`/`QUALIFIED_REFERENCE_CORPUS_TABLE`,
  `VALIDATION_VECTOR_TABLE_NAME`/`QUALIFIED`, `MIN_REFERENCE_EXAMPLES = 10`, and a
  `vector_column(name)` helper (`f"{name}_vector"`, parallel to the existing `embedding_column()`);
  remove `EMBEDDING_ROW_TABLE_NAME`, `EMBEDDING_ROW_TABLE`, `EMBEDDING_VIEW_TABLE_NAME`,
  `EMBEDDING_VIEW_TABLE` (no longer exist per T002)
- [X] T004 [P] Create `src/quality/encode_batch.py`: a function that, given the current contents
  of `legal.lawyer`, pulls every embedded column's text, batch-encodes it in one pass with the
  shared `sentence-transformers` model (`EMBEDDING_MODEL_NAME`), and `TRUNCATE`s + repopulates
  `legal.lawyer_validation_vectors` — this is the single shared implementation of "encode at
  validation time" (research.md R3) that every check needing a per-row vector will call
- [X] T005 Create `src/build_reference_corpus.py` (replaces `src/build_reference_embeddings.py`):
  populates `legal.lawyer_reference_corpus` from a curated set of source profiles, one row per
  profile, computing each field's vector once at build time via the shared model; supports
  `--truncate`; depends on T002 (schema) and T003 (config constants)
- [X] T006 [P] Remove `src/build_reference_embeddings.py` (superseded by T005)
- [X] T007 [P] Remove `src/generate_embeddings.py` (no persisted per-row vector table remains to
  populate, per FR-005)

**Checkpoint**: Schema exists, encoding-at-validation-time has one shared implementation, corpus
can be (re)built. No expectation wired up yet — user story work can now begin.

---

## Phase 3: User Story 2 - Operator runs the checkpoint without a stale-vector risk (Priority: P1) 🎯 MVP

**Goal**: The field-assignment check (and the two existing similarity checks that depended on the
now-removed per-row vector table) evaluate current text, encoded at validation time, with no
persisted row vector to go stale.

**Independent Test**: Edit a `legal.lawyer` row's text directly, run the checkpoint with no
separate "refresh embeddings" step, and confirm the result reflects the new text (quickstart.md
step 5).

### Implementation for User Story 2

- [X] T008 [US2] Create `gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py`:
  a custom expectation whose condition partial reads `legal.lawyer_validation_vectors` (populated
  by `encode_batch.py`, T004) and, for each row, `CROSS JOIN`s `legal.lawyer_reference_corpus` to
  compute the nearest distance to every embedded field's vector column (`MIN()` per candidate
  field, no vector index — research.md R2), returning the ids where the nearest field isn't the
  field being checked. No `nearest_reference_text` yet — that is Phase 4 (US1)
- [X] T009 [US2] Rebuild `src/quality/reference_checks.py`: one
  `ExpectColumnValueMatchesOwnFieldBucket` config per embedded field in `COLUMNS`, using `column`
  only (no `field_name`/`distance_threshold` kwargs — per contracts/field_assignment_expectation.md,
  since column name and corpus column pair now match by construction)
- [X] T010 [US2] Update `src/quality/run_batch_checks.py`: batch source becomes `legal.lawyer`
  directly (drop the `lawyer_with_embeddings` asset/view reference); call `encode_batch.py`'s
  encoding function before building/running the checkpoint so
  `legal.lawyer_validation_vectors` reflects the current run's data
- [X] T011 [P] [US2] Update `src/quality/similarity_checks.py`: rewrite `NEAR_DUPLICATE_CHECK` to
  join `legal.lawyer_validation_vectors` (filtered `field_name = 'name'`) instead of the removed
  `legal.lawyer_embedding_row`; rewrite `PRACTICE_AREAS_OUTLIER_CHECK` the same way for
  `field_name = 'practice_areas'`; remove `EMBEDDING_CONSISTENCY_CHECK` entirely (it only ever
  compared NULL-ness against the now-removed sibling embedding column, per research.md R5)
- [X] T012 [US2] Update `src/quality/verify_reference_integrity.py`: point its invariant checks
  at `legal.lawyer_reference_corpus` instead of `legal.lawyer_embedding`, and adjust the
  SC-004-style "empty bucket" check to assert the new not-checkable behavior lands in Phase 5
  (US3) rather than a bare pass
- [X] T013 [US2] Run quickstart.md steps 2, 3, and 5 (join/view removed, clean run passes,
  edit-then-immediately-rerun reflects new text) and confirm all three pass

**Checkpoint**: User Story 2 is independently functional — the checkpoint runs end-to-end with
no persisted row vector anywhere, and editing text is immediately reflected on the next run.

---

## Phase 4: User Story 1 - Analyst debugs a failing field-assignment finding (Priority: P1)

**Goal**: A failing field-assignment finding names the specific nearest reference example it was
compared against, not just a distance.

**Independent Test**: Mis-parse a field (e.g. `title` into `representative_matters`), run the
checkpoint, and confirm the failure report shows both the offending value and the nearest
reference example's source text (quickstart.md step 4).

### Implementation for User Story 1

- [X] T014 [US1] Extend the query in
  `gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py` (T008): for each
  mismatching row, additionally resolve which corpus field the nearest match came from
  (`nearest_field`) and the specific corpus row's source text for that field
  (`nearest_reference_text`) via a per-candidate-field `LATERAL` nearest-example lookup, per
  contracts/field_assignment_expectation.md
- [X] T015 [US1] Wire `nearest_field`/`nearest_reference_text` into the failure detail printed by
  `src/quality/run_batch_checks.py` and into the Data Docs result (via
  `unexpected_index_column_names`/result_format, same mechanism already used for showing the
  offending value instead of a raw vector)
- [X] T016 [US1] Run quickstart.md step 4 (inject the `title` → `representative_matters` swap) and
  confirm the failure names `nearest_field = title` alongside a real `nearest_reference_text`

**Checkpoint**: User Stories 1 AND 2 both work independently — failures are debuggable, and the
underlying comparison has no stale-vector risk.

---

## Phase 5: User Story 3 - Data curator maintains full field coverage in the reference corpus (Priority: P2)

**Goal**: Every embedded field — gated or not — has a populated corpus bucket, and a field whose
corpus coverage is too thin is reported as `not_checkable`, distinct from pass or fail.

**Independent Test**: Compare checkpoint accuracy on the column-shift scenarios with a
full-coverage corpus versus one missing non-gated fields, and confirm thin/empty buckets report
as `not_checkable` rather than passing or failing silently (quickstart.md step 6).

### Implementation for User Story 3

- [X] T017 [US3] Create `src/quality/coverage_checks.py`: computes, per embedded field,
  `COUNT(<field>_vector) FROM legal.lawyer_reference_corpus` and returns which fields are below
  `MIN_REFERENCE_EXAMPLES` (data-model.md `FieldCoverage`); called from
  `src/quality/run_batch_checks.py` before the suite runs, and used to exclude any below-threshold
  field's expectation from contributing to the run's pass/fail result
- [X] T018 [US3] Update `src/quality/run_batch_checks.py`'s console/Data Docs summary to list
  `not_checkable` fields (from T017) as a distinct third state, never folded into the pass or
  fail counts
- [X] T019 [P] [US3] Extend `src/build_reference_corpus.py` (T005)'s curated source-profile
  selection so decoy-only (non-gated) fields — `name`, `languages`, `education`, `recognitions`,
  `publications` — get populated `(<field>, <field>_vector)` pairs too, not only the previously
  gated fields (FR-006)
- [X] T020 [US3] Document the known indistinguishable field pairs (`experience` /
  `representative_matters`, per the original research doc §8.2) as a constant surfaced in the
  coverage report from T018, satisfying FR-008
- [X] T021 [US3] Run quickstart.md step 6 (truncate the corpus down to one thin field) and confirm
  every field reports `not_checkable` and the run does not fail solely due to thin coverage

**Checkpoint**: All three user stories are independently functional.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Consistency and full end-to-end confirmation across all three stories.

- [X] T022 [P] Grep the codebase for leftover references to `EMBEDDING_ROW_TABLE`,
  `EMBEDDING_VIEW_TABLE`, or `lawyer_with_embeddings` (e.g. stray comments/docstrings) and update
  or remove them now that T002–T012 have retired those objects
- [X] T023 Run quickstart.md end-to-end, all 6 steps in order, and record the result of each
- [X] T024 [P] Cross-check `docs/vector-data-quality-research.md` (D10–D13) and
  `docs/vector-data-quality-alternatives.md` (§13 AN1–AN4) against what was actually built; note
  any deliberate deviation inline in those docs rather than leaving them silently stale

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories (schema and shared
  encoding mechanism must exist first)
- **User Story 2 (Phase 3)**: Depends on Foundational only. Build this first — it is the MVP: a
  working, stale-vector-free checkpoint, even before failure reports are debuggable or coverage
  is complete
- **User Story 1 (Phase 4)**: Depends on Foundational AND on the expectation file created in
  Phase 3/T008 (it extends that same query) — not independent of US2 at the code level, though its
  *test* (quickstart step 4) is independently checkable once T008–T010 exist
- **User Story 3 (Phase 5)**: Depends on Foundational (T005's build script) and on
  Phase 3/T010 (run_batch_checks.py must already call the coverage-aware suite builder) — additive
  on top, does not modify US1/US2 files except to insert a coverage-check call
- **Polish (Phase 6)**: Depends on all three stories being complete

### Within Each User Story

- Phase 3 (US2): T008 → T009 → T010 (each depends on the previous file existing); T011 is
  independent of T008–T010 (different files) and can run in parallel; T012 depends on T002/T005;
  T013 (manual validation) depends on all of T008–T012
- Phase 4 (US1): T014 depends on T008; T015 depends on T014 and T010; T016 depends on T014–T015
- Phase 5 (US3): T017 depends on T002/T003; T018 depends on T017 and T010; T019 depends on T005;
  T020 depends on T018; T021 depends on T017–T020

### Parallel Opportunities

- T003 and T004 (Foundational) can run in parallel — different files, both only need T002's schema
- T006 and T007 (Foundational) can run in parallel — independent file removals
- T011 (US2) can run in parallel with T008–T010 — different file, no shared dependency
- T019 (US3) can run in parallel with T017–T018 — different file
- T022 and T024 (Polish) can run in parallel — different files, both read-only relative to code

---

## Parallel Example: Foundational Phase

```bash
# After T002 (schema) completes, launch together:
Task: "Update src/config.py per T003"
Task: "Create src/quality/encode_batch.py per T004"

# Independently, at any point in Foundational:
Task: "Remove src/build_reference_embeddings.py per T006"
Task: "Remove src/generate_embeddings.py per T007"
```

## Parallel Example: User Story 2

```bash
# T011 has no dependency on the expectation file work (T008-T010):
Task: "Rewrite NEAR_DUPLICATE_CHECK and PRACTICE_AREAS_OUTLIER_CHECK onto legal.lawyer_validation_vectors,
       remove EMBEDDING_CONSISTENCY_CHECK, in src/quality/similarity_checks.py"
```

---

## Implementation Strategy

### MVP First (User Story 2 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (schema + shared encoding mechanism)
3. Complete Phase 3: User Story 2 — a checkpoint with no stale-vector risk is the load-bearing
   correctness property everything else builds on
4. **STOP and VALIDATE**: quickstart.md steps 2, 3, 5
5. This is deployable on its own: field-assignment findings exist and are correct, just without
   the nearest-reference debugging detail (US1) or full-coverage guarantee (US3) yet

### Incremental Delivery

1. Setup + Foundational → schema and encoding mechanism ready
2. Add User Story 2 → validate independently → MVP checkpoint is live
3. Add User Story 1 → validate independently → failures are now debuggable
4. Add User Story 3 → validate independently → coverage is complete and thin buckets are honest
5. Polish → cross-check against the acceptance-note docs, confirm full quickstart end-to-end

### Suggested MVP Scope

**User Story 2** (Phase 3), not User Story 1, despite both being P1 — US2 is the structural
change (validation-time encoding, no persisted row vector) that US1's debuggability feature and
US3's coverage feature both build on top of. Shipping US1 without US2 would mean debugging a
finding that might itself be stale.

---

## Notes

- No `tests/` tasks — this project verifies via `quickstart.md` scenarios and the checkpoint's
  exit code, not a pytest suite (plan.md Technical Context)
- `[P]` tasks touch different files with no unmet dependency
- `[Story]` labels map every Phase 3+ task to US1/US2/US3 for traceability back to spec.md
- Commit after each task or logical group, per repository convention
- Stop at any checkpoint to validate a story independently before moving to the next
