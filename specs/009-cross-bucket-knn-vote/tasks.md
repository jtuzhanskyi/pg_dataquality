---

description: "Task list for Cross-Bucket k-NN Vote for Field-Assignment Checking"

---

# Tasks: Cross-Bucket k-NN Vote for Field-Assignment Checking

**Input**: Design documents from `/specs/009-cross-bucket-knn-vote/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/knn_vote_expectation.md, quickstart.md

**Tests**: Not requested in the feature specification and no automated test suite exists in this
project (see plan.md Technical Context) — no test tasks are included. Verification is via the
`quickstart.md` manual scenarios, referenced inline per task and run end-to-end in the Polish
phase (T014).

**Organization**: Tasks are grouped by user story (spec.md) to enable independent implementation
and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

Single project (per plan.md Project Structure): one new module (`src/quality/knn_vote.py`), one
new GX expectation plugin (`gx/plugins/expectations/expect_column_value_matches_field_bucket_by_knn_vote.py`),
and edits to existing modules under `src/` and `src/quality/`. No new top-level directories, no
`tests/` (none exists in this repo), no SQL migration (reads existing tables only).

---

## Phase 1: Setup

No setup tasks — this feature adds two new files and edits existing modules; nothing needs
scaffolding before the Foundational phase.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Declare the pilot's configuration and the shared k-th-NN scoring/decision logic
exactly once (Constitution Principle IV), since all three user stories exercise the same
underlying mechanism from different angles (correctness, bucket-size invariance, honest
rejection).

**⚠️ CRITICAL**: No user story work can begin until this phase is complete.

- [X] T001 In `src/config.py`, add three new constants immediately after `MIN_REFERENCE_EXAMPLES`:
  `KNN_VOTE_FIELD_PAIR: tuple[str, str] = ("practice_areas", "education")`,
  `K_NEIGHBORS: int = MIN_REFERENCE_EXAMPLES`, and `VOTE_MARGIN: float = 0.05`; add an
  `assert K_NEIGHBORS <= MIN_REFERENCE_EXAMPLES` immediately below them so the k-th neighbor can
  never be requested from a bucket smaller than the checkable floor (data-model.md "New
  configuration constants", research.md R3).
- [X] T002 Create `src/quality/knn_vote.py` implementing (data-model.md `FieldAssignmentVote`,
  research.md R2/R4):
  - `kth_nn_distance(conn, field: str, vector, k: int) -> float`: `SELECT <field>_vector <=> :v
    AS distance FROM legal.lawyer_reference_corpus WHERE <field>_vector IS NOT NULL ORDER BY
    distance ASC LIMIT :k` (parameterized on `field`, since `field` is always one of the two
    hardcoded `KNN_VOTE_FIELD_PAIR` members, never user input) and return the last (k-th) row's
    distance.
  - `nearest_reference_text(conn, field: str, vector) -> str`: the single closest reference
    example's source text in `field`'s bucket (`ORDER BY distance ASC LIMIT 1`), for the mismatch
    debuggability requirement (contracts/knn_vote_expectation.md Result).
  - `FieldAssignmentVote` frozen dataclass with fields `own_field`, `own_field_score`,
    `other_field`, `other_field_score`, `margin`, `winning_field`, `outcome` (one of
    `"pass"`/`"mismatch"`/`"not_checkable"`), `nearest_reference_text` (`None` unless
    `outcome == "mismatch"`).
  - `vote(conn, vector, own_field: str, k: int = K_NEIGHBORS, margin: float = VOTE_MARGIN) ->
    FieldAssignmentVote`: `own_field`/`other_field` derived from `KNN_VOTE_FIELD_PAIR`; computes
    both scores via `kth_nn_distance`; applies the decision rule from research.md R4 (margin <
    threshold → `not_checkable`; smaller score wins by >= margin → `pass` if winner is
    `own_field` else `mismatch`, populating `nearest_reference_text` only for `mismatch`).

**Checkpoint**: `src.config.KNN_VOTE_FIELD_PAIR`/`K_NEIGHBORS`/`VOTE_MARGIN` are importable and
`src.quality.knn_vote.vote()` is callable and unit-runnable from a Python shell against the live
corpus — user story implementation can now begin.

---

## Phase 3: User Story 1 - Catch a value that is plausible for its own field but stronger elsewhere (Priority: P1) 🎯 MVP

**Goal**: `practice_areas` and `education` are classified by a k-th-nearest-neighbor vote between
just those two buckets instead of the existing 1-NN argmin across all twelve fields; a value that
clears its own bucket's argmin check but is a stronger k-NN match for the other pilot field is now
reported as a mismatch, naming the winning field and its nearest reference example.

**Independent Test**: Construct a synthetic value that would have passed the existing
`expect_column_value_matches_own_field_bucket` check for its recorded field but scores measurably
closer under the k-th-NN vote to the other pilot field; confirm the new expectation reports FAIL
naming that field and its nearest reference text (quickstart.md Step 4).

### Implementation for User Story 1

- [X] T003 [P] [US1] Create
  `gx/plugins/expectations/expect_column_value_matches_field_bucket_by_knn_vote.py`, mirroring
  `expect_column_value_matches_own_field_bucket.py`'s shape (contracts/knn_vote_expectation.md):
  a `ColumnMapMetricProvider` whose SQL condition, for the row's validation-time-encoded vector
  (read from `legal.lawyer_validation_vectors` by `id`/`column` the same way the expectation it
  complements does), calls into `src.quality.knn_vote.vote()`'s logic and evaluates to `TRUE` for
  `outcome == "pass"`, `FALSE` for `outcome == "mismatch"`, and `NULL` for
  `outcome == "not_checkable"`. Empirically verify (per this project's "measured live"
  convention, e.g. `docs/vector-data-quality-alternatives.md` §2.3) that Great Expectations'
  `ColumnMapExpectation` excludes `NULL` condition results from the unexpected-row count rather
  than treating them as failures — record the finding in a code comment either way, and if `NULL`
  is *not* excluded, adjust the condition to explicitly filter inconclusive rows out of the
  applicable population instead (e.g. via `WHERE <inconclusive-margin> IS NOT TRUE`-style
  filtering in the metric domain) so `not_checkable` rows never count as a failure
  (Constitution Principle V). Define `ExpectColumnValueMatchesFieldBucketByKnnVote` with kwargs
  `column`, `k` (default `K_NEIGHBORS`), `margin` (default `VOTE_MARGIN`), and
  `catch_exceptions=False` set wherever it's added to a suite (same existing-practice requirement
  as its sibling expectation). Depends on T002.
- [X] T004 [US1] In `src/quality/reference_checks.py`'s `build_reference_checks()`, for each
  `field` in `target_fields`: if `field in KNN_VOTE_FIELD_PAIR` (import from `src.config`), emit
  `ExpectColumnValueMatchesFieldBucketByKnnVote(column=field, description=...)`; otherwise emit
  the existing `ExpectColumnValueMatchesOwnFieldBucket(column=field, description=...)` as today —
  both expectation types coexist in the same suite. Depends on T003.
- [X] T005 [US1] In `src/quality/run_batch_checks.py`, add a
  `FIELD_ASSIGNMENT_KNN_VOTE_EXPECTATION_TYPE = "expect_column_value_matches_field_bucket_by_knn_vote"`
  constant and a `_print_knn_vote_detail()` function (parallel to
  `_print_field_assignment_detail()`) that, for each failing row, prints the offending value
  alongside `winning_field`, `own_field_score`, `other_field_score`, `margin`, and
  `nearest_reference_text` (reusing `src.quality.knn_vote.vote()` for the lookup, keyed by
  `lawyer_id`/`column` the same way `nearest_match()` is looked up today); call it from `run()`'s
  per-expectation loop when `exp_type == FIELD_ASSIGNMENT_KNN_VOTE_EXPECTATION_TYPE` and the
  expectation failed, alongside the existing branch for
  `FIELD_ASSIGNMENT_EXPECTATION_TYPE`. Depends on T003, T004.
- [X] T006 [US1] In `src/quality/field_match.py`, extend `classify_value()` (or add a sibling
  function used by `check_value.py` when the selected field is in `KNN_VOTE_FIELD_PAIR`) to embed
  the typed value and call `src.quality.knn_vote.vote()` instead of the existing 1-NN
  `_NEAREST_FIELD_SQL` ranking for that field; return a result shape `check_value.py` can render
  (own/other field, scores, outcome, nearest reference text). Depends on T002.
- [X] T007 [US1] In `src/quality/check_value.py`'s `run_one_check()`, when `selected_field` is in
  `KNN_VOTE_FIELD_PAIR` (import from `src.config`), call T006's new classification path instead of
  `classify_value()` and print `PASS`/`FAIL` exactly as today for those two outcomes (mirroring the
  existing message format, adding the winning field's nearest reference text on FAIL); for
  `outcome == "not_checkable"`, print a plain placeholder line (e.g.
  `f'INCONCLUSIVE — "{value}" is not clearly {selected_field} or the alternative"'`) — refining
  this message with both fields' scores is User Story 3's job (T011), not required for this
  story's acceptance. Depends on T006.
- [X] T008 [US1] Manual verification (quickstart.md Step 4): via
  `python -m src.quality.check_value`, construct a value for `practice_areas` or `education` that
  is measurably closer (by more than `VOTE_MARGIN`) to the *other* pilot field's bucket than its
  own; confirm `check_value.py` reports FAIL naming the other field. Insert a row with that value
  under its own field in `legal.lawyer` and run `python -m src.quality.run_batch_checks`; confirm
  `expect_column_value_matches_field_bucket_by_knn_vote` reports FAIL for that row, with T005's
  detail line naming the winning field and its nearest reference text. Depends on T003–T007.

**Checkpoint**: User Story 1 is fully functional and independently testable — the pilot pair now
classifies by cross-bucket k-NN vote instead of 1-NN argmin, and a constructed cross-field value
is caught with a debuggable failure report.

---

## Phase 4: User Story 2 - Trust the result regardless of uneven bucket sizes (Priority: P1)

**Goal**: Confirm the k-th-NN vote's winning bucket and margin for a fixed test value do not
change when a competing bucket's curated example count changes without its nearest examples
changing — the property the scoring formula (T002) was chosen specifically to guarantee.

**Independent Test**: Take a fixed test value, roughly double one pilot field's reference-corpus
row count by duplicating existing rows (same text/vectors), and confirm the vote's winning field,
scores, and margin for that value are unchanged before and after (quickstart.md Step 2).

### Implementation for User Story 2

- [X] T009 [US2] Code-review confirmation (no production code expected to change): verify that
  every call site of `kth_nn_distance()` (T002, used by T003 and T006) always passes
  `k=K_NEIGHBORS` and never a value derived from the candidate bucket's current row count — the
  invariance property depends on `k` being fixed, not scaled to bucket size. If any call site is
  found passing a bucket-size-derived `k`, fix it in `src/quality/knn_vote.py`. Depends on T002,
  T003, T006.
- [X] T010 [US2] Manual verification (quickstart.md Step 2): using
  `python -m src.quality.check_value`, record `own_field_score`/`other_field_score`/
  `winning_field` for a fixed test value against `practice_areas`/`education`. Run the `INSERT
  ... SELECT ... LIMIT 50` duplication from quickstart.md Step 2 against one pilot field's bucket
  in `legal.lawyer_reference_corpus`, re-run the same CLI check, and confirm all three values are
  unchanged. Delete the duplicated rows afterward to restore the corpus. Depends on T006, T007,
  T009.

**Checkpoint**: User Stories 1 AND 2 both hold — the vote both catches cross-field values (US1)
and does so without being biased by bucket-size disparity (US2).

---

## Phase 5: User Story 3 - Report an inconclusive vote honestly (Priority: P2)

**Goal**: A near-tied vote between `practice_areas` and `education` is surfaced as a distinct
"inconclusive" outcome — with both competing fields' scores visible — in both the manual CLI and
the batch gate's report, and is never silently folded into a pass or a fail.

**Independent Test**: Construct a value whose two pilot-field scores differ by less than
`VOTE_MARGIN`; confirm the CLI reports it as inconclusive (naming both fields and scores) and that
a real row in this state appears in the batch gate's report as a distinct not-checkable reason,
without affecting the checkpoint's pass/fail exit code (quickstart.md Step 5).

### Implementation for User Story 3

- [X] T011 [P] [US3] In `src/quality/check_value.py`'s `run_one_check()`, replace T007's
  placeholder inconclusive message with one naming both `own_field`/`other_field` and their
  `own_field_score`/`other_field_score` (e.g.
  `f'INCONCLUSIVE — "{value}" scores nearly equally for {selected_field} ({own_score:.4f}) and '
  f'{other_field} ({other_score:.4f})'`). Depends on T007.
- [X] T012 [US3] Add `inconclusive_rows(engine) -> list[dict]` to `src/quality/knn_vote.py`: for
  each row currently encoded in `legal.lawyer_validation_vectors` for either pilot field, compute
  the vote and collect those with `outcome == "not_checkable"` (row id, field, both scores,
  margin). In `src/quality/run_batch_checks.py`'s `run()`, after the existing "NOT CHECKABLE
  (insufficient reference-corpus coverage)" summary line, add a new, distinctly-labeled line
  (e.g. `"INCONCLUSIVE VOTE (margin below threshold): <count> row(s) — see Data Docs for
  detail"`) listing this run's inconclusive rows, clearly distinguished from the existing
  coverage-based not-checkable reason (contracts/knn_vote_expectation.md Result). Depends on
  T002, T005.
