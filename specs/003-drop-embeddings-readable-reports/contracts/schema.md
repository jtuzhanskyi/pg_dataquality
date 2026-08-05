# Contract: Schema shape after this feature

This project has no web/API surface; its "contract" is the SQL schema other scripts and the GX
suite depend on, plus the custom expectation's parameter contract below.

## `legal.lawyer` (post-migration)

Only descriptive columns remain (see `data-model.md`). No `*_embedding` column exists on this
table after `sql/004_move_row_embeddings.sql` runs. Any code reading `legal.lawyer.*_embedding`
directly is a broken contract and must be updated to read `legal.lawyer_embedding_row` instead.

## `legal.lawyer_embedding_row` (new)

```sql
CREATE TABLE legal.lawyer_embedding_row (
    lawyer_id BIGINT PRIMARY KEY REFERENCES legal.lawyer(id) ON DELETE CASCADE,
    name_embedding                    vector(384),
    firm_name_embedding               vector(384),
    title_embedding                   vector(384),
    practice_areas_embedding          vector(384),
    office_embedding                  vector(384),
    experience_embedding              vector(384),
    representative_matters_embedding  vector(384),
    education_embedding               vector(384),
    bar_admissions_embedding          vector(384),
    recognitions_embedding            vector(384),
    publications_embedding            vector(384),
    languages_embedding               vector(384)
);
```

Consumers (contract guarantees):
- Exactly one row per `legal.lawyer.id` that has ever had at least one embedded field generated
  (rows are created lazily by `generate_embeddings.py`, not eagerly for every lawyer).
- Every `*_embedding` column name here matches `embedding_column(<source column name>)` from
  `src/config.py`, unchanged from today's naming convention.
- Joins from a `legal.lawyer` batch alias use `JOIN legal.lawyer_embedding_row e ON e.lawyer_id =
  <alias>.id` — this is the one join shape all similarity/reference checks rely on.

## `legal.lawyer_embedding` (unchanged)

No contract change. Still `(id, field_name, embedding)`, still populated only by
`build_reference_embeddings.py`, still never touched by generation/quality scripts automatically.

## `legal.lawyer_with_embeddings` (new, view)

```sql
CREATE OR REPLACE VIEW legal.lawyer_with_embeddings AS
SELECT l.*, e.name_embedding, ..., e.languages_embedding
FROM legal.lawyer l
LEFT JOIN legal.lawyer_embedding_row e ON e.lawyer_id = l.id;
```

Consumer contract: this view is the batch source for the `lawyer_batch_suite` checkpoint
(`src/quality/run_batch_checks.py`, GX asset `lawyer_with_embeddings`) — every descriptive column
and its `*_embedding` counterpart are plain columns of the same row here, so expectations against
this batch never need a join or correlated subquery of their own to relate the two.

## Custom expectation: `ExpectColumnEmbeddingToMatchReferenceSet`

**Breaking parameter change**: `column` must now be the *source descriptive column name* (e.g.
`"title"`, `"name"`), not `embedding_column(<name>)` (e.g. no more `"title_embedding"`). Any suite
construction code (`src/quality/reference_checks.py`) passing `column=embedding_column(col.name)`
must change to `column=col.name`. The expectation must run against a batch that exposes both
`column` and its `<field_name>_embedding` sibling — i.e. `legal.lawyer_with_embeddings`, not
`legal.lawyer` directly.

```python
ExpectColumnEmbeddingToMatchReferenceSet(
    column="title",           # was: column="title_embedding"
    field_name="title",       # unchanged meaning: bucket in legal.lawyer_embedding;
                               # also determines the sibling embedding column name
    distance_threshold=0.7,   # unchanged
)
```

Internal condition contract: the metric provider references the sibling embedding column
(`embedding_column(field_name)`) with a bare, unqualified SQL column reference — resolved by
Postgres against the batch's single FROM clause, exactly like GX's own `column` parameter — and
compares it to `legal.lawyer_embedding` exactly as before. No join or correlated subquery lives
inside the expectation; the join already happened once, in the view definition.

**Reporting contract**: because `column` now names a real descriptive column, Great Expectations'
standard `ColumnMapExpectation` result (`partial_unexpected_list`, `unexpected_index_list`) shows
the actual attorney data value for a failing row instead of a vector, with no further rendering
changes required (see `research.md` R2). Null-valued source columns (e.g. an unset `languages`)
are excluded from `unexpected_count` by GX's standard null-filtering (`filter_column_isnull`),
so they never appear as a misleading blank/vector artifact.
