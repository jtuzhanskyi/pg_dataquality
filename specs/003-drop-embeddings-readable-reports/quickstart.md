# Quickstart: Validate Drop Stored Lawyer Embeddings and Readable Quality Reports

## Prerequisites

- Docker Compose stack up: `docker compose up -d` (Postgres + pgvector on the port in `.env`).
- Python environment with `requirements.txt` installed (`.venv` already present in this repo).
- Existing synthetic data and embeddings already generated (or willing to regenerate them fresh).

## 1. Apply the schema migration

```bash
# Run sql/004_move_row_embeddings.sql against the database (creates
# legal.lawyer_embedding_row, backfills it, then drops the *_embedding columns
# from legal.lawyer).
```

**Expected outcome**: `\d legal.lawyer` no longer lists any `*_embedding` column;
`\d legal.lawyer_embedding_row` lists the 11 `vector(384)` columns keyed by `lawyer_id`.

## 2. Confirm no data loss (SC-002)

```bash
# Compare row counts and a spot-check of descriptive columns on legal.lawyer
# before/after the migration (row count and non-null counts per descriptive
# column should be unchanged).
```

## 3. Regenerate/verify embeddings still populate correctly

```bash
python -m src.generate_embeddings
```

**Expected outcome**: prints one line per embedded column showing rows embedded; embeddings land
in `legal.lawyer_embedding_row`, not on `legal.lawyer`.

## 4. Rebuild the reference corpus (if used) and re-run the quality checkpoints

```bash
python -m src.build_reference_embeddings --truncate
python -m src.quality.run_checks       # lawyer_suite (structural + similarity checks)
python -m src.quality.run_batch_checks # lawyer_batch_suite (reference-embedding match)
```

**Expected outcome**: both checkpoints run to completion with the same pass/fail semantics as
before the change (SC-003) — near-duplicate, consistency, and outlier checks still fire on
deliberately corrupted data, and reference-match checks still fire on an out-of-distribution value.

## 5. Confirm human-readable "Unexpected value" (US2 / SC-004, SC-005)

1. Deliberately corrupt one row's `title` to an out-of-distribution value (e.g. `"Definitely Not A
   Real Title"`), matching the regression-test pattern already used for the `expect_column_values
   _to_be_in_set` check on `title`.
2. Re-run the batch checkpoint (`python -m src.quality.run_batch_checks`).
3. Open the generated Data Docs HTML (or inspect the validation result JSON) for the
   `expect_column_embedding_to_match_reference_set` failure.

**Expected outcome**: the "Unexpected value" / `partial_unexpected_list` entry shows the actual
corrupted text value (e.g. `"Definitely Not A Real Title"`), not a vector/array of floats, and the
failing row is still identifiable by `id` via `unexpected_index_list` — reproducing, in reverse,
the exact vector-shaped result seen today in
`gx/uncommitted/validations/lawyer_batch_suite/__none__/20260805T185942.590965Z/pg_quality-lawyer.json`.