- [X] T013 [US3] Manual verification (quickstart.md Step 5): via the CLI, find or construct a
  value whose two scores differ by less than `VOTE_MARGIN`; confirm T011's message. Insert a row
  with that value in `legal.lawyer` under one pilot field, run
  `python -m src.quality.run_batch_checks`, and confirm: (a) T012's new summary line lists that
  row, (b) the row's field-assignment expectation does not appear as a failure, and (c) the
  checkpoint's overall pass/fail result is unaffected by that row alone. Depends on T011, T012.

**Checkpoint**: All three user stories are independently functional — the vote catches genuine
mismatches (US1), is provably bucket-size-invariant (US2), and reports genuine ties honestly
rather than forcing a pass or fail (US3).

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Final end-to-end verification that spans all three stories and confirms no
regression to the ten fields and other checks this feature does not touch.

- [X] T014 Run `quickstart.md` Steps 1–6 end-to-end against the Docker-Compose Postgres
  environment: baseline run (Step 1), bucket-size-invariance check (Step 2, same as T010), CLI
  three-outcome behavior (Step 3), cross-field mismatch detection (Step 4, same as T008),
  inconclusive-vote reporting (Step 5, same as T013), and confirmation that the other ten
  embedded fields and the near-duplicate-name/practice-areas-outlier checks are unchanged from a
  pre-change baseline (Step 6, SC-002/FR-007/FR-010). Fix any discrepancy found in the files
  touched by T001–T012.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: None — no tasks.
