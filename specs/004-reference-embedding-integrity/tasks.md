---

description: "Task list for feature 004-reference-embedding-integrity"
---

# Tasks: Reference-Embedding Match Integrity (Decoupled from lawyer.id)

**Input**: Design documents from `/specs/004-reference-embedding-integrity/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, quickstart.md

**Tests**: This feature *is* a verification/audit feature (per spec: "produce a documented audit"
and prove specific invariants). The verification script tasks below function as this feature's
tests — there is no separate "write tests first" sub-phase because the script's assertions are
the deliverable itself, not a test suite for other code.

**Organization**: Tasks are grouped by user story (US1/US2/US3, matching spec.md priorities P1/P2/P3).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

Single project — `src/`, `sql/`, `gx/`, `specs/` at repository root (see plan.md Project Structure).

---

## Phase 1: Setup

**Purpose**: Create the empty artifacts this feature will fill in; confirm the environment is ready.

- [X] T001 Create `src/quality/verify_reference_integrity.py` with module docstring (state its
      purpose: verifying SC-002 id-reload invariance and SC-004 empty-bucket fail-closed
      behavior, per `specs/004-reference-embedding-integrity/spec.md`), imports (`src.config`,
      `src.db`, `sqlalchemy`), and an empty `main()` guarded by `if __name__ == "__main__":`
- [X] T002 [P] Create `specs/004-reference-embedding-integrity/audit.md` with a title, purpose
      line, and an empty classification table with columns `File | Query/Expectation | Use of
      id/lawyer_id | Classification | Notes` (content filled in Phase 4 / US2)
- [X] T003 Confirm the local stack is runnable: `docker-compose up -d`, then
      `.venv/bin/python -m src.quality.run_batch_checks` completes and prints `Overall result:
      PASS` — this is the pre-change baseline that later tasks must not regress (plan.md
      Constraints)

**Checkpoint**: Empty script and audit doc exist; baseline checkpoint run confirmed passing.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared plumbing in `verify_reference_integrity.py` that every user story's checks
need — a DB connection and a way to iterate the single source of truth for embedded columns.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T004 In `src/quality/verify_reference_integrity.py`, add a `_engine()` helper reusing
      `src.db.get_engine()`, and a `_reference_distance_sql(field_name, probe_id, embedding_literal)`
      helper that builds the same cosine-distance `<=>` predicate against `legal.lawyer_embedding`
      used by `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`
      (`WHERE field_name = :field_name AND embedding <=> :probe < :threshold`), parameterized so
      it can be run standalone via `sqlalchemy.text()` without going through Great Expectations
- [X] T005 In `src/quality/verify_reference_integrity.py`, add a `_probe_embedding_literal()`
      helper that builds a fixed, deterministic 384-dimension pgvector literal string (e.g. all
      `0.01`s) for use as a synthetic probe vector in both US1 and US3 checks — per Constitution
      Principle III (Offline-First Embeddings), this MUST be a literal, not a call to the
      embedding model
- [X] T006 In `src/quality/verify_reference_integrity.py`, add a `results: list[tuple[str, bool]]`
      accumulator and a `_report(name, passed)` helper that appends to it and prints a
      `[PASS]`/`[FAIL] {name}` line, matching the existing `run_checks.py`/`run_batch_checks.py`
      console-output convention

**Checkpoint**: Foundation ready — US1, US2, US3 checks can now be added independently.

---

## Phase 3: User Story 1 - Curated reference set stays a per-field corpus (Priority: P1) 🎯 MVP

**Goal**: Prove that reference-match pass/fail outcomes are unaffected by `legal.lawyer.id`
values (SC-002), directly at the SQL-predicate level, without mutating `legal.lawyer`.

**Independent Test**: Run `python -m src.quality.verify_reference_integrity` and confirm the
id-reload-invariance line for every embedded column prints `[PASS]`.

### Implementation for User Story 1

- [X] T007 [US1] In `src/quality/verify_reference_integrity.py`, add
      `check_id_reload_invariance(engine, column: str) -> bool`: using the helpers from Phase 2,
      evaluate `_reference_distance_sql` for the same probe embedding literal under two distinct
      synthetic `id` values outside the real serial range (e.g. `-1` and `-2` — these values are
      never passed to the actual query since the predicate never references `id`; they exist
      only to document "this is evaluated as if it were two different lawyer rows") and assert
      the boolean match/no-match outcome is identical for both
- [X] T008 [US1] In `src/quality/verify_reference_integrity.py`'s `main()`, loop
      `src.config.EMBEDDED_COLUMNS` calling `check_id_reload_invariance` for each, reporting each
      via `_report(f"id_reload_invariance[{column}]", passed)`
- [X] T009 [US1] Run `.venv/bin/python -m src.quality.verify_reference_integrity` and confirm
      every `id_reload_invariance[*]` line prints `[PASS]`; if any fails, fix the offending
      reference-selection logic (most likely in
      `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`) and re-run —
      this is the "close the gap" step research.md flags as the actual defect risk

**Checkpoint**: SC-002 is verified and automatically re-checkable going forward; User Story 1 is
independently complete.

---

## Phase 4: User Story 2 - Per-row lookups are the only legitimate use of id (Priority: P2)

**Goal**: Produce the written audit (FR-007) classifying every `id`/`lawyer_id` reference across
the similarity/reference-embedding code paths as row-identity or reference-binding, with zero
reference-binding findings (SC-003).

**Independent Test**: Open `specs/004-reference-embedding-integrity/audit.md` and confirm every
row is classified, with zero rows marked "reference-binding".

### Implementation for User Story 2

- [X] T010 [P] [US2] Fill in `specs/004-reference-embedding-integrity/audit.md`'s classification
      table for `src/quality/similarity_checks.py` (`NEAR_DUPLICATE_CHECK`,
      `_consistency_query_for`/`EMBEDDING_CONSISTENCY_CHECK`, `PRACTICE_AREAS_OUTLIER_CHECK`),
      using the table already drafted in `specs/004-reference-embedding-integrity/research.md`
      as source content, quoting the exact `JOIN ... ON ... lawyer_id = ...` clause for each and
      classifying it "row-identity"
- [X] T011 [P] [US2] Fill in the same table for
      `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`
      (`ColumnEmbeddingMatchesReferenceSet._sqlalchemy`), quoting the `.where(ref.c.field_name ==
      field_name)` selection clause and classifying it "N/A — no id/lawyer_id reference present"
- [X] T012 [P] [US2] Fill in the same table for `src/build_reference_embeddings.py`
      (`INSERT_SQL_TEMPLATE`'s `JOIN {embedding_row_table} e ON e.lawyer_id = l.id`), classifying
      it "row-identity, build-time only — the resulting `legal.lawyer_embedding` row carries no
      `id` forward"
- [X] T013 [US2] Add a closing summary line to `specs/004-reference-embedding-integrity/audit.md`
      stating the total count of rows classified, and confirming 0 are classified
      "reference-binding" (or, if any are found during T010-T012, listing the finding and the fix
      applied) — this is the SC-003 pass/fail statement

**Checkpoint**: SC-003 is verified via a readable, reviewable document; User Story 2 is
independently complete (no dependency on the script from US1/US3).

---

## Phase 5: User Story 3 - Any embedded column works uniformly (Priority: P3)

**Goal**: Prove the fail-closed behavior for an empty reference bucket (SC-004, FR-005) and that
every currently-registered embedded column has exactly one reference-match check with no
per-column special-casing (SC-001, FR-006).

**Independent Test**: Run `python -m src.quality.verify_reference_integrity` and confirm the
empty-bucket and coverage lines for every embedded column print `[PASS]`.

### Implementation for User Story 3

- [X] T014 [US3] In `src/quality/verify_reference_integrity.py`, add
      `check_empty_bucket_fails_closed(engine, column: str) -> bool`: open a transaction, `DELETE
      FROM legal.lawyer_embedding WHERE field_name = :field_name` scoped to that transaction,
      evaluate `_reference_distance_sql` for the probe embedding literal, assert it reports
      "no match", then roll back the transaction (never commit) so `legal.lawyer_embedding` is
      left unchanged — satisfies Constitution Principle II (no manual cleanup needed)
- [X] T015 [US3] In `src/quality/verify_reference_integrity.py`, add
      `check_reference_check_coverage() -> bool`: import `src.quality.reference_checks.REFERENCE_CHECKS`
      and assert its set of `column` values equals `set(src.config.EMBEDDED_COLUMNS)` exactly
      (no missing column, no extra/stale entry)
- [X] T016 [US3] In `src/quality/verify_reference_integrity.py`'s `main()`, loop
      `src.config.EMBEDDED_COLUMNS` calling `check_empty_bucket_fails_closed` for each (reporting
      `empty_bucket_fails_closed[{column}]`), then call `check_reference_check_coverage` once
      (reporting `reference_check_coverage`); after all checks are reported, exit `sys.exit(0)`
      if every result passed, else `sys.exit(1)` — same CI-gate contract as `run_checks.py`
- [X] T017 [US3] Run `.venv/bin/python -m src.quality.verify_reference_integrity` and confirm
      every `empty_bucket_fails_closed[*]` and `reference_check_coverage` line prints `[PASS]`,
      and the process exits `0`

**Checkpoint**: SC-001 and SC-004 are verified; all three user stories are independently complete
and the full script is runnable end-to-end.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Confirm nothing regressed and the feature's own quickstart works as documented.

- [X] T018 Run `.venv/bin/python -m src.quality.run_batch_checks` again and confirm `Overall
      result: PASS` still holds — no regression to the existing production checkpoint (plan.md
      Constraints)
- [X] T019 Walk through `specs/004-reference-embedding-integrity/quickstart.md` exactly as
      written (fresh eyes) and fix any command or expected-output mismatch found against the
      actual behavior of `src/quality/verify_reference_integrity.py`
- [X] T020 [P] Add a one-line note to `specs/004-reference-embedding-integrity/audit.md` and to
      the `src/quality/verify_reference_integrity.py` module docstring cross-referencing each
      other, so a future reader lands on both the "what was found" (audit.md) and "how it's
      continuously verified" (the script) artifacts

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — can start immediately
- **Foundational (Phase 2)**: Depends on T001 (the script file must exist) — BLOCKS US1 and US3
  (US2 does not depend on Phase 2 at all, since it only edits `audit.md`)
- **User Stories (Phase 3-5)**: US1 and US3 depend on Phase 2; US2 depends only on T002 (Setup)
  and can start in parallel with Phase 2/US1/US3
- **Polish (Phase 6)**: Depends on US1, US2, and US3 all being complete

### User Story Dependencies

- **User Story 1 (P1)**: Depends on Foundational (Phase 2). No dependency on US2/US3.
- **User Story 2 (P2)**: Depends only on T002 (Setup). Independent of US1/US3 — can be done first,
  last, or in parallel.
- **User Story 3 (P3)**: Depends on Foundational (Phase 2). Independent of US1/US2, but T015/T016
  share `main()` with US1's T008, so if done in parallel, coordinate edits to the same function
  (see note below).

### Parallel Opportunities

- T002 (US2 setup) can run in parallel with T001/T003 (Setup)
- T010, T011, T012 (US2's three audit-table fills) can all run in parallel — different table
  rows, same file, but non-overlapping content
- Once Phase 2 is done, US1 (T007-T009) and US3 (T014-T017) can be developed in parallel by
  different people, provided both coordinate on `main()`'s single loop body (T008 and T016 both
  add a call inside the same `for column in EMBEDDED_COLUMNS:` loop and should be merged rather
  than one overwriting the other)
- US2 (T010-T013) can run fully in parallel with US1 and US3 the whole time — different file
  (`audit.md` vs. `verify_reference_integrity.py`)

---

## Parallel Example: User Story 2

```bash
# All three can run together — same file, disjoint table rows:
Task: "Fill audit.md classification for src/quality/similarity_checks.py"
Task: "Fill audit.md classification for expect_column_embedding_to_match_reference_set.py"
Task: "Fill audit.md classification for src/build_reference_embeddings.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (T001-T003)
2. Complete Phase 2: Foundational (T004-T006)
3. Complete Phase 3: User Story 1 (T007-T009)
4. **STOP and VALIDATE**: `id_reload_invariance[*]` all `[PASS]` — SC-002 is proven
5. This alone already delivers the spec's core ask ("make sure the code doesn't bind to
   lawyer.id") for the reference-match path specifically

### Incremental Delivery

1. Setup + Foundational → foundation ready
2. Add User Story 1 → validate independently → SC-002 proven (MVP)
3. Add User Story 2 → validate independently → SC-003 proven (audit.md complete)
4. Add User Story 3 → validate independently → SC-001 + SC-004 proven
5. Polish → confirm no regression, finalize quickstart

---

## Notes

- [P] tasks touch different files, or disjoint regions of `audit.md` — safe to parallelize
- No new dependencies are added (plan.md Technical Context) — do not add pytest or any other
  package to `requirements.txt` as part of these tasks
- The empty-bucket check (T014) MUST use a rolled-back transaction, never `TRUNCATE`/`DELETE`
  without a surrounding transaction that is rolled back — `legal.lawyer_embedding` is shared,
  real data and must be left exactly as found (Constitution Principle II, plan.md Constraints)
- Commit after each task or logical group
- If T009 or T017 ever finds a genuine `[FAIL]`, treat it as a real defect: stop, fix the
  underlying query/expectation file, re-run, and record the finding in `audit.md` (T013) — do not
  weaken the check to make it pass
