---

description: "Task list template for feature implementation"
---

# Tasks: Reference-Embedding Semantic Quality Gate

**Input**: Design documents from `/specs/002-reference-embedding-quality-gate/`

**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, quickstart.md

**Tests**: No test tasks included — this project has no unit-test framework (per plan.md's
Technical Context); validation is via the quickstart.md scenarios (running the checkpoint against
seeded/deliberately-corrupted data), same convention as `001-lawyer-directory-quality`.

**Organization**: Tasks are grouped by user story (spec.md: US1 = build the corpus, US2 = gate
new data against it, US3 = make failures legible in Data Docs) to enable independent
implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Paths are absolute-from-repo-root, matching plan.md's Project Structure section

## Path Conventions

Single existing Python project — `sql/`, `gx/plugins/`, `src/` at repository root (no new
top-level structure; see plan.md § Project Structure).

---

## Phase 1: Setup

**Purpose**: Repository scaffolding needed before any story-specific code is written

- [X] T001 Create `gx/plugins/expectations/` directory with an empty `gx/plugins/expectations/__init__.py`, so it's importable as a package via the `plugins_directory: plugins/` entry already in `gx/great_expectations.yml` (confirmed: GX only adds `plugins/` to `sys.path`, it does not auto-discover expectations — see research.md)

**Checkpoint**: Directory scaffolding ready.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: The reference-corpus table must exist before either user story's code can run
against it — both `build_reference_embeddings.py` (US1) and the new checkpoint (US2) depend on it.

**⚠️ CRITICAL**: No user story work can be *run and verified* until this phase is complete
(code for US1/US2 can be written in parallel with this phase, but not executed/tested).

- [X] T002 Create migration `sql/003_add_lawyer_embedding.sql`: `legal.lawyer_embedding(id BIGSERIAL PK, field_name TEXT NOT NULL, embedding vector(384) NOT NULL)`, plus `ix_lawyer_embedding_field_name` (btree on `field_name`) and `ix_lawyer_embedding_embedding_hnsw` (`hnsw ... vector_cosine_ops`) — per data-model.md § Reference Embedding Sample. No foreign key to `legal.lawyer` (deliberate — see research.md § "Reference corpus shape").
- [X] T003 Apply the migration: `docker exec -i pg_quality_postgres psql -U pgquality -d pgquality < sql/003_add_lawyer_embedding.sql` (depends on T002); verify with `\d legal.lawyer_embedding` in `psql` per quickstart.md step 1.

**Checkpoint**: `legal.lawyer_embedding` exists and is empty — both user stories can now proceed.

---

## Phase 3: User Story 1 - Build a trusted reference corpus once (Priority: P1) 🎯 MVP

**Goal**: Populate `legal.lawyer_embedding` from a 5000-record trusted baseline, and guarantee it
survives future `legal.lawyer` truncate/reload cycles.

**Independent Test**: Run the build process against a 5000-record baseline, confirm a reference
sample exists for every descriptive attribute; then truncate-and-reload `legal.lawyer` and
confirm the corpus is unchanged (spec User Story 1, Scenarios 1–2; SC-001, SC-002).

### Implementation for User Story 1

- [X] T004 [US1] Implement `src/build_reference_embeddings.py`: CLI with a `--truncate` flag (clears `legal.lawyer_embedding` first); for each `Column` in `config.EMBEDDED_COLUMNS`, run `INSERT INTO legal.lawyer_embedding (field_name, embedding) SELECT '{column.name}', {embed_col} FROM legal.lawyer WHERE {embed_col} IS NOT NULL` — per data-model.md and research.md § "Reference corpus population." Reuse `src/db.py`'s `get_engine()`, following the same script structure/style as `src/generate_embeddings.py`.
- [X] T005 [US1] Run the baseline load and corpus build per quickstart.md steps 2–3: `python -m src.generate_synthetic_data --count 5000 --truncate --seed 42`, `python -m src.generate_embeddings`, `python -m src.build_reference_embeddings` (depends on T004); verify `SELECT field_name, count(*) FROM legal.lawyer_embedding GROUP BY field_name;` shows ~5000 rows per embedded column.
- [X] T006 [US1] Verify corpus survives a reload per quickstart.md step 5: reload `legal.lawyer` with a different seed (`generate_synthetic_data.py --truncate --seed 43`, default row count), re-run `generate_embeddings.py`, then re-check `legal.lawyer_embedding`'s row counts are **unchanged** from T005 (depends on T005) — proves SC-002 directly, before any checkpoint code (US2) exists to depend on it.

