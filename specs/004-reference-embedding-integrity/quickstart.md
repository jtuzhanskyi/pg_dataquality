# Quickstart: Reference-Embedding Match Integrity

Validates that the reference-embedding match logic is truly decoupled from `legal.lawyer.id`
(spec `004-reference-embedding-integrity`), end-to-end.

## Prerequisites

- Docker Compose stack running (Postgres + pgvector): `docker-compose up -d`
- Python virtualenv with `requirements.txt` installed: `.venv/bin/pip install -r requirements.txt`
- Existing data present (synthetic data generated, embeddings built, reference corpus built) per
  the project's normal setup — this feature does not require fresh data, but the empty-bucket
  probe (below) needs the `legal.lawyer_embedding` table to exist:

  ```bash
  .venv/bin/python -m src.generate_synthetic_data
  .venv/bin/python -m src.generate_embeddings
  .venv/bin/python -m src.build_reference_embeddings --truncate
  ```

## Run the new verification script

```bash
.venv/bin/python -m src.quality.verify_reference_integrity
```

**Expected outcome**:
- Prints one line per embedded column confirming the `id`-reload-invariance check (SC-002)
  passed — i.e. the reference-match predicate returns the same result for two synthetic probe
  rows sharing an embedding but differing only in `id`.
- Prints one line per embedded column confirming the empty-bucket fail-closed check (SC-004)
  passed — i.e. every probe row fails the reference-match predicate when that field's reference
  bucket is (transactionally, non-persistently) empty.
- Exits `0` if every assertion passes, non-zero otherwise (same CI-gate contract as
  `src/quality/run_checks.py`).

## Confirm the existing checkpoint still passes (no regression)

```bash
.venv/bin/python -m src.quality.run_batch_checks
```

**Expected outcome**: `Overall result: PASS` (unchanged from before this feature, per the
Constraints in `plan.md` — this feature adds verification, it does not change production
check behavior for currently-passing data).

## Read the audit

Open `specs/004-reference-embedding-integrity/audit.md` and confirm every row in its
classification table is marked "row-identity" or "N/A," with zero rows marked
"reference-binding" (SC-003). If any row *is* marked "reference-binding," that is a defect this
feature must fix before being considered complete — see `audit.md`'s own notes for whether any
such finding exists.