- **Foundational (Phase 2)**: No dependencies — BLOCKS all user stories. T001 before T002 (T002's
  `vote()` reads the config constants T001 defines).
- **User Story 1 (Phase 3)**: Depends on Foundational (T001, T002). T003 depends on T002; T004
  depends on T003; T005 depends on T003, T004; T006 depends on T002; T007 depends on T006; T008
  (verification) depends on T003–T007.
- **User Story 2 (Phase 4)**: Depends on Foundational and, for verification, on User Story 1's
  T006/T007. T009 is a review/fix task over T002/T003/T006; T010 depends on T006, T007, T009.
- **User Story 3 (Phase 5)**: Depends on Foundational and User Story 1's T005/T007. T011 depends
  on T007; T012 depends on T002, T005; T013 depends on T011, T012.
- **Polish (Phase 6)**: Depends on all three user stories being complete.

### Within Each User Story

- US1: T003 → T004 → T005 (suite wiring depends on the expectation existing); T006 → T007 (CLI
  wiring depends on the shared classification path); T008 last (exercises the whole story).
- US2: T009 (review) before T010 (verification exercises the reviewed call sites).
- US3: T011 and T012 can run in parallel (different files); T013 depends on both.

### Parallel Opportunities

- T003 (US1, new GX plugin file) can start as soon as T002 lands, in parallel with nothing else
  in US1 (T004 depends on it).