**Checkpoint**: Reference corpus is built, verified populated, and verified truncate-resistant —
independently testable and demonstrable without any of User Story 2/3's code existing yet.

---

## Phase 4: User Story 2 - Gate newly-loaded data against the reference corpus (Priority: P1)

**Goal**: A new, separate Great Expectations checkpoint that flags any row in `legal.lawyer`
whose embedded column isn't within threshold of the reference corpus.

**Independent Test**: Reload the directory with clean data and confirm the new checkpoint
passes; reload with one semantically-broken record and confirm it fails, identifying the record
(spec User Story 2, Scenarios 1–3; SC-003, SC-004).

### Implementation for User Story 2

- [X] T007 [P] [US2] Implement the metric provider in `gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py`: `ColumnEmbeddingMatchesReferenceSet(ColumnMapMetricProvider)` with `condition_metric_name = "column_values.embedding_matches_reference_set"`, `condition_value_keys = ("field_name", "distance_threshold")`, and a `@column_condition_partial(engine=SqlAlchemyExecutionEngine)` `_sqlalchemy` method building a correlated `EXISTS` against `sa.table("lawyer_embedding", sa.column("field_name"), sa.column("embedding"), schema="legal")` filtered by `field_name` and `ref.c.embedding.op("<=>")(column) < distance_threshold` — per data-model.md and research.md § "Custom Expectation." (depends on T001 for the containing package)
- [X] T008 [US2] In the same file, implement `ExpectColumnEmbeddingToMatchReferenceSet(ColumnMapExpectation)`: `map_metric = "column_values.embedding_matches_reference_set"`, `success_keys = ("field_name", "distance_threshold", "mostly")`, `default_kwarg_values = {"distance_threshold": 0.7, "mostly": 1.0}` (depends on T007, same file).
- [X] T009 [US2] Implement `src/quality/reference_checks.py`: `REFERENCE_DISTANCE_THRESHOLD = 0.7` constant, importing `ExpectColumnEmbeddingToMatchReferenceSet` from the plugin module and building `REFERENCE_CHECKS` — one instance per `col in config.COLUMNS if col.embed`, each with `column=embedding_column(col.name)`, `field_name=col.name`, `distance_threshold=REFERENCE_DISTANCE_THRESHOLD` (depends on T008). **Correction discovered during implementation** (verified empirically against the installed GX version, not assumed): `result_format`/`unexpected_index_column_names` set as a per-expectation constructor kwarg is silently ignored — it only takes effect when set once, globally, via `Checkpoint(result_format=...)`. Since one `result_format` applies to every expectation in the checkpoint, this module also exports `UNEXPECTED_INDEX_COLUMN_NAMES = ["id"] + [col.name for col in COLUMNS if col.embed]` (id + every descriptive column) for `run_batch_checks.py` to pass at the checkpoint level, so whichever column fails is visible in the report regardless of which expectation triggered it.
- [X] T010 [US2] Add `build_batch_suite()` to `src/quality/suite.py`: reuse existing not-null/title-in-set/row-count primitives from `build_suite()` for `REQUIRED_COLUMNS`, then `for exp in REFERENCE_CHECKS: suite.add_expectation(exp)`, importing from the new `reference_checks.py` (depends on T009). Deliberately excludes near-duplicate/embedding-consistency/practice_areas-outlier/email-uniqueness — those remain in the original `build_suite()` only.
- [X] T011 [US2] Implement `src/quality/run_batch_checks.py`, mirroring `src/quality/run_checks.py`'s structure: reuse `_get_or_create_asset`/`_get_or_create_batch_definition` (`whole_table`) against the same `pg_quality`/`lawyer` datasource/asset, build `build_batch_suite()`, a validation definition, and a checkpoint named `lawyer_batch_checkpoint` — passing `result_format={"result_format": "COMPLETE", "unexpected_index_column_names": reference_checks.UNEXPECTED_INDEX_COLUMN_NAMES}` on the Checkpoint itself (see T009 correction) — (replace-on-every-run), run it, print the same PASS/FAIL summary style, call `context.build_data_docs()`, print the Data Docs URL, and exit non-zero on failure (depends on T010).
- [X] T012 [US2] Run and verify per quickstart.md steps 4–5: `python -m src.quality.run_batch_checks` passes against the current (baseline) directory contents (depends on T006, T011); after the reload from T006, re-run `run_batch_checks.py` and confirm it still passes against the reloaded data.
- [X] T013 [US2] Inject a semantically-broken record and verify detection per quickstart.md step 6: update one row's `title` to a nonsensical value, null out and re-embed just that row's `title_embedding` via `generate_embeddings.py`, run `run_batch_checks.py`, and confirm it exits non-zero with `expect_column_embedding_to_match_reference_set` reported as failing for `title` (depends on T012). Verified: checkpoint exits non-zero, `title_embedding: 1 unexpected` printed, and the Data Docs HTML shows a real failing-row table with `id=1, title="Definitely Not A Real Title"`. **Known minor cosmetic side-effect** (not a regression, documented not fixed): because `unexpected_index_column_names` is one global setting for the whole checkpoint, the pre-existing structural `title`-in-set check's own optional failing-row sub-table is silently skipped by GX's renderer on the run where its domain column (`title`) collides with that shared list — its pass/fail icon and message still render correctly regardless.

