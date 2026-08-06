# Quickstart: Negative Test Dataset for Quality Gate Validation

Validates that `lawyer_batch_suite`'s reference-embedding check
(`src/quality/run_batch_checks.py`, specifically `expect_column_embedding_to_match_reference_set`)
really does fail on deliberately bad data, using a generated dataset of 75 good + 25 wrong
`legal.lawyer` records (spec `005-negative-dataset-ge-validation`). This feature targets
`lawyer_batch_suite` only — the separate `lawyer_suite`/`run_checks.py` checkpoint is out of
scope (see spec Assumptions).

## Prerequisites

- Docker Compose stack running (Postgres + pgvector): `docker-compose up -d`
- Python virtualenv with `requirements.txt` installed: `.venv/bin/pip install -r requirements.txt`
- The reference corpus already built (`legal.lawyer_embedding` populated) per the project's
  normal setup — this feature doesn't (re)build it, only validates against it:

  ```bash
  .venv/bin/python -m src.build_reference_embeddings --truncate
  ```

## 1. Generate and insert the negative dataset

```bash
.venv/bin/python -m src.generate_negative_dataset --good 75 --wrong 25 --seed 42 --truncate
```

**Expected outcome**: `legal.lawyer` contains exactly 100 rows, all tagged with `[NEGTEST]` in
`name` and `@negtest.pgquality.local` in `email`. A manifest is written to
`gx/uncommitted/negative_dataset_manifest.json` listing each of the 25 wrong records and its
`violation_type` (see `data-model.md`).

## 2. Generate embeddings for the inserted rows

The reference-embedding check operates on `legal.lawyer_with_embeddings`, so every inserted row
needs a per-row embedding before it can be evaluated at all:

```bash
.venv/bin/python -m src.generate_embeddings
```

**Expected outcome**: every row in `legal.lawyer`, including the 100 just inserted, has a
matching row in `legal.lawyer_embedding_row`.

## 3. Run the existing batch-suite checkpoint (unmodified)

```bash
.venv/bin/python -m src.quality.run_batch_checks
```

**Expected outcome**:
- `Overall result: FAIL` (this is the correct, expected result — proves the gate is not a
  rubber stamp).
- The printed per-expectation results include failures for:
  `expect_column_values_to_be_in_set` (title, ~7 unexpected), and three separate
  `expect_column_embedding_to_match_reference_set` failures — one each for `name`, `firm_name`,
  and `practice_areas` (~6 unexpected each).
- Cross-check: open `gx/uncommitted/negative_dataset_manifest.json` and confirm every
  `violation_type` present there corresponds to one of the failing expectation types printed
  above, and that the unexpected-row counts match the manifest's per-`violation_type` counts
  (SC-002/SC-003).

## 4. Reproduce and confirm determinism (SC-004)

Save a copy of the manifest after step 1 (`cp gx/uncommitted/negative_dataset_manifest.json
/tmp/manifest_run1.json`), rerun step 1 with the same flags, and
`diff /tmp/manifest_run1.json gx/uncommitted/negative_dataset_manifest.json` — **expected
outcome**: no diff.

## 5. Clean up the inserted test rows (SC-005)

```bash
.venv/bin/python -m src.generate_negative_dataset --cleanup
```

**Expected outcome**: every row with `name LIKE '[NEGTEST]%'` is deleted; verify with a
before/after count, e.g.:

```bash
.venv/bin/python -c "
from sqlalchemy import text
from src.db import get_engine
with get_engine().connect() as c:
    print(c.execute(text(\"SELECT count(*) FROM legal.lawyer WHERE name LIKE '[NEGTEST]%'\")).scalar())
"
```

should print `0` after cleanup.

## 6. Confirm no regression on ordinary (non-negative) data

```bash
.venv/bin/python -m src.generate_synthetic_data --truncate
.venv/bin/python -m src.generate_embeddings
.venv/bin/python -m src.quality.run_batch_checks
```

**Expected outcome**: `Overall result: PASS` — unchanged from before this feature; this feature
adds a way to *test* the gate, it does not change the gate's behavior on clean data.