- T006 (US1, `field_match.py`) can run in parallel with T003/T004/T005 (different files, both
  depend only on T002).
- T011 and T012 (US3) touch different files and can run in parallel once their respective
  dependencies (T007; T002+T005) are met.

---

## Parallel Example: User Story 1

```bash
# After T002 (Foundational) completes, launch together — different files:
Task: "Create the new GX expectation plugin using knn_vote.vote() (T003)"
Task: "Extend field_match.py's classify_value for the pilot pair (T006)"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 2: Foundational (T001, T002) — CRITICAL, blocks everything else
2. Complete Phase 3: User Story 1 (T003–T008)
3. **STOP and VALIDATE**: run quickstart.md Step 4
4. This already delivers the core value — `practice_areas`/`education` now classify by a
   bucket-size-invariant k-NN vote instead of 1-NN argmin, catching values the prior check missed.

### Incremental Delivery

1. Foundational → shared scoring/decision logic in place
2. User Story 1 → new expectation live, wired into the batch gate and CLI (MVP!)
3. User Story 2 → bucket-size invariance explicitly verified
4. User Story 3 → inconclusive votes reported honestly instead of forced pass/fail
5. Polish → full quickstart.md pass across all three stories plus the unaffected-fields regression
   check

## Notes

- [P] tasks touch different files with no shared state, given their listed dependencies are met.
- No test tasks: this feature added no automated tests (see plan.md Technical Context) —
  verification is the manual `quickstart.md` walkthrough, exercised incrementally per story
  (T008, T010, T013) and end-to-end in Polish (T014).
- Commit after each task or logical group.
- Avoid: reintroducing the k-th-NN SQL query or the pass/mismatch/not_checkable decision rule in
  more than one place — every consumer (T003's expectation, T006's CLI path, T012's reporting
  helper) must call `src.quality.knn_vote.vote()`/`kth_nn_distance()`, never a re-derived copy
  (Constitution Principle IV).
- Avoid: letting `K_NEIGHBORS` silently exceed a bucket's current row count anywhere outside the
  existing `MIN_REFERENCE_EXAMPLES` coverage precheck already enforced by
  `src/quality/coverage_checks.py` — T001's assertion and T009's review exist specifically to
  prevent this.