**Checkpoint**: `lawyer_batch_checkpoint` exists, passes on clean data, and correctly fails +
identifies a semantically-broken record — independently testable and demonstrable.

---

## Phase 5: User Story 3 - See exactly what failed, in plain terms (Priority: P2)

**Goal**: Confirm the failure from User Story 2 is legible in the Data Docs HTML report (record
id + offending value, not a bare count), and confirm the existing `lawyer_checkpoint`/
`lawyer_suite` remain completely unaffected by all of the above.

**Independent Test**: Open the Data Docs report generated by the failing run from User Story 2
and confirm the failing row's `id`/`title` are visible without further querying; separately,
confirm the pre-existing checkpoint's results are unchanged (spec User Story 3, Scenarios 1–2;
SC-005, SC-006).

### Implementation for User Story 3

- [X] T014 [US3] Open the Data Docs URL printed by T013's run and verify `lawyer_batch_checkpoint`'s latest validation page shows a real failing-rows table for `expect_column_embedding_to_match_reference_set` — percent unexpected plus a row listing the flagged `id` and `title` value (via `unexpected_index_column_names` set in T009) — not blank/broken `content_block_type | styling | markdown` cells, per quickstart.md step 7 (depends on T013). Verified directly by reading the generated HTML (section for `title_embedding`): real header row (Unexpected Value / Count / id / name / firm_name / title / ...) with the actual failing row `id=1, title="Definitely Not A Real Title"` — a stark contrast to the existing `lawyer_checkpoint`'s `UnexpectedRowsExpectation` checks, confirmed separately to render as blank `content_block_type | styling | markdown` cells.
- [X] T015 [US3] Run `python -m src.quality.run_checks` (the pre-existing checkpoint) before and after all of the above changes, per quickstart.md step 8, and confirm identical suite name (`lawyer_suite`), checkpoint name (`lawyer_checkpoint`), expectation set, and pass/fail result on the same data — confirming FR-010/SC-006 (depends on T013; can be run any time after T003 for a "before" baseline). Verified: same 12 expectations (structural + 3 `unexpected_rows_expectation` similarity checks), all PASS, identical to pre-feature behavior. The "No group keys passed" rendering warning also seen here is Data Docs re-rendering the *historical* T013 failing run from this feature's own test data, not a change to `lawyer_suite`/`lawyer_checkpoint` itself.

