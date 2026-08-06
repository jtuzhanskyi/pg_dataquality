---

description: "Task list for negative test dataset for quality gate validation"
---

# Tasks: Negative Test Dataset for Quality Gate Validation

**Input**: Design documents from `/specs/005-negative-dataset-ge-validation/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, quickstart.md

**Tests**: Not explicitly requested in the spec; no automated test tasks are included. Each
phase instead ends with a manual validation task run against `quickstart.md`.

**Note on scope pivot**: This feature was first implemented against `lawyer_suite`
(`run_checks.py`) with categories `malformed_email`/`invalid_title`/`near_duplicate_name`/
`practice_area_outlier`, verified end-to-end, then revised after the user clarified interest is
specifically in `lawyer_batch_suite`'s `expect_column_embedding_to_match_reference_set` check
(`run_batch_checks.py`), with `lawyer_suite` out of scope. The task list below reflects the
**final** implementation; see `research.md`'s "Mid-implementation scope pivot" section for what
changed and why.

**Organization**: All work lands in one new file, `src/generate_negative_dataset.py` (plus a
generated, non-source manifest artifact).

## Format: `[ID] [P?] [Story] Description`

- **[Story]**: Which user story this task belongs to (US1, US2, US3)

## Path Conventions

Single project. New file: `src/generate_negative_dataset.py`. Generated artifact (not source):
`gx/uncommitted/negative_dataset_manifest.json`.

---

## Phase 1: Setup

- [X] T001 Created `src/generate_negative_dataset.py` with module docstring, imports, and
  top-level constants (`DEFAULT_GOOD_COUNT`, `DEFAULT_WRONG_COUNT`, `DEFAULT_SEED`, `NAME_TAG`,
  `EMAIL_DOMAIN_TAG`, `MANIFEST_PATH`, `VIOLATION_BUILDERS_ORDER`).

---

## Phase 2: Foundational (Blocking Prerequisites)

- [X] T002 Implemented `tag_record(record, index)`: prefixes `name` with `NAME_TAG` and
  rewrites `email`'s domain to `EMAIL_DOMAIN_TAG`, applied unconditionally to every good and
  wrong record.
- [X] T003 Defined `INSERT_SQL` (mirrors `src.generate_synthetic_data.INSERT_SQL`'s
  columns/`ON CONFLICT (email) DO UPDATE` shape).
- [X] T004 Defined `CLEANUP_SQL` (`DELETE FROM legal.lawyer WHERE name LIKE :pattern`, matched
  on the `[NEGTEST]` name prefix rather than the email domain, since `name` is the one tag
  applied unconditionally even to records whose corrupted field *is* the email or name itself).

**Checkpoint**: Foundation ready.

---

## Phase 3: User Story 1 - Prove the quality gate catches bad records (Priority: P1) 🎯 MVP

**Goal**: Generate and insert 75 good + 25 wrong `legal.lawyer` records where every wrong record
deliberately violates exactly one `lawyer_batch_suite` rule.

**Independent Test**: Run `python -m src.generate_negative_dataset --truncate`, then
`python -m src.generate_embeddings`, then `python -m src.quality.run_batch_checks`, and confirm
`Overall result: FAIL` with failures on `expect_column_values_to_be_in_set` (title) and three
`expect_column_embedding_to_match_reference_set` failures (name, firm_name, practice_areas).

### Implementation for User Story 1

- [X] T005 [US1] Implemented `build_invalid_title_record`: overwrites `title` with a value
  outside `src.config.TITLES`.
- [X] T006 [US1] Implemented `build_name_reference_mismatch_record`: overwrites `name` with a
  phrase (from `NAME_MISMATCH_PHRASES`) empirically verified to sit at cosine distance > 0.7
  from every entry in `legal.lawyer_embedding` for `field_name='name'`.
- [X] T007 [US1] Implemented `build_firm_name_reference_mismatch_record`: same approach for
  `firm_name` (`FIRM_NAME_MISMATCH_PHRASES`).
- [X] T008 [US1] Implemented `build_practice_area_reference_mismatch_record`: same approach for
  `practice_areas` (`PRACTICE_AREA_MISMATCH_PHRASES`).
- [X] T009 [US1] Implemented `build_wrong_records(faker, rng, wrong_count, start_index)`:
  round-robins across the four builders (T005–T008) via `VIOLATION_BUILDERS_ORDER`, returning
  `(wrong_records, violations)`.
- [X] T010 [US1] Implemented `generate(good_count, wrong_count, seed, truncate)`: seeds
  `Faker`/`random.Random`, builds wrong + good records, tags all of them, `TRUNCATE ... CASCADE`
  (if `truncate` — needed because `legal.lawyer_embedding_row` FKs to `legal.lawyer`), inserts
  via `INSERT_SQL`, and writes the manifest.
- [X] T011 [US1] Added `argparse` CLI in `main()`: `--good`, `--wrong`, `--seed`, `--truncate`.
- [X] T012 [US1] Validated per `quickstart.md` steps 1–3 and 6: negative dataset → embeddings →
  `run_batch_checks.py` reports `Overall result: FAIL` with exactly the expected failures (title:
  7 unexpected, name/firm_name/practice_areas embedding mismatches: 6 unexpected each, matching
  the manifest's per-`violation_type` counts one-for-one); ordinary `generate_synthetic_data` →
  `generate_embeddings` → `run_batch_checks` still reports `Overall result: PASS` (no
  regression).

**Checkpoint**: User Story 1 verified working against a live database.

---

## Phase 4: User Story 2 - Reproduce and inspect which records are "wrong" and why (Priority: P2)

**Goal**: Every wrong record is labeled with the specific rule it violates.

### Implementation for User Story 2

- [X] T013 [US2] Implemented `write_manifest(good_records, wrong_records, violations, seed,
  path)`: writes the JSON structure documented in `data-model.md`.
- [X] T014 [US2] Threaded `violation_type`/`expected_expectation_type` metadata from each
  builder (T005–T008) through `build_wrong_records`/`generate` to `write_manifest`.
- [X] T015 [US2] Validated per `quickstart.md` step 3's cross-check: every `violation_type` in
  the manifest, and its count, matched one of `run_batch_checks.py`'s failing expectations
  exactly (verified by direct SQL query against the checkpoint's underlying predicates, not just
  the printed summary).

**Checkpoint**: Failures are traceable to a specific intended cause per record.

---

## Phase 5: User Story 3 - Reuse the same generation approach for future rule changes (Priority: P3)

### Implementation for User Story 3

- [X] T016 [US3] Added `--cleanup` flag: executes `CLEANUP_SQL` with
  `pattern=f"{NAME_TAG}%"`, prints rows deleted, and returns without generating new records.
- [X] T017 [US3] Verified `build_wrong_records` distributes an arbitrary `wrong_count` across
  the four builders via `i % len(VIOLATION_BUILDERS_ORDER)`, and `generate` computes
  `good_count` independently (no cross-dependency on wrong-record siblings, unlike the earlier
  pivoted-away `near_duplicate_name` design).
- [X] T018 [US3] Validated per `quickstart.md` steps 4–5: two runs with identical
  `--good`/`--wrong`/`--seed` produced byte-identical manifests (`diff` clean); `--cleanup`
  against a table also containing 15 ordinary (non-tagged) synthetic rows removed exactly the
  19 tagged rows and left the 15 ordinary rows untouched (before/after row counts: 15 → 34 → 15).

**Checkpoint**: All three user stories independently verified.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T019 Reviewed `src/generate_negative_dataset.py` for consistency with
  `src/generate_synthetic_data.py`'s style.
- [X] T020 Ran the full `quickstart.md` sequence end-to-end; restored `legal.lawyer` to the
  standard 1000-row synthetic dataset afterward and confirmed `run_batch_checks.py` reports
  `Overall result: PASS` on it.

---

## Dependencies & Execution Order

Setup → Foundational → US1 (MVP) → US2 → US3 → Polish, executed sequentially in one file. All
phases complete.
