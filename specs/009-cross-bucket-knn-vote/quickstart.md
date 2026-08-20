# Quickstart: Cross-Bucket k-NN Vote for Field-Assignment Checking

Validates the feature end-to-end using the scenarios from `spec.md`'s User Stories. Pilot scope:
`practice_areas` and `education` only.

## Prerequisites

- Docker Compose Postgres stack running, `legal.lawyer` populated with data, `legal.lawyer_reference_corpus`
  built (`python -m src.build_reference_corpus`).
- Project virtualenv active (`source .venv/bin/activate`) with dependencies installed.
- `.env` configured with the database connection, same as every other `src/quality` script.

## Step 1 — Baseline: confirm today's 1-NN behavior on a clean dataset (SC-002 baseline)

```
python -m src.quality.run_batch_checks
```

**Expected**: `expect_column_value_matches_own_field_bucket -> practice_areas` and
`-> education` both PASS on unmodified data. Note this run's overall pass/fail line — it is the
before-baseline for Step 4.

## Step 2 — Confirm the vote is bucket-size-invariant (User Story 2, SC-003)

Pick any row's `education` value and, without changing the reference corpus's actual nearest
examples, roughly double `practice_areas`'s bucket size by duplicating a batch of its existing
rows in `legal.lawyer_reference_corpus` (same text/vector, just more copies):

```sql
INSERT INTO legal.lawyer_reference_corpus (practice_areas, practice_areas_vector, curated_by)
SELECT practice_areas, practice_areas_vector, curated_by
FROM legal.lawyer_reference_corpus
WHERE practice_areas_vector IS NOT NULL
LIMIT 50;
```

Re-run the manual CLI check (Step 3 below) against the same test value before and after this
insert.

**Expected**: `own_field_score`/`other_field_score`/`winning_field` for that fixed test value are
unchanged before and after — the k-th-NN score depends on which examples are closest, not how
many duplicates now sit in the bucket. Then delete the duplicated rows to restore the corpus:

```sql
DELETE FROM legal.lawyer_reference_corpus WHERE id IN (
  SELECT id FROM legal.lawyer_reference_corpus
  WHERE practice_areas_vector IS NOT NULL
  ORDER BY id DESC LIMIT 50
);
```

## Step 3 — Manual CLI reflects the new vote for the pilot pair (User Story 1/3, FR-009)

```
python -m src.quality.check_value
```

**Expected**: choosing `practice_areas` or `education` and typing a value now reports one of
three outcomes — `PASS`, `FAIL` (naming the winning field, its score, and the nearest reference
example's text), or `INCONCLUSIVE` (naming both buckets' scores) — instead of the old binary
PASS/FAIL. Every other field in the menu behaves exactly as before (unaffected, FR-007).

## Step 4 — Catch a value that clears its own bucket but wins elsewhere (User Story 1, SC-001)

Construct a synthetic value likely to score closely on both buckets — for example, a short,
generic phrase that could read as either a specialty or a credential — and check it via the CLI
(Step 3) against its intended field. If it is not yet a clear win for the *other* field, adjust
wording until `other_field_score` is measurably smaller than `own_field_score` by more than
`VOTE_MARGIN`.

Then insert a row with that value stored under its *own* field and re-run the batch gate:

```
python -m src.quality.run_batch_checks
```

**Expected**: `expect_column_value_matches_field_bucket_by_knn_vote -> <own_field>` reports FAIL
for that row, naming the other pilot field as `winning_field` — a case the prior 1-NN-only
expectation would need the value to fail *every single* reference example in its own bucket to
catch, which a value this plausible would not have triggered.

## Step 5 — Confirm an inconclusive vote is reported honestly, not forced (User Story 3, SC-004)

Using the CLI (Step 3), find or construct a value whose `own_field_score` and `other_field_score`
differ by less than `VOTE_MARGIN` (0.05 by default).

**Expected**: the CLI reports `INCONCLUSIVE`, not `PASS` or `FAIL`, and names both competing
fields and their scores. If run through the batch gate on a real row, the checkpoint report
marks that row/field `not_checkable` (inconclusive-vote reason, distinct from the existing
thin-bucket `not_checkable` reason) and it does **not** count toward the run's pass/fail exit
code.

## Step 6 — Confirm the other ten fields and other checks are unaffected (FR-007, FR-010)

```
python -m src.quality.run_batch_checks
```

**Expected**: every field other than `practice_areas`/`education` still runs under
`expect_column_value_matches_own_field_bucket`, with pass/fail outcomes identical to a pre-change
baseline on unchanged data (SC-002).

```
python -m src.quality.run_checks
```

**Expected**: the near-duplicate-name and practice-areas-outlier `UnexpectedRowsExpectation`
results (`lawyer_suite`, distinct from the field-assignment gate exercised above) are unchanged —
this feature touches neither `src/quality/similarity_checks.py` nor the validation-time encoding
step that feeds it.

## Related references

- Design rationale: [research.md](./research.md)
- Data/entity shapes: [data-model.md](./data-model.md)
- New expectation contract: [contracts/knn_vote_expectation.md](./contracts/knn_vote_expectation.md)