**Checkpoint**: All three user stories are independently verified; the feature is complete.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — can start immediately.
- **Foundational (Phase 2)**: Depends on Setup (T001, for the plugin package path) only in that
  T001 is needed before T007 (US2) runs — T002/T003 (the SQL migration) have no dependency on
  T001. Foundational BLOCKS running/verifying either user story (code can be drafted in
  parallel).
- **User Story 1 (Phase 3)**: Depends on Foundational (T002/T003) completing before T005/T006 can
  be *run* (T004's code has no dependency).
- **User Story 2 (Phase 4)**: T007/T008 depend on Setup (T001) only; T009 depends on T008; T010
  depends on T009; T011 depends on T010; T012 depends on T011 **and** on User Story 1's T006
  (needs the reference corpus populated and reload-verified first); T013 depends on T012.
- **User Story 3 (Phase 5)**: Depends on User Story 2's T013 (needs a failing run to inspect) and
  on the pre-existing `lawyer_checkpoint` (no new dependency — T015 can run any time after T003).

### User Story Dependencies

- **User Story 1 (P1)**: No dependency on other stories — independently buildable and
  verifiable once Foundational (T002/T003) is done.
- **User Story 2 (P1)**: Code (T007–T011) only depends on Foundational + Setup; *running/
  verifying* it (T012) depends on User Story 1's corpus existing (T006).
- **User Story 3 (P2)**: Depends on User Story 2 having produced a failing run to inspect
  (T013); otherwise no new code of its own.

### Parallel Opportunities

- T007 is marked [P] (own new file, no other in-flight dependency once T001 is done).
- User Story 1's code task (T004) and User Story 2's code tasks (T007/T008) can be written in
  parallel by different people — they touch entirely different files — even though *running*
  User Story 2 end-to-end (T012) needs User Story 1's data (T006) to have happened first.

---

## Parallel Example: Foundational → User Story 1 / User Story 2 code

```bash
# Once T001–T003 are done, these can proceed in parallel (different files):
Task: "Implement src/build_reference_embeddings.py (T004)"
Task: "Implement gx/plugins/expectations/expect_column_embedding_to_match_reference_set.py (T007/T008)"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (T001)
2. Complete Phase 2: Foundational (T002–T003)
3. Complete Phase 3: User Story 1 (T004–T006)
4. **STOP and VALIDATE**: reference corpus exists, is populated, and survives a reload — this
   alone is a demonstrable, independently-valuable artifact (a reusable "known-good" embedding
   reference set), even before any check consumes it.

### Incremental Delivery

1. Setup + Foundational → corpus table ready.
2. User Story 1 → reference corpus built and reload-proven (MVP).
3. User Story 2 → new checkpoint gates new data against the corpus, pass/fail proven both ways.
4. User Story 3 → failure is legible in Data Docs, existing checkpoint proven unaffected.
5. Each story adds value without breaking the previous one — verified explicitly by T015 for the
   pre-existing checkpoint.

---

## Notes

- [P] tasks touch different files with no unfinished dependency.
- [Story] labels map every Phase 3+ task to spec.md's user stories for traceability.
- No test-framework tasks are included (see Tests note above) — verification is entirely via the
  concrete `psql`/CLI/Data-Docs steps in quickstart.md, referenced directly from each task.
- Commit after each task or logical group (per repository convention; do not batch unrelated
  files into one commit).
- Stop at each Checkpoint to validate that story independently before moving on.
