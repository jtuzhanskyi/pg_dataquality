---

description: "Task list for Manual Value Field-Match CLI"

---

# Tasks: Manual Value Field-Match CLI

**Input**: Design documents from `/specs/007-manual-value-check-cli/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli_interface.md, quickstart.md

**Tests**: Not requested in the feature specification and no automated test suite exists yet in
this project (see plan.md Technical Context) — no test tasks are included. Verification is via
the `quickstart.md` manual scenarios (Polish phase, T013).

**Organization**: Tasks are grouped by user story (spec.md) to enable independent implementation
and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

Single project (per plan.md Project Structure): new modules under `src/quality/`, no new
directories, no `tests/` (none exists in this repo).

---

## Phase 1: Setup

**Purpose**: Create the two new module files this feature adds, with no behavior yet.

- [X] T001 [P] Create `src/quality/field_match.py` with module docstring (cross-referencing
  `gx/plugins/expectations/expect_column_value_matches_own_field_bucket.py` as the classification
  logic this mirrors, per research.md R1) and imports: `sqlalchemy`, `sentence_transformers`,
  and from `src.config` the names `EMBEDDED_COLUMNS`, `QUALIFIED_REFERENCE_CORPUS_TABLE`,
  `EMBEDDING_MODEL_NAME`, plus `to_pgvector_literal` from `src.quality.encode_batch`.
- [X] T002 [P] Create `src/quality/check_value.py` with module docstring (references
  `contracts/cli_interface.md` for the session contract) and imports: `sys`, `sqlalchemy.engine.Engine`,
  `sentence_transformers.SentenceTransformer`, `src.db.get_engine`, `src.config.EMBEDDING_MODEL_NAME`,
  `src.quality.coverage_checks.checkable_and_not_checkable_fields`, and
  `src.quality.field_match.classify_value` (to be added in Phase 2).

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The shared classification function every user story's flow depends on.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T003 Implement a `ClassificationResult` dataclass (`nearest_field: str`,
  `nearest_distance: float`) and `classify_value(engine: Engine, text: str, model:
  SentenceTransformer | None = None) -> ClassificationResult` in `src/quality/field_match.py`,
  per the function contract in `contracts/cli_interface.md`: raise `ValueError` if `text` is
  blank/whitespace-only after stripping; otherwise embed `text` with the shared model, then run
  a single SQL query that, for every field in `EMBEDDED_COLUMNS`, computes the minimum cosine
  distance (`<=>`) between the embedded vector (bound as a `vector`-cast parameter via
  `to_pgvector_literal`) and that field's `<field>_vector` column in
  `QUALIFIED_REFERENCE_CORPUS_TABLE` (skipping NULLs), and returns the field with the smallest
  distance (`ORDER BY distance ASC LIMIT 1`) — see research.md R1 for why this reads the
  reference corpus directly rather than `legal.lawyer_validation_vectors`. No INSERT/UPDATE/DELETE
  anywhere in this function (FR-009).
- [X] T004 Implement `get_checkable_fields(engine: Engine) -> list[str]` in
  `src/quality/check_value.py`, thinly wrapping
  `coverage_checks.checkable_and_not_checkable_fields(engine)` and returning just the checkable
  list (used by every story's menu; keeps "checkable" defined in exactly one place per
  Constitution Principle IV, research.md R2).

**Checkpoint**: `classify_value()` and `get_checkable_fields()` are implemented and importable —
user story implementation can now begin.

---

## Phase 3: User Story 1 - Check a single hand-typed value against its own field (Priority: P1) 🎯 MVP

**Goal**: A reviewer can run the CLI, pick a field, type a value, and see PASS or FAIL — and
repeat this for additional values in the same session.

**Independent Test**: Run `python -m src.quality.check_value`, select `title`, enter `Partner`,
confirm `PASS`; select `office`, enter `Mergers & Acquisitions`, confirm `FAIL`; confirm a third
check can be run without restarting the process (quickstart.md Scenarios 1–3).

### Implementation for User Story 1

- [X] T005 [US1] In `src/quality/check_value.py`, implement `prompt_for_field(fields: list[str])
  -> str`: print the given fields as a numbered menu and prompt for a selection by number or
  exact name; on an out-of-range number or unrecognized name, print a short error and re-prompt
  (does not raise/crash) (FR-001).
- [X] T006 [US1] In `src/quality/check_value.py`, implement `prompt_for_value() -> str`: prompt
  for free text and strip it; on empty/whitespace-only input, print a short message and re-prompt
  instead of returning (FR-002, FR-006).
- [X] T007 [US1] In `src/quality/check_value.py`, implement `run_one_check(engine, model,
  selected_field: str, value: str) -> None` that calls `field_match.classify_value(engine, value,
  model)`, computes `verdict = "PASS" if result.nearest_field == selected_field else "FAIL"`, and
  prints the result: `f'PASS — "{value}" matches {selected_field}'` on PASS, or (for now, until
  Phase 4) a plain `f'FAIL — "{value}" does not match {selected_field}'` on FAIL (FR-003, FR-004).
- [X] T008 [US1] In `src/quality/check_value.py`, implement `main()`: create the engine (`
  get_engine()`) and one shared `SentenceTransformer(EMBEDDING_MODEL_NAME)` model instance,
  compute `fields = get_checkable_fields(engine)`, and if `fields` is empty print an explanatory
  message and return immediately (no menu to show) — otherwise loop: `prompt_for_field(fields)` →
  `prompt_for_value()` → `run_one_check(...)` → ask "Check another value? [y/N]" → continue the
  loop while affirmative, otherwise break (FR-008).
- [X] T009 [US1] Add the `if __name__ == "__main__": main()` guard in
  `src/quality/check_value.py` so `python -m src.quality.check_value` runs the loop and the
  process exits 0 on a clean (non-error) exit.

**Checkpoint**: User Story 1 is fully functional and independently testable — PASS/FAIL for a
hand-typed value, repeatable in one session, with no data writes.

---

## Phase 4: User Story 2 - Understand why a check failed (Priority: P2)

**Goal**: On a FAIL, the reviewer is told which field the value actually matched.

**Independent Test**: Select `office`, enter `Mergers & Acquisitions`, confirm the FAIL message
names `practice_areas` as the actual match (quickstart.md Scenario 2).

### Implementation for User Story 2

- [X] T010 [US2] In `src/quality/check_value.py`, update `run_one_check`'s FAIL branch (added in
  T007) to read `f'FAIL — "{value}" looks like {result.nearest_field}, not {selected_field}'`,
  matching the message format in `contracts/cli_interface.md` (FR-005).

**Checkpoint**: User Stories 1 and 2 both work independently — every FAIL now names the
value's actual best-matching field.

---

## Phase 5: User Story 3 - Be guided to a valid field choice (Priority: P3)

**Goal**: A reviewer unfamiliar with the schema sees a list of valid fields before typing
anything, and is never left facing an empty or confusing menu.

**Independent Test**: Start the CLI fresh with no prior knowledge of field names; confirm the
numbered field menu is shown before any value prompt (quickstart.md Scenario 4), and that a field
below the reference-corpus coverage floor never appears in that menu (quickstart.md Scenario 5).

### Implementation for User Story 3

- [X] T011 [US3] In `src/quality/check_value.py`, add a short one-line instruction printed
  immediately above the numbered menu produced by `prompt_for_field` (e.g. "Choose a field to
  check a value against:"), confirming the menu is always shown before `prompt_for_value` is ever
  called (FR-001; already true structurally from T005/T008 — this task is the explicit UX pass
  confirming and documenting that ordering with a comment).
- [X] T012 [US3] Confirm (via a short comment in `main()` in `src/quality/check_value.py` plus a
  manual run against a scratch DB per quickstart.md Scenario 5) that a field whose
  reference-corpus coverage drops below `MIN_REFERENCE_EXAMPLES` disappears from the menu on the
  next launch with no error, and that the zero-checkable-fields message from T008 is reachable
  and clear (FR-007).

**Checkpoint**: All three user stories are independently functional.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Final verification that spans all stories.

- [X] T013 Run all six `quickstart.md` scenarios end-to-end against the Docker-Compose Postgres
  environment, including the "Verifying no data was modified" row-count check before/after, and
  fix any discrepancy found in `src/quality/check_value.py` or `src/quality/field_match.py`.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — T001 and T002 can run in parallel (different files).
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories. T003 depends on T001;
  T004 depends on T002.
- **User Story 1 (Phase 3)**: Depends on Foundational (T003, T004) completion.
- **User Story 2 (Phase 4)**: Depends on User Story 1's T007 (extends the FAIL branch it created)
  — not independent of US1's code, but independently *testable* once T007 exists.
- **User Story 3 (Phase 5)**: Depends on User Story 1's T005/T008 (extends the menu/loop they
  created) — likewise independently testable once those exist.
- **Polish (Phase 6)**: Depends on all desired user stories being complete.

### Within Each User Story

- T005/T006 (prompts) before T007 (which calls both).
- T007 before T008 (loop calls `run_one_check`).
- T008 before T009 (entry point wraps `main`).

### Parallel Opportunities

- T001 and T002 (Setup) in parallel — different files.
- T003 and T004 (Foundational) in parallel once their respective Setup task is done — different
  files, no shared state.
- T005 and T006 (US1) in parallel — independent prompt functions in the same file but
  non-overlapping code, safe to implement in either order.

---

## Parallel Example: Setup + Foundational

```bash
# Setup — different files:
Task: "Create src/quality/field_match.py skeleton (T001)"
Task: "Create src/quality/check_value.py skeleton (T002)"

