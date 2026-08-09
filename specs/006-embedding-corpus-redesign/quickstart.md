# Quickstart: validating the wide embedding corpus redesign

Prerequisites: local Docker Postgres running (`docker-compose up -d`), Python env with
`requirements.txt` installed, `legal.lawyer` populated with synthetic data
(`python -m src.generate_synthetic_data`).

This guide assumes the implementation phase has produced: the `legal.lawyer_reference_corpus`
migration (contracts/reference_corpus_schema.md), a corpus build script targeting it, and the
replacement field-assignment expectation (contracts/field_assignment_expectation.md) wired into
`src/quality/run_batch_checks.py`.

## 1. Apply the migration and build the corpus

```bash
psql "$DATABASE_URL" -f sql/005_reference_corpus_and_validation_time_encoding.sql
python -m src.build_reference_corpus --truncate
```

Expected: the script reports, per embedded field, how many curated reference examples were
inserted — confirming `legal.lawyer_reference_corpus` has non-null `<field>_vector` values for
every field defined in `src/config.py::COLUMNS`, not only the previously-gated ones (validates
User Story 3 / FR-006).

## 2. Confirm no join is required to validate `legal.lawyer`

```bash
psql "$DATABASE_URL" -c "\d legal.lawyer_with_embeddings" 2>&1 | grep -q "does not exist" && echo "OK: join view removed"
psql "$DATABASE_URL" -c "\d legal.lawyer_embedding_row" 2>&1 | grep -q "does not exist" && echo "OK: row-vector table removed"
```

Expected: both `OK` lines print (validates FR-003/FR-005).

## 3. Run the checkpoint on clean data and confirm it passes

```bash
python -m src.quality.run_batch_checks
```

Expected: `Overall result: PASS`, exit code `0`.

**Known limitation** (see `docs/vector-data-quality-alternatives.md` §9.2 trap 3's neighbor note
and the AN4 implementation note): because the reference corpus is built from the same synthetic
generator/value-pools as `legal.lawyer` itself (not an independently-sourced human-curated
corpus, D5), a handful of `name` rows can occasionally classify nearest to `firm_name`/`office`/
`languages` when a Faker-generated surname happens to coincide with a fixed proper noun in those
pools (e.g. a lawyer surnamed "French" against the `languages` bucket's "French", or "York"
against the `office` bucket's "New York") — this is an inherent argmin/vocabulary-overlap effect,
not a stale-vector or code defect, and does not indicate the checkpoint is broken. If step 3 shows
a `FAIL` naming only `name` with a handful (single digits, out of 1000 rows) of such
proper-noun-coincidence mismatches, that is expected at this corpus scale.

## 4. Inject the named threat-model failure and confirm it's caught, with a named reference

```bash
psql "$DATABASE_URL" -c "
  UPDATE legal.lawyer
  SET representative_matters = title
  WHERE id = (SELECT id FROM legal.lawyer ORDER BY id LIMIT 1);
"
python -m src.quality.run_batch_checks
```

Expected:
- `Overall result: FAIL`, non-zero exit code.
- The failure detail for `representative_matters` on that row names `nearest_field = title` and
  includes `nearest_reference_text` — a real curated title example, not just a distance number
  (validates User Story 1 / FR-002 / SC-001).

## 5. Confirm validation-time encoding, not a stale cached vector (User Story 2)

```bash
psql "$DATABASE_URL" -c "
  UPDATE legal.lawyer
  SET representative_matters = 'Advised on a cross-border joint venture in the energy sector.'
  WHERE id = (SELECT id FROM legal.lawyer ORDER BY id LIMIT 1);
"
python -m src.quality.run_batch_checks
```

Expected: `Overall result: PASS` again, immediately, with no intermediate "refresh embeddings"
step run in between the two checkpoint invocations (validates SC-002).

## 6. Confirm thin-bucket fields report as not-checkable, not pass/fail

```bash
psql "$DATABASE_URL" -c "TRUNCATE TABLE legal.lawyer_reference_corpus"
psql "$DATABASE_URL" -c "
  INSERT INTO legal.lawyer_reference_corpus (title, title_vector, curated_by)
  VALUES ('Partner', '[0.01, ...]'::vector, 'test');
"  # fewer than MIN_REFERENCE_EXAMPLES for every field
python -m src.quality.run_batch_checks
```

Expected: the console/Data Docs output lists every embedded field as `not checkable`, and the
overall run does not fail solely due to thin coverage (validates FR-007/SC-004). Restore the
corpus afterward with step 1 before further testing.
