# Quickstart: Reference-Embedding Semantic Quality Gate

Validates the feature end-to-end. Assumes the existing project prerequisites already work
(`docker compose up -d`, `sql/001_init_schema.sql` + `sql/002_add_languages_column.sql` applied,
`.venv` installed per `requirements.txt`) — see `specs/001-lawyer-directory-quality/quickstart.md`
for that baseline setup if starting from scratch.

## 1. Apply the new migration

```bash
docker exec -i pg_quality_postgres psql -U pgquality -d pgquality < sql/003_add_lawyer_embedding.sql
```
Expected: `legal.lawyer_embedding` exists with columns `id, field_name, embedding`, and both
indexes (`ix_lawyer_embedding_field_name`, `ix_lawyer_embedding_embedding_hnsw`) — verify with
`\d legal.lawyer_embedding` in `psql`.

## 2. Build a 5000-record trusted baseline and embed it

```bash
python -m src.generate_synthetic_data --count 5000 --truncate --seed 42
python -m src.generate_embeddings
```
Expected: `SELECT count(*) FROM legal.lawyer;` → 5000; no `NULL` `*_embedding` columns remain for
any embedded attribute with a non-null source value.

## 3. Build the reference corpus (Data Model: Reference Embedding Sample)

```bash
python -m src.build_reference_embeddings
```
Expected: `SELECT field_name, count(*) FROM legal.lawyer_embedding GROUP BY field_name;` shows
~5000 rows for every column in `config.EMBEDDED_COLUMNS` (fewer only for columns where some
baseline rows legitimately have a null source value, e.g. optional narrative fields).

## 4. Confirm the check passes against the (still-baseline) directory

```bash
python -m src.quality.run_batch_checks
```
Expected: exit code 0, printed summary shows all expectations (structural + one
`expect_column_embedding_to_match_reference_set` per embedded column) as `PASS`, and a Data Docs
URL is printed. **Validates spec User Story 2 / Scenario 1 and SC-003.**

## 5. Reload the directory and confirm the reference corpus is untouched

```bash
python -m src.generate_synthetic_data --truncate --seed 43   # different seed, default row count
python -m src.generate_embeddings
```
```sql
-- run in psql
SELECT field_name, count(*) FROM legal.lawyer_embedding GROUP BY field_name;
```
Expected: identical row counts per `field_name` to step 3 — proves the reference corpus survived
the truncate untouched. **Validates spec User Story 1 / Scenario 2 and SC-002.**

```bash
python -m src.quality.run_batch_checks
```
Expected: still exits 0 / PASS (the reloaded data is realistic, so it should remain within
threshold of the original baseline corpus). **Validates spec User Story 2 / Scenario 3.**

## 6. Inject a semantically broken record and confirm detection

```sql
-- run in psql: corrupt one row's title text (its embedding will now mismatch its text,
-- so re-embed it afterward to isolate the *semantic* check from the unrelated
-- text/embedding-consistency check that belongs to the OTHER suite)
UPDATE legal.lawyer SET title = 'Definitely Not A Real Title', title_embedding = NULL
WHERE id = (SELECT id FROM legal.lawyer ORDER BY id LIMIT 1);
```
```bash
python -m src.generate_embeddings   # re-embeds just that row's new (nonsensical) title text
python -m src.quality.run_batch_checks
```
Expected: exit code 1 (FAIL). The printed summary shows
`expect_column_embedding_to_match_reference_set` failing for the `title` column. **Validates
spec User Story 2 / Scenario 2 and SC-004.**

## 7. Confirm the Data Docs report is actually readable

Open the Data Docs URL printed in step 6 (or run
`python -c "import great_expectations as gx; print(gx.get_context(mode='file').get_docs_sites_urls())"`).
Navigate to the latest `lawyer_batch_checkpoint` validation result. Expected: a real table
showing "X% unexpected" for the `title` column's check, with a row listing `id` and `title =
'Definitely Not A Real Title'` — not blank/broken `content_block_type | styling | markdown`
cells (contrast with the existing `lawyer_checkpoint`'s similarity checks, which do render that
way). **Validates spec User Story 3 and SC-005.**

## 8. Confirm the existing checkpoint is unaffected

```bash
python -m src.quality.run_checks
```
Expected: runs and reports exactly as it did before this feature existed — same suite name
(`lawyer_suite`), same checkpoint name (`lawyer_checkpoint`), same set of expectations. Compare
its pass/fail result on the same data before and after this feature was added; they must match.
**Validates spec User Story 3 / Scenario 2, FR-010, and SC-006.**