# Foundational — after each skeleton exists:
Task: "Implement classify_value() in src/quality/field_match.py (T003)"
Task: "Implement get_checkable_fields() in src/quality/check_value.py (T004)"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (T001–T002)
2. Complete Phase 2: Foundational (T003–T004) — CRITICAL, blocks everything else
3. Complete Phase 3: User Story 1 (T005–T009)
4. **STOP and VALIDATE**: run quickstart.md Scenarios 1–3 and 6
5. This is already a usable tool — FAIL messages just won't yet name the matched field, and the
   menu won't yet have the US3 polish.

### Incremental Delivery

1. Setup + Foundational → classification core ready
2. User Story 1 → PASS/FAIL for a hand-typed value, repeatable session (MVP!)
3. User Story 2 → FAIL messages explain the actual match
4. User Story 3 → menu guidance and empty/insufficient-coverage messaging confirmed
5. Polish → full quickstart.md pass, including the no-data-mutation check

## Notes

- [P] tasks touch different files or independent functions with no shared state.
- No test tasks: this feature added no automated tests (see plan.md Technical Context) —
  verification is the manual `quickstart.md` walkthrough in T013.
- Commit after each task or logical group.
- Avoid: writing to `legal.lawyer`, `legal.lawyer_reference_corpus`, or
  `legal.lawyer_validation_vectors` anywhere in this feature's code (FR-009) — every SQL
  statement added by T003 must be a `SELECT`.
