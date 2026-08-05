# Quickstart: Lawyer Directory Data Quality Service

End-to-end validation scenarios proving the feature works. Assumes Phase 2 (`/speckit-tasks`)
and implementation have produced the files described in `plan.md`'s Project Structure.

## Prerequisites

- Colima running with the Docker CLI available (`docker ps` succeeds).
- Python 3.11+ with `requirements.txt` installed in a virtualenv.
- `.env` populated from `.env.example` (DB host/port/user/password/db name).

## Setup

```bash
docker compose up -d
docker compose ps                      # confirm the pgvector/pgvector:pg16 container is healthy
docker exec -i pg_quality_postgres psql -U pgquality -d pgquality -f - < sql/001_init_schema.sql
docker exec -i pg_quality_postgres psql -U pgquality -d pgquality -c '\d legal.lawyer'   # confirm columns, vector columns, HNSW indexes
```

All Python scripts below are run as modules from the repository root (with the virtualenv
activated), e.g. `python -m src.generate_synthetic_data`, so that `src/` and `src/quality/`
resolve as packages.

## Scenario 1 — Populate the directory (User Story 1 / SC-001)

```bash
python -m src.generate_synthetic_data --count 1000 --seed 42 --truncate
```

**Expected**: completes in well under 5 minutes;
`SELECT count(*) FROM legal.lawyer;` returns `1000`; re-running the same command produces an
identical dataset (same rows, byte-for-byte on deterministic fields).

## Scenario 2 — Embed every descriptive column (FR-007, SC-002)

```bash
python -m src.generate_embeddings
```

**Expected**:
```sql
SELECT count(*) FROM legal.lawyer WHERE name_embedding IS NULL;               -- 0
SELECT count(*) FROM legal.lawyer WHERE experience IS NOT NULL
  AND experience_embedding IS NULL;                                            -- 0
```

## Scenario 3 — Clean data quality run (User Story 2 & 3 / SC-003)

```bash
python -m src.quality.run_checks
echo $?   # 0
```

**Expected**: all structural expectations pass; near-duplicate count is at/near zero; exit
code `0`; a Data Docs HTML report is written and its path printed.

## Scenario 4 — Detect a corrupted record (User Story 2 / SC-004)

Note: `email`, `name`, `firm_name`, `title`, and `office` are all `NOT NULL` at the database
level (defense in depth), so attempting to null one out is rejected by Postgres before GX ever
sees it. To demonstrate the GX layer independently catching a problem the database schema does
*not* already block, corrupt `title` to a value outside the known title set instead:

```bash
docker exec -i pg_quality_postgres psql -U pgquality -d pgquality -c "UPDATE legal.lawyer SET title = 'Managing Partner Emeritus' WHERE id = 1;"
python -m src.quality.run_checks
echo $?   # non-zero
```

**Expected**: `expect_column_values_to_be_in_set` on `title` fails, naming the offending value
in its report, and the overall exit code is non-zero. Restore the row afterward:
`UPDATE legal.lawyer SET title = 'Partner' WHERE id = 1;`

## Scenario 5 — Detect an injected near-duplicate (User Story 3 / SC-004)

```bash
docker exec -i pg_quality_postgres psql -U pgquality -d pgquality -c "
  INSERT INTO legal.lawyer (name, firm_name, title, practice_areas, email, office)
  SELECT name, firm_name, title, practice_areas, 'dup-test@example.com', office
  FROM legal.lawyer WHERE id = 2;
"
python -m src.generate_embeddings     # embed the new row
python -m src.quality.run_checks
echo $?   # non-zero
```

**Expected**: the near-duplicate similarity check flags the pair `(2, new_id)`; run reports it
as a failure.

## Scenario 6 — Extend with a new column (FR-012 / SC-005)

Executed as part of implementation: `languages` was added as a 12th attribute.

1. One entry added to `src/config.py`'s `COLUMNS` list: `Column("languages", nullable=True, embed=True)`.
2. One migration: `sql/002_add_languages_column.sql` (`languages TEXT` + `languages_embedding
   vector(384)` + HNSW index).
3. `src/generate_embeddings.py` and `src/quality/suite.py` required **zero** changes — both
   iterate `config.py`'s column lists generically, so `languages` was picked up automatically.
4. `src/generate_synthetic_data.py` required one small additive change (a `LANGUAGES` pool and
   one field in `build_record`/`INSERT_SQL`) to populate realistic values — existing logic for
   other columns was untouched, consistent with Constitution Principle I (Grounded Realism):
   generating meaningful content for a new column needs its own value pool, but this doesn't
   touch any other column's generation logic.
5. Verified: re-running Scenarios 1–3 end-to-end (`generate_synthetic_data` →
   `generate_embeddings` → `run_checks`) shows `languages: embedded 1000 row(s)` and the full
   checkpoint (including the embedding/text consistency check, now covering 12 columns
   automatically) still passes with exit code 0.
